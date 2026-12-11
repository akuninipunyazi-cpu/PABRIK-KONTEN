from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import httpx

from app.config.settings import Settings

API = "https://open.tiktokapis.com"
AUTHORIZATION_ENDPOINT = "https://www.tiktok.com/v2/auth/authorize/"
CHUNK_SIZE = 10 * 1024 * 1024


class TikTokApiError(RuntimeError):
    def __init__(self, error_code: str, *, retryable: bool = False) -> None:
        super().__init__(error_code)
        self.error_code = error_code[:120]
        self.retryable = retryable


class TikTokClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.tiktok_client_key or not settings.tiktok_client_secret:
            raise RuntimeError("TikTok client credentials are not configured")
        self.settings = settings
        self.client_key = settings.tiktok_client_key
        self.client_secret = settings.tiktok_client_secret.get_secret_value()

    def authorization_url(self, state: str) -> str:
        if not self.settings.tiktok_redirect_uri:
            raise RuntimeError("TIKTOK_REDIRECT_URI is not configured")
        return AUTHORIZATION_ENDPOINT + "?" + urlencode({
            "client_key": self.client_key,
            "response_type": "code",
            "scope": "video.publish,video.list",
            "redirect_uri": self.settings.tiktok_redirect_uri,
            "state": state,
        })

    def exchange_code(self, code: str) -> dict:
        return self._token_request({
            "client_key": self.client_key,
            "client_secret": self.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": self.settings.tiktok_redirect_uri or "",
        })

    def refresh_access_token(self, refresh_token: str) -> dict:
        return self._token_request({
            "client_key": self.client_key,
            "client_secret": self.client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        })

    def _token_request(self, data: dict[str, str]) -> dict:
        try:
            response = httpx.post(
                f"{API}/v2/oauth/token/",
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=httpx.Timeout(20, connect=5),
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TikTokApiError("TIKTOK_TOKEN_EXCHANGE_UNAVAILABLE", retryable=True) from exc
        if response.is_error or body.get("error") not in (None, "", "ok"):
            raise TikTokApiError(
                "TIKTOK_TOKEN_EXCHANGE_REJECTED",
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        if not body.get("access_token") or not body.get("refresh_token") or not body.get("open_id"):
            raise TikTokApiError("TIKTOK_TOKEN_RESPONSE_INVALID")
        return body

    def creator_info(self, access_token: str) -> dict:
        return self._api_post(
            "/v2/post/publish/creator_info/query/", access_token, {}
        )

    def fetch_video_metrics(self, access_token: str, video_id: str) -> dict:
        try:
            response = httpx.post(
                f"{API}/v2/video/query/?fields=id,view_count,like_count,comment_count,share_count",
                json={"filters": {"video_ids": [video_id]}},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(30, connect=8),
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TikTokApiError("TIKTOK_ANALYTICS_UNAVAILABLE", retryable=True) from exc
        error = body.get("error") or {}
        if response.is_error or error.get("code") not in (None, "", "ok"):
            code = str(error.get("code") or f"HTTP_{response.status_code}")
            raise TikTokApiError(
                f"TIKTOK_ANALYTICS_{code[:80]}",
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        rows = (body.get("data") or {}).get("videos") or []
        for row in rows:
            if str(row.get("id")) == str(video_id):
                return row
        raise TikTokApiError("TIKTOK_ANALYTICS_VIDEO_NOT_FOUND", retryable=True)

    def initialize_direct_post(self, access_token: str, metadata: dict, video_size: int) -> dict:
        if video_size <= 0 or video_size > 4 * 1024 * 1024 * 1024:
            raise TikTokApiError("TIKTOK_VIDEO_SIZE_OUT_OF_RANGE")
        # Use one whole-file chunk below 20 MiB. Larger uploads use 10 MiB
        # chunks; any trailing bytes are merged into the final chunk.
        chunk_size = video_size if video_size < 2 * CHUNK_SIZE else CHUNK_SIZE
        full_chunks, remainder = divmod(video_size, chunk_size)
        chunks = max(1, full_chunks + bool(remainder))
        if full_chunks and 0 < remainder < 5 * 1024 * 1024:
            chunks -= 1
        payload = {
            "post_info": {
                "title": metadata["caption"],
                "privacy_level": metadata["privacy_level"],
                "disable_comment": not metadata["allow_comments"],
                "disable_duet": not metadata["allow_duet"],
                "disable_stitch": not metadata["allow_stitch"],
                "brand_organic_toggle": metadata["brand_organic_toggle"],
                "brand_content_toggle": metadata["brand_content_toggle"],
                "is_aigc": True,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": chunks,
            },
        }
        result = self._api_post("/v2/post/publish/video/init/", access_token, payload)
        upload_url = result.get("upload_url")
        publish_id = result.get("publish_id")
        if not upload_url or not publish_id:
            raise TikTokApiError("TIKTOK_INIT_RESPONSE_INVALID")
        return {"upload_url": upload_url, "publish_id": publish_id, "chunk_size": chunk_size}

    def upload_video(
        self,
        upload_url: str,
        path: Path,
        chunk_size: int,
        *,
        offset: int = 0,
        on_progress: Callable[[int], None] | None = None,
    ) -> int:
        total = path.stat().st_size
        sent = offset
        with path.open("rb") as video:
            video.seek(offset)
            while sent < total:
                remaining = total - sent
                read_size = min(chunk_size, remaining)
                if remaining > chunk_size and remaining - chunk_size < 5 * 1024 * 1024:
                    read_size = remaining
                chunk = video.read(read_size)
                if not chunk:
                    raise TikTokApiError("TIKTOK_UPLOAD_READ_FAILED")
                end = sent + len(chunk) - 1
                for attempt in range(3):
                    try:
                        response = httpx.put(
                            upload_url,
                            content=chunk,
                            headers={
                                "Content-Type": "video/mp4",
                                "Content-Length": str(len(chunk)),
                                "Content-Range": f"bytes {sent}-{end}/{total}",
                            },
                            timeout=httpx.Timeout(180, connect=10),
                        )
                        response.raise_for_status()
                        break
                    except httpx.HTTPStatusError as exc:
                        retryable = exc.response.status_code == 429 or exc.response.status_code >= 500
                        if not retryable or attempt == 2:
                            code = f"TIKTOK_UPLOAD_HTTP_{exc.response.status_code}"
                            raise TikTokApiError(code, retryable=retryable) from exc
                        retry_after = exc.response.headers.get("Retry-After", "")
                        delay = min(8, int(retry_after)) if retry_after.isdigit() else 2 ** attempt
                        time.sleep(delay)
                    except httpx.HTTPError as exc:
                        # The server may have accepted this byte range. The caller
                        # must fetch upload status before deciding where to resume.
                        raise TikTokApiError("TIKTOK_UPLOAD_RESULT_UNKNOWN", retryable=True) from exc
                sent += len(chunk)
                if on_progress is not None:
                    on_progress(sent)
        return sent

    def fetch_status(self, access_token: str, publish_id: str) -> dict:
        return self._api_post(
            "/v2/post/publish/status/fetch/", access_token, {"publish_id": publish_id}
        )

    def verify_webhook(self, raw_body: bytes, signature_header: str | None) -> bool:
        if not signature_header:
            return False
        fields = dict(
            item.split("=", 1) for item in signature_header.split(",") if "=" in item
        )
        timestamp, provided = fields.get("t"), fields.get("s")
        if not timestamp or not provided or not timestamp.isdigit():
            return False
        if abs(time.time() - int(timestamp)) > 300:
            return False
        signed = timestamp.encode("ascii") + b"." + raw_body
        expected = hmac.new(self.client_secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, provided)

    def _api_post(self, endpoint: str, access_token: str, payload: dict) -> dict:
        try:
            headers = {
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
            }
            response = httpx.post(
                API + endpoint,
                json=payload,
                headers=headers,
                timeout=httpx.Timeout(45, connect=8),
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TikTokApiError("TIKTOK_API_RESULT_UNKNOWN", retryable=True) from exc
        provider_error = (body.get("error") or {}).get("code", "ok")
        if response.is_error or provider_error not in (None, "", "ok"):
            code = str(provider_error or f"HTTP_{response.status_code}")
            raise TikTokApiError(
                code,
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        return body.get("data") or {}
