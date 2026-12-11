from datetime import datetime, timezone
import hashlib
import hmac
import time

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr, ValidationError

from app.config.settings import Settings
from app.distribution import tiktok
from app.distribution.security import decrypt_token, encrypt_token
from app.distribution.tiktok import TikTokClient
from app.schemas.distribution import (
    TIKTOK_BRANDED_CONTENT_CONSENT,
    TIKTOK_CONSENT,
    TikTokPublishApproval,
)


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@localhost:5432/test",
        tiktok_client_key="test-client-key",
        tiktok_client_secret=SecretStr("test-client-secret"),
    )


@pytest.mark.parametrize(
    ("video_size", "expected_chunk_size", "expected_count"),
    [
        (4 * 1024 * 1024, 4 * 1024 * 1024, 1),
        (15 * 1024 * 1024, 15 * 1024 * 1024, 1),
        (20 * 1024 * 1024, 10 * 1024 * 1024, 2),
        (24 * 1024 * 1024, 10 * 1024 * 1024, 2),
        (25 * 1024 * 1024, 10 * 1024 * 1024, 3),
        (50_000_123, 10 * 1024 * 1024, 5),
    ],
)
def test_direct_post_chunk_metadata(video_size, expected_chunk_size, expected_count, monkeypatch):
    client = TikTokClient(_settings())
    captured = {}

    def fake_api_post(endpoint, access_token, payload):
        captured.update(endpoint=endpoint, token=access_token, payload=payload)
        return {"upload_url": "https://upload.example/video", "publish_id": "publish-1"}

    monkeypatch.setattr(client, "_api_post", fake_api_post)
    result = client.initialize_direct_post(
        "access-token",
        {
            "caption": "Approved caption",
            "privacy_level": "SELF_ONLY",
            "allow_comments": False,
            "allow_duet": False,
            "allow_stitch": False,
            "brand_organic_toggle": False,
            "brand_content_toggle": False,
        },
        video_size,
    )

    source = captured["payload"]["source_info"]
    assert source["chunk_size"] == expected_chunk_size
    assert source["total_chunk_count"] == expected_count
    assert result["publish_id"] == "publish-1"


def test_upload_merges_small_trailing_chunk(tmp_path, monkeypatch):
    chunk_size = 10 * 1024 * 1024
    total_size = 24 * 1024 * 1024
    video = tmp_path / "video.mp4"
    with video.open("wb") as stream:
        stream.truncate(total_size)

    requests = []

    def fake_put(url, *, content, headers, timeout):
        requests.append((len(content), headers["Content-Range"]))
        status = 201 if len(requests) == 2 else 206
        return httpx.Response(status, request=httpx.Request("PUT", url))

    monkeypatch.setattr(tiktok.httpx, "put", fake_put)
    uploaded = TikTokClient(_settings()).upload_video(
        "https://upload.example/video", video, chunk_size
    )

    assert uploaded == total_size
    assert requests == [
        (chunk_size, f"bytes 0-{chunk_size - 1}/{total_size}"),
        (14 * 1024 * 1024, f"bytes {chunk_size}-{total_size - 1}/{total_size}"),
    ]


def _approval_payload(**overrides):
    payload = {
        "render_version": 1,
        "decision": "APPROVED",
        "caption": "approved title",
        "privacy_level": "SELF_ONLY",
        "content_policy_reviewed": True,
        "account_private_confirmed": True,
        "consent": True,
        "consent_text": TIKTOK_CONSENT,
        "reviewer": "reviewer",
        "submission_key": "submission-1",
        "scheduled_at": datetime.now(timezone.utc),
    }
    payload.update(overrides)
    return payload


def test_approval_requires_correct_commercial_content_consent():
    approved = TikTokPublishApproval(**_approval_payload())
    assert approved.consent_text == TIKTOK_CONSENT

    branded = _approval_payload(
        privacy_level="PUBLIC_TO_EVERYONE",
        commercial_content_disclosure=True,
        brand_content_toggle=True,
        consent_text=TIKTOK_BRANDED_CONTENT_CONSENT,
    )
    assert TikTokPublishApproval(**branded).brand_content_toggle is True

    with pytest.raises(ValidationError):
        TikTokPublishApproval(**_approval_payload(
            commercial_content_disclosure=True,
            brand_content_toggle=True,
        ))


def test_branded_content_cannot_use_private_visibility():
    with pytest.raises(ValidationError):
        TikTokPublishApproval(**_approval_payload(
            commercial_content_disclosure=True,
            brand_content_toggle=True,
            consent_text=TIKTOK_BRANDED_CONTENT_CONSENT,
        ))


def test_account_privacy_confirmation_is_not_a_global_schema_requirement():
    approved = TikTokPublishApproval(**_approval_payload(account_private_confirmed=False))
    assert approved.account_private_confirmed is False


def test_cancellation_does_not_require_new_publication_metadata():
    cancelled = TikTokPublishApproval(
        render_version=1,
        decision="CANCELLED",
        reviewer="reviewer",
        submission_key="cancel-1",
    )
    assert cancelled.caption == ""
    assert cancelled.privacy_level == ""


def test_tiktok_webhook_signature_and_timestamp(monkeypatch):
    now = int(time.time())
    monkeypatch.setattr(tiktok.time, "time", lambda: now)
    body = b'{"event":"post.publish.complete"}'
    timestamp = str(now)
    digest = hmac.new(
        b"test-client-secret", timestamp.encode("ascii") + b"." + body, hashlib.sha256
    ).hexdigest()
    client = TikTokClient(_settings())

    assert client.verify_webhook(body, f"t={timestamp},s={digest}")
    assert not client.verify_webhook(body + b" ", f"t={timestamp},s={digest}")
    assert not client.verify_webhook(body, f"t={now - 301},s={digest}")


def test_tiktok_tokens_are_encrypted_at_rest():
    key = Fernet.generate_key().decode("ascii")
    settings = Settings(_env_file=None, tiktok_token_encryption_key=SecretStr(key))

    ciphertext = encrypt_token(settings, "private-access-token")

    assert ciphertext != "private-access-token"
    assert decrypt_token(settings, ciphertext) == "private-access-token"
