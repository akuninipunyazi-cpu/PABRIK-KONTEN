from __future__ import annotations

import hashlib
import json
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.db.models import (
    Content,
    ContentAsset,
    OutboxEvent,
    ProductionPlan,
    Publication,
    Script,
    StatusHistory,
    TikTokAccount,
    TikTokOAuthState,
    VideoApproval,
    VideoRender,
)
from app.db.session import SessionLocal
from app.production.renderer import remove_render_file, render_to_file
from app.production.storage import ObjectStorage
from app.schemas.distribution import TikTokPublishApproval
from app.distribution.security import decrypt_token, encrypt_token
from app.distribution.tiktok import TikTokApiError, TikTokClient


class DistributionConflict(RuntimeError):
    pass


class TikTokReauthorizationRequired(DistributionConflict):
    pass


def _tiktok_publication_url(username: str | None, post_id: str | None) -> str | None:
    if not username or not post_id:
        return None
    return f"https://www.tiktok.com/@{quote(username, safe='')}/video/{quote(post_id, safe='')}"


def _mark_account_reauthorization_required(account_id: UUID) -> None:
    with SessionLocal.begin() as session:
        account = session.get(TikTokAccount, account_id)
        if account is not None:
            account.status = "REAUTH_REQUIRED"


def fail_distribution_task(publication_id: UUID, error_code: str) -> None:
    _set_publication_error(publication_id, error_code, "MANUAL_REVIEW")


def _history(session: Session, entity_type: str, entity_id: UUID, previous: str | None,
             current: str, details: dict, actor: str = "distribution_system") -> None:
    session.add(StatusHistory(
        entity_type=entity_type,
        entity_id=entity_id,
        previous_status=previous,
        new_status=current,
        actor=actor,
        details=details,
    ))


def _outbox(session: Session, topic: str, aggregate_id: UUID, available_at: datetime) -> None:
    session.add(OutboxEvent(
        topic=topic,
        aggregate_id=aggregate_id,
        event_payload={"publication_id": str(aggregate_id)},
        status="PENDING",
        available_at=available_at,
    ))


def create_tiktok_authorization(settings: Settings) -> str:
    client = TikTokClient(settings)
    state = secrets.token_urlsafe(40)
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        session.add(TikTokOAuthState(
            state_hash=state_hash, expires_at=now + timedelta(minutes=10)
        ))
    return client.authorization_url(state)


def complete_tiktok_authorization(settings: Settings, *, code: str, state: str) -> str:
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        row = session.scalar(
            select(TikTokOAuthState).where(TikTokOAuthState.state_hash == state_hash).with_for_update()
        )
        if row is None or row.used_at is not None or row.expires_at <= now:
            raise DistributionConflict("TikTok OAuth state is invalid or expired")
        row.used_at = now

    client = TikTokClient(settings)
    tokens = client.exchange_code(code)
    scopes = [item.strip() for item in str(tokens.get("scope", "")).split(",") if item.strip()]
    if "video.publish" not in scopes:
        raise DistributionConflict("TikTok did not grant the video.publish scope")
    creator = client.creator_info(tokens["access_token"])
    display_name = str(creator.get("creator_nickname") or "TikTok Creator")[:240]
    username = str(creator.get("creator_username") or "")[:240] or None
    now = datetime.now(timezone.utc)
    access_expiry = now + timedelta(seconds=int(tokens.get("expires_in", 0)))
    refresh_expiry = now + timedelta(seconds=int(tokens.get("refresh_expires_in", 0)))
    with SessionLocal.begin() as session:
        account = session.scalar(select(TikTokAccount).limit(1).with_for_update())
        if account is None:
            account = TikTokAccount(
                open_id=tokens["open_id"],
                display_name=display_name,
                username=username,
                scopes=scopes,
                access_token_ciphertext=encrypt_token(settings, tokens["access_token"]),
                refresh_token_ciphertext=encrypt_token(settings, tokens["refresh_token"]),
                access_token_expires_at=access_expiry,
                refresh_token_expires_at=refresh_expiry,
                status="CONNECTED",
            )
            session.add(account)
        else:
            account.open_id = tokens["open_id"]
            account.display_name = display_name
            account.username = username
            account.scopes = scopes
            account.access_token_ciphertext = encrypt_token(settings, tokens["access_token"])
            account.refresh_token_ciphertext = encrypt_token(settings, tokens["refresh_token"])
            account.access_token_expires_at = access_expiry
            account.refresh_token_expires_at = refresh_expiry
            account.status = "CONNECTED"
        session.flush()
    return display_name


def _refresh_account_token(session: Session, account: TikTokAccount, settings: Settings,
                           *, force: bool = False) -> str:
    now = datetime.now(timezone.utc)
    if account.status != "CONNECTED":
        raise DistributionConflict("TikTok account requires reconnection")
    if not force and account.access_token_expires_at > now + timedelta(minutes=5):
        return decrypt_token(settings, account.access_token_ciphertext)
    if account.refresh_token_expires_at <= now:
        raise TikTokReauthorizationRequired("TikTok refresh token expired; reconnect the account")
    refresh_token = decrypt_token(settings, account.refresh_token_ciphertext)
    try:
        tokens = TikTokClient(settings).refresh_access_token(refresh_token)
    except TikTokApiError as exc:
        if not exc.retryable:
            raise TikTokReauthorizationRequired("TikTok refresh was rejected; reconnect the account") from exc
        raise
    returned_scopes = [item.strip() for item in str(tokens.get("scope", "")).split(",") if item.strip()]
    new_scopes = returned_scopes or list(account.scopes or [])
    if "video.publish" not in new_scopes:
        raise TikTokReauthorizationRequired("TikTok video.publish permission is no longer granted")
    account.access_token_ciphertext = encrypt_token(settings, tokens["access_token"])
    account.refresh_token_ciphertext = encrypt_token(settings, tokens["refresh_token"])
    account.access_token_expires_at = now + timedelta(seconds=int(tokens.get("expires_in", 0)))
    account.refresh_token_expires_at = now + timedelta(seconds=int(tokens.get("refresh_expires_in", 0)))
    account.scopes = new_scopes
    return tokens["access_token"]


def _current_creator_info(settings: Settings) -> dict:
    try:
        with SessionLocal.begin() as session:
            account = session.scalar(select(TikTokAccount).limit(1).with_for_update())
            if account is None:
                raise DistributionConflict("Connect a TikTok account before using distribution")
            account_id = account.id
            access_token = _refresh_account_token(session, account, settings)
    except TikTokReauthorizationRequired:
        _mark_account_reauthorization_required(account_id)
        raise
    client = TikTokClient(settings)
    try:
        creator = client.creator_info(access_token)
    except TikTokApiError as exc:
        if exc.error_code not in {"access_token_invalid", "scope_not_authorized"}:
            raise
        access_token, _ = _get_account_token(settings, force_refresh=True)
        creator = client.creator_info(access_token)
    with SessionLocal.begin() as session:
        account = session.get(TikTokAccount, account_id)
        if account is not None:
            if creator.get("creator_nickname"):
                account.display_name = str(creator["creator_nickname"])[:240]
            if "creator_username" in creator:
                account.username = str(creator.get("creator_username") or "")[:240] or None
    return creator


def prepare_tiktok_publication(render_id: UUID, render_version: int) -> dict:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        render = session.scalar(select(VideoRender).where(VideoRender.id == render_id).with_for_update())
        if render is None:
            raise LookupError("Video render not found")
        if render.version != render_version or render.status != "VIDEO_APPROVED":
            raise DistributionConflict("Only the exact VIDEO_APPROVED render can be distributed")
        approval = session.scalar(select(VideoApproval).where(
            VideoApproval.render_id == render.id,
            VideoApproval.render_version == render.version,
            VideoApproval.decision == "APPROVED",
        ).limit(1))
        if approval is None or not render.final_storage_key or not render.qc_report.get("passed"):
            raise DistributionConflict("The render must have a passing QC report and human approval")
        publication = session.scalar(select(Publication).where(
            Publication.platform == "TIKTOK", Publication.render_id == render.id
        ).with_for_update())
        if publication is None:
            publication = Publication(
                content_id=render.content_id,
                render_id=render.id,
                render_version=render.version,
                platform="TIKTOK",
                status="PREPARING_MEDIA",
                idempotency_key=f"tiktok:{render.id}:{render.version}",
            )
            session.add(publication)
            session.flush()
            _history(session, "publication", publication.id, None, publication.status,
                     {"render_id": str(render.id), "render_version": render.version})
            _outbox(session, "publication.tiktok_variant.requested", publication.id, now)
            return {"publication_id": str(publication.id), "content_id": str(render.content_id),
                    "render_id": str(render.id), "render_version": render.version,
                    "status": publication.status, "idempotent": False}
        if publication.status in {"PREPARING_MEDIA", "RENDERING_MEDIA", "NEEDS_PUBLISH_APPROVAL", "SCHEDULED",
                                  "PUBLISH_QUEUED", "UPLOADING", "PROCESSING", "PUBLISHED"}:
            return {"publication_id": str(publication.id), "content_id": str(render.content_id),
                    "render_id": str(render.id), "render_version": render.version,
                    "status": publication.status, "idempotent": True}
        if publication.publication_id or publication.status in {"UPLOADING", "PROCESSING", "PUBLISHED"}:
            raise DistributionConflict("This publication already has a TikTok publish ID")
        if publication.last_error_code in {"TIKTOK_API_RESULT_UNKNOWN", "TIKTOK_INIT_RESPONSE_INVALID"}:
            raise DistributionConflict(
                "TikTok may have accepted the post request; inspect its status before retrying"
            )
        previous = publication.status
        publication.status = "PREPARING_MEDIA"
        publication.last_error_code = None
        publication.metadata_snapshot = {}
        publication.metadata_fingerprint = None
        publication.approved_at = None
        publication.approved_by = None
        publication.consent_text = None
        publication.scheduled_at = None
        publication.platform_post_id = None
        publication.publication_url = None
        publication.published_at = None
        publication.uploaded_bytes = 0
        publication.status_check_attempts = 0
        publication.next_status_check_at = None
        publication.upload_url_ciphertext = None
        publication.upload_url_expires_at = None
        publication.upload_chunk_size = None
        publication.variant_storage_key = None
        _history(session, "publication", publication.id, previous, publication.status,
                 {"retry": "prepare_tiktok_variant"})
        _outbox(session, "publication.tiktok_variant.requested", publication.id, now)
        return {"publication_id": str(publication.id), "content_id": str(render.content_id),
                "render_id": str(render.id), "render_version": render.version,
                "status": publication.status, "idempotent": False}


def render_tiktok_variant(publication_id: UUID, settings: Settings) -> None:
    with SessionLocal.begin() as session:
        publication = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if publication is None or publication.status != "PREPARING_MEDIA":
            return
        previous = publication.status
        publication.status = "RENDERING_MEDIA"
        _history(session, "publication", publication.id, previous, publication.status,
                 {"step": "render_tiktok_variant"})
        render = session.get(VideoRender, publication.render_id)
        if render is None or render.status != "VIDEO_APPROVED" or not render.production_plan_id:
            raise DistributionConflict("The approved render plan is unavailable")
        plan_row = session.get(ProductionPlan, render.production_plan_id)
        if plan_row is None:
            raise DistributionConflict("The approved production plan is unavailable")
        plan = json.loads(json.dumps(plan_row.plan_json))
        source_render = {
            "content_id": str(render.content_id),
            "duration_seconds": render.duration_seconds,
            "resolution_width": render.resolution_width,
            "resolution_height": render.resolution_height,
        }
        storage_key = f"content/{render.content_id}/renders/{render.id}/tiktok.mp4"
    storage = ObjectStorage(settings)
    for scene in plan.get("scenes", []):
        key = scene.get("audio_storage_key")
        if not key:
            raise DistributionConflict("Approved production plan is missing scene audio")
        scene["audio_url"] = storage.signed_url(key, public=False, expires=3600)
    plan["brand_name"] = ""
    local_file, metadata = render_to_file(settings, plan)
    try:
        if (metadata.get("container") != "mp4" or not metadata.get("has_audio")
                or metadata.get("width") != source_render["resolution_width"]
                or metadata.get("height") != source_render["resolution_height"]
                or abs(float(metadata.get("duration_seconds") or 0)
                       - float(source_render["duration_seconds"] or 0)) > 1.0
                or not 360 <= int(metadata.get("width") or 0) <= 4096
                or not 360 <= int(metadata.get("height") or 0) <= 4096
                or not 23 <= float(metadata.get("fps") or 0) <= 60
                or not 0 < float(metadata.get("duration_seconds") or 0) <= 600
                or not 0 < int(metadata.get("file_size") or 0) <= 4 * 1024 * 1024 * 1024):
            raise DistributionConflict("TikTok variant failed media checks")
        storage.put_file(storage_key, local_file, "video/mp4")
    finally:
        remove_render_file(local_file)
    with SessionLocal.begin() as session:
        publication = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if publication is None or publication.status != "RENDERING_MEDIA":
            return
        previous = publication.status
        publication.variant_storage_key = storage_key
        publication.status = "NEEDS_PUBLISH_APPROVAL"
        publication.last_error_code = None
        session.add(ContentAsset(
            content_id=publication.content_id,
            asset_type="TIKTOK_VIDEO",
            storage_key=storage_key,
            mime_type="video/mp4",
            asset_metadata={
                "publication_id": str(publication.id), "render_id": str(publication.render_id),
                "render_version": publication.render_version, "watermark_removed": True,
                "qc": metadata,
            },
        ))
        _history(session, "publication", publication.id, previous, publication.status,
                 {"variant_storage_key": storage_key})


def list_tiktok_publications(settings: Settings) -> dict:
    creator = _current_creator_info(settings)
    audited = settings.tiktok_client_audited
    options = creator.get("privacy_level_options") or []
    if not audited:
        options = [option for option in options if option == "SELF_ONLY"]
    storage = ObjectStorage(settings)
    with SessionLocal() as session:
        account = session.scalar(select(TikTokAccount).limit(1))
        if account is None:
            raise DistributionConflict("Connect a TikTok account before using distribution")
        existing = session.scalars(select(Publication).where(
            Publication.platform == "TIKTOK"
        ).order_by(Publication.created_at.desc()).limit(100)).all()
        existing_render_ids = {row.render_id for row in existing if row.render_id is not None}
        renders = session.scalars(select(VideoRender).where(
            VideoRender.status == "VIDEO_APPROVED",
            VideoRender.final_storage_key.is_not(None),
        ).order_by(VideoRender.created_at.desc()).limit(100)).all()
        candidates = []
        for render in renders:
            if render.id in existing_render_ids or not render.qc_report.get("passed"):
                continue
            approval = session.scalar(select(VideoApproval.id).where(
                VideoApproval.render_id == render.id,
                VideoApproval.render_version == render.version,
                VideoApproval.decision == "APPROVED",
            ).limit(1))
            if approval is None:
                continue
            script = session.get(Script, render.script_id)
            script_content = script.structured_content if script is not None else {}
            candidates.append({
                "publication_id": None,
                "content_id": render.content_id,
                "render_id": render.id,
                "render_version": render.version,
                "preview_url": storage.signed_url(render.final_storage_key),
                "status": "AVAILABLE_TO_PREPARE",
                "caption": str(script_content.get("caption") or "")[:4400],
            })
        publications = []
        for row in existing:
            if row.render_id is None or row.render_version is None:
                continue
            if row.status in {"PREPARING_MEDIA", "RENDERING_MEDIA", "NEEDS_PUBLISH_APPROVAL", "SCHEDULED",
                              "PUBLISH_QUEUED", "UPLOADING", "PROCESSING", "PUBLISHED",
                              "FAILED", "MANUAL_REVIEW", "CANCELLED"}:
                key = row.variant_storage_key or ""
                publications.append({
                    "publication_id": row.id,
                    "content_id": row.content_id,
                    "render_id": row.render_id,
                    "render_version": row.render_version,
                    "preview_url": storage.signed_url(key) if key else "",
                    "status": row.status,
                    "caption": row.metadata_snapshot.get("caption", ""),
                    "scheduled_at": row.scheduled_at,
                    "approval_recorded": bool(row.metadata_fingerprint),
                    "can_prepare": (
                        row.status in {"FAILED", "CANCELLED"}
                        and row.publication_id is None
                        and row.last_error_code not in {
                            "TIKTOK_API_RESULT_UNKNOWN", "TIKTOK_INIT_RESPONSE_INVALID"
                        }
                    ),
                    "can_cancel": row.status in {"SCHEDULED", "PUBLISH_QUEUED"},
                    "approved_by": row.approved_by,
                    "privacy_level": row.metadata_snapshot.get("privacy_level"),
                    "allow_comments": bool(row.metadata_snapshot.get("allow_comments", False)),
                    "allow_duet": bool(row.metadata_snapshot.get("allow_duet", False)),
                    "allow_stitch": bool(row.metadata_snapshot.get("allow_stitch", False)),
                    "commercial_content_disclosure": bool(
                        row.metadata_snapshot.get("commercial_content_disclosure", False)
                    ),
                    "brand_organic_toggle": bool(row.metadata_snapshot.get("brand_organic_toggle", False)),
                    "brand_content_toggle": bool(row.metadata_snapshot.get("brand_content_toggle", False)),
                    "account_private_confirmed": bool(
                        row.metadata_snapshot.get("account_private_confirmed", False)
                    ),
                    "content_policy_reviewed": bool(
                        row.metadata_snapshot.get("content_policy_reviewed", False)
                    ),
                    "consent": bool(row.metadata_snapshot.get("consent", False)),
                    "consent_text": row.consent_text,
                    "last_error_code": row.last_error_code,
                    "platform_post_id": row.platform_post_id,
                    "publication_url": row.publication_url,
                })
        return {
            "account_display_name": account.display_name,
            "account_username": account.username,
            "privacy_level_options": options,
            "max_video_post_duration_sec": int(creator.get("max_video_post_duration_sec") or 0),
            "comment_disabled": bool(creator.get("comment_disabled", False)),
            "duet_disabled": bool(creator.get("duet_disabled", False)),
            "stitch_disabled": bool(creator.get("stitch_disabled", False)),
            "audited_client": audited,
            "candidates": candidates,
            "publications": publications,
        }


def approve_tiktok_publication(publication_id: UUID, submission: TikTokPublishApproval,
                               settings: Settings) -> dict:
    if submission.decision == "CANCELLED":
        with SessionLocal.begin() as session:
            publication = session.scalar(select(Publication).where(
                Publication.id == publication_id
            ).with_for_update())
            if publication is None:
                raise LookupError("Publication was not found")
            if publication.status == "CANCELLED":
                return {"status": publication.status, "idempotent": True}
            if publication.status not in {"NEEDS_PUBLISH_APPROVAL", "SCHEDULED", "PUBLISH_QUEUED"}:
                raise DistributionConflict("This publication can no longer be cancelled")
            previous = publication.status
            publication.status = "CANCELLED"
            _history(session, "publication", publication.id, previous, publication.status,
                     {"reviewer": submission.reviewer}, actor="google_sheets_publisher")
            content = session.get(Content, publication.content_id)
            if content is not None and content.status in {"PUBLISH_SCHEDULED", "PUBLISH_QUEUED"}:
                content_previous = content.status
                content.status = "VIDEO_APPROVED"
                _history(session, "content", content.id, content_previous, content.status,
                         {"publication_id": str(publication.id), "cancelled": True},
                         actor="google_sheets_publisher")
            return {"status": publication.status, "idempotent": False}

    creator = _current_creator_info(settings)
    privacy_options = creator.get("privacy_level_options") or []
    if not settings.tiktok_client_audited:
        if not submission.account_private_confirmed:
            raise DistributionConflict(
                "Confirm that the connected TikTok account is private before unaudited posting"
            )
        privacy_options = [option for option in privacy_options if option == "SELF_ONLY"]
    if submission.privacy_level not in privacy_options:
        raise DistributionConflict("Selected TikTok privacy level is not currently available")
    if not settings.tiktok_client_audited and submission.privacy_level != "SELF_ONLY":
        raise DistributionConflict("Unaudited TikTok apps may only use SELF_ONLY privacy")
    if submission.allow_comments and creator.get("comment_disabled"):
        raise DistributionConflict("TikTok creator settings currently disable comments")
    if submission.allow_duet and creator.get("duet_disabled"):
        raise DistributionConflict("TikTok creator settings currently disable Duet")
    if submission.allow_stitch and creator.get("stitch_disabled"):
        raise DistributionConflict("TikTok creator settings currently disable Stitch")

    schedule = (
        submission.scheduled_at.astimezone(timezone.utc)
        if submission.scheduled_at else datetime.now(timezone.utc)
    )
    snapshot = {
        "caption": submission.caption,
        "privacy_level": submission.privacy_level,
        "allow_comments": submission.allow_comments,
        "allow_duet": submission.allow_duet,
        "allow_stitch": submission.allow_stitch,
        "commercial_content_disclosure": submission.commercial_content_disclosure,
        "brand_organic_toggle": submission.brand_organic_toggle,
        "brand_content_toggle": submission.brand_content_toggle,
        "account_private_confirmed": submission.account_private_confirmed,
        "is_aigc": True,
        "content_policy_reviewed": submission.content_policy_reviewed,
        "scheduled_at": schedule.isoformat(),
        "consent": submission.consent,
        "consent_text": submission.consent_text,
    }
    fingerprint = hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        publication = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if publication is None:
            raise LookupError("Publication was not found")
        if publication.metadata_fingerprint:
            if publication.metadata_fingerprint == fingerprint:
                return {"status": publication.status, "idempotent": True}
            raise DistributionConflict("Approval is already recorded for different publication details")
        if publication.status != "NEEDS_PUBLISH_APPROVAL" or not publication.variant_storage_key:
            raise DistributionConflict("TikTok-safe variant is not ready for publication approval")
        render = session.get(VideoRender, publication.render_id)
        if (render is None or render.version != submission.render_version
                or render.status != "VIDEO_APPROVED"):
            raise DistributionConflict("The exact approved render is no longer eligible")
        max_duration = int(creator.get("max_video_post_duration_sec") or 0)
        if max_duration <= 0:
            raise DistributionConflict("TikTok did not provide the creator's current duration limit")
        if render.duration_seconds is None or render.duration_seconds > max_duration:
            raise DistributionConflict("The approved video exceeds the current TikTok account duration limit")
        publication.metadata_snapshot = snapshot
        publication.metadata_fingerprint = fingerprint
        publication.approved_at = now
        publication.approved_by = submission.reviewer
        publication.consent_text = submission.consent_text
        publication.scheduled_at = schedule
        previous = publication.status
        publication.status = "SCHEDULED" if schedule > now else "PUBLISH_QUEUED"
        _history(session, "publication", publication.id, previous, publication.status,
                 {"reviewer": submission.reviewer, "metadata_fingerprint": fingerprint,
                  "scheduled_at": schedule.isoformat(), "consent_recorded": True},
                 actor="google_sheets_publisher")
        content = session.get(Content, publication.content_id)
        if content is not None:
            content_previous = content.status
            content.status = "PUBLISH_SCHEDULED" if schedule > now else "PUBLISH_QUEUED"
            _history(session, "content", content.id, content_previous, content.status,
                     {"publication_id": str(publication.id)})
        _outbox(session, "publication.tiktok.publish.requested", publication.id, schedule)
        return {"status": publication.status, "idempotent": False}


def _get_account_token(settings: Settings, *, force_refresh: bool = False) -> tuple[str, UUID]:
    account_id: UUID | None = None
    try:
        with SessionLocal.begin() as session:
            account = session.scalar(select(TikTokAccount).limit(1).with_for_update())
            if account is None:
                raise DistributionConflict("TikTok account is not connected")
            account_id = account.id
            token = _refresh_account_token(session, account, settings, force=force_refresh)
            return token, account.id
    except TikTokReauthorizationRequired:
        if account_id is not None:
            _mark_account_reauthorization_required(account_id)
        raise


def _set_publication_error(publication_id: UUID, code: str, status: str = "FAILED") -> None:
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or row.status in {"PUBLISHED", "CANCELLED"}:
            return
        previous = row.status
        row.status = status
        row.last_error_code = code[:120]
        row.next_status_check_at = None
        if status != "PROCESSING":
            row.upload_url_ciphertext = None
            row.upload_url_expires_at = None
            row.upload_chunk_size = None
        _history(session, "publication", row.id, previous, status, {"error_code": code[:120]})
        content = session.get(Content, row.content_id)
        if content is not None and status == "FAILED":
            prior = content.status
            content.status = "PUBLISH_FAILED"
            _history(session, "content", content.id, prior, content.status,
                     {"publication_id": str(row.id), "error_code": code[:120]})


def execute_tiktok_direct_post(publication_id: UUID, settings: Settings) -> None:
    if settings.distribution_mode != "live":
        raise DistributionConflict("Distribution is disabled")
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or row.status not in {"PUBLISH_QUEUED", "SCHEDULED"}:
            return
        now = datetime.now(timezone.utc)
        if row.scheduled_at and row.scheduled_at > now:
            return
        if not row.approved_at or not row.metadata_fingerprint or not row.variant_storage_key:
            raise DistributionConflict("Publication is missing required approval or media")
        render = session.get(VideoRender, row.render_id)
        if render is None or render.status != "VIDEO_APPROVED" or render.version != row.render_version:
            raise DistributionConflict("Approved render changed before publication")
        previous = row.status
        row.status = "UPLOADING"
        row.last_error_code = None
        _history(session, "publication", row.id, previous, row.status,
                 {"platform": "TIKTOK", "consent_checked": True})
        metadata = dict(row.metadata_snapshot)
        storage_key = row.variant_storage_key
        local_video_name = f"pabrik-tiktok-{row.id}.mp4"
        content_id = row.content_id
        render_duration = render.duration_seconds or 0
    storage = ObjectStorage(settings)
    with tempfile.TemporaryDirectory(prefix="pabrik-tiktok-") as directory:
        video_path = Path(directory) / local_video_name
        storage.get_file(storage_key, video_path)
        if not video_path.is_file() or video_path.stat().st_size < 1024:
            _set_publication_error(publication_id, "TIKTOK_MEDIA_MISSING")
            return
        token, _account_id = _get_account_token(settings)
        client = TikTokClient(settings)
        try:
            creator = client.creator_info(token)
        except TikTokApiError as exc:
            if exc.error_code in {"access_token_invalid", "scope_not_authorized"}:
                token, _account_id = _get_account_token(settings, force_refresh=True)
                try:
                    creator = client.creator_info(token)
                except TikTokApiError as retry_exc:
                    _set_publication_error(publication_id, retry_exc.error_code, "MANUAL_REVIEW")
                    return
            else:
                _set_publication_error(publication_id, exc.error_code, "MANUAL_REVIEW")
                return
        privacy_options = creator.get("privacy_level_options") or []
        if not settings.tiktok_client_audited:
            privacy_options = [value for value in privacy_options if value == "SELF_ONLY"]
        if (metadata.get("privacy_level") not in privacy_options
                or (not settings.tiktok_client_audited and metadata.get("privacy_level") != "SELF_ONLY")):
            _set_publication_error(publication_id, "TIKTOK_PRIVACY_OPTION_CHANGED")
            return
        max_duration = int(creator.get("max_video_post_duration_sec") or 0)
        if max_duration <= 0 or render_duration > max_duration:
            code = (
                "TIKTOK_DURATION_LIMIT_UNAVAILABLE" if max_duration <= 0
                else "TIKTOK_VIDEO_DURATION_EXCEEDS_ACCOUNT_LIMIT"
            )
            _set_publication_error(publication_id, code)
            return
        if ((metadata.get("allow_comments") and creator.get("comment_disabled"))
                or (metadata.get("allow_duet") and creator.get("duet_disabled"))
                or (metadata.get("allow_stitch") and creator.get("stitch_disabled"))):
            _set_publication_error(publication_id, "TIKTOK_INTERACTION_SETTING_CHANGED")
            return
        try:
            init = client.initialize_direct_post(token, metadata, video_path.stat().st_size)
        except TikTokApiError as exc:
            if exc.error_code in {"access_token_invalid", "scope_not_authorized"}:
                token, _account_id = _get_account_token(settings, force_refresh=True)
                init = client.initialize_direct_post(token, metadata, video_path.stat().st_size)
            else:
                _set_publication_error(
                    publication_id,
                    exc.error_code,
                    "MANUAL_REVIEW" if exc.retryable or exc.error_code in {
                        "TIKTOK_API_RESULT_UNKNOWN", "TIKTOK_INIT_RESPONSE_INVALID"
                    } else "FAILED",
                )
                return
        with SessionLocal.begin() as session:
            row = session.scalar(select(Publication).where(
                Publication.id == publication_id
            ).with_for_update())
            if row is None or row.status != "UPLOADING":
                return
            row.publication_id = init["publish_id"]
            row.upload_url_ciphertext = encrypt_token(settings, init["upload_url"])
            row.upload_url_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
            row.upload_chunk_size = init["chunk_size"]
        def save_progress(uploaded: int) -> None:
            with SessionLocal.begin() as session:
                row = session.scalar(select(Publication).where(
                    Publication.id == publication_id
                ).with_for_update())
                if row is not None and row.status == "UPLOADING":
                    row.uploaded_bytes = uploaded
        upload_url = decrypt_token(settings, row.upload_url_ciphertext) if row.upload_url_ciphertext else ""
        try:
            uploaded = client.upload_video(
                upload_url, video_path, init["chunk_size"], on_progress=save_progress
            )
        except TikTokApiError as exc:
            _set_publication_error(
                publication_id, exc.error_code,
                "PROCESSING" if exc.retryable else "MANUAL_REVIEW",
            )
            if exc.retryable:
                _schedule_status_check(publication_id, settings)
            return
        now = datetime.now(timezone.utc)
        with SessionLocal.begin() as session:
            row = session.scalar(select(Publication).where(
                Publication.id == publication_id
            ).with_for_update())
            if row is None:
                return
            previous = row.status
            row.status = "PROCESSING"
            row.uploaded_bytes = uploaded
            row.upload_url_ciphertext = None
            row.upload_url_expires_at = None
            row.upload_chunk_size = None
            row.next_status_check_at = now + timedelta(seconds=settings.tiktok_status_poll_seconds)
            row.last_error_code = None
            _history(session, "publication", row.id, previous, row.status,
                     {"tikTok_publish_id": row.publication_id})
            content = session.get(Content, content_id)
            if content is not None:
                prior = content.status
                content.status = "PUBLISHING"
                _history(session, "content", content.id, prior, content.status,
                         {"publication_id": str(row.id)})
            _outbox(session, "publication.tiktok.status.requested", row.id, row.next_status_check_at)


def _schedule_status_check(publication_id: UUID, settings: Settings) -> None:
    when = datetime.now(timezone.utc) + timedelta(seconds=settings.tiktok_status_poll_seconds)
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or not row.publication_id:
            return
        row.status = "PROCESSING"
        row.next_status_check_at = when
        _outbox(session, "publication.tiktok.status.requested", row.id, when)


def _resume_tiktok_upload(publication_id: UUID, provider_uploaded_bytes: int,
                          settings: Settings) -> None:
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or row.status != "PROCESSING":
            return
        if not row.upload_url_ciphertext or not row.upload_chunk_size or not row.variant_storage_key:
            missing_upload_state = True
        else:
            missing_upload_state = False
            upload_expiry = row.upload_url_expires_at
            storage_key = row.variant_storage_key
            upload_url = decrypt_token(settings, row.upload_url_ciphertext)
            chunk_size = row.upload_chunk_size
            local_uploaded_bytes = row.uploaded_bytes
    if missing_upload_state:
        _schedule_status_check(publication_id, settings)
        return
    if upload_expiry is None or upload_expiry <= datetime.now(timezone.utc):
        _set_publication_error(publication_id, "TIKTOK_UPLOAD_URL_EXPIRED", "MANUAL_REVIEW")
        return

    storage = ObjectStorage(settings)
    with tempfile.TemporaryDirectory(prefix="pabrik-tiktok-resume-") as directory:
        video_path = Path(directory) / f"pabrik-tiktok-{publication_id}.mp4"
        try:
            storage.get_file(storage_key, video_path)
        except Exception:
            _schedule_status_check(publication_id, settings)
            return
        total = video_path.stat().st_size
        offset = max(local_uploaded_bytes, provider_uploaded_bytes)
        if offset < 0 or offset > total or (offset < total and offset % chunk_size != 0):
            _set_publication_error(publication_id, "TIKTOK_UPLOAD_OFFSET_INVALID", "MANUAL_REVIEW")
            return
        try:
            client = TikTokClient(settings)
            uploaded = client.upload_video(
                upload_url,
                video_path,
                chunk_size,
                offset=offset,
                on_progress=lambda sent: _save_upload_progress(publication_id, sent),
            )
        except TikTokApiError as exc:
            if exc.retryable:
                _schedule_status_check(publication_id, settings)
            else:
                _set_publication_error(publication_id, exc.error_code, "MANUAL_REVIEW")
            return
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or row.status != "PROCESSING":
            return
        row.uploaded_bytes = uploaded
        row.upload_url_ciphertext = None
        row.upload_url_expires_at = None
        row.upload_chunk_size = None
    _schedule_status_check(publication_id, settings)


def _save_upload_progress(publication_id: UUID, uploaded: int) -> None:
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is not None and row.status in {"UPLOADING", "PROCESSING"}:
            row.uploaded_bytes = uploaded


def check_tiktok_post_status(publication_id: UUID, settings: Settings) -> None:
    with SessionLocal.begin() as session:
        row = session.scalar(select(Publication).where(
            Publication.id == publication_id
        ).with_for_update())
        if row is None or row.status != "PROCESSING" or not row.publication_id:
            return
        if row.next_status_check_at and row.next_status_check_at > datetime.now(timezone.utc):
            return
        if row.status_check_attempts >= 120:
            row.status = "MANUAL_REVIEW"
            row.last_error_code = "TIKTOK_STATUS_TIMEOUT"
            row.next_status_check_at = None
            _history(session, "publication", row.id, "PROCESSING", "MANUAL_REVIEW",
                     {"error_code": row.last_error_code})
            return
        row.status_check_attempts += 1
        row.next_status_check_at = datetime.now(timezone.utc) + timedelta(
            seconds=settings.tiktok_status_poll_seconds
        )
        publish_id = row.publication_id
    token, _account_id = _get_account_token(settings)
    client = TikTokClient(settings)
    try:
        result = client.fetch_status(token, publish_id)
    except TikTokApiError as exc:
        if exc.error_code in {"access_token_invalid", "scope_not_authorized"}:
            token, _account_id = _get_account_token(settings, force_refresh=True)
            result = client.fetch_status(token, publish_id)
        elif exc.retryable:
            _schedule_status_check(publication_id, settings)
            return
        else:
            _set_publication_error(publication_id, exc.error_code, "MANUAL_REVIEW")
            return
    provider_status = str(result.get("status", ""))
    if provider_status == "PROCESSING_UPLOAD":
        uploaded_bytes = int(result.get("uploaded_bytes") or 0)
        with SessionLocal() as session:
            row = session.get(Publication, publication_id)
            upload_exists = bool(row and row.upload_url_ciphertext and row.variant_storage_key)
        if upload_exists:
            _resume_tiktok_upload(publication_id, uploaded_bytes, settings)
            return
        _schedule_status_check(publication_id, settings)
        return
    if provider_status == "PROCESSING_DOWNLOAD":
        _schedule_status_check(publication_id, settings)
        return
    if provider_status == "PUBLISH_COMPLETE":
        post_ids = result.get("publicaly_available_post_id") or result.get("publicly_available_post_id") or []
        post_id = str(post_ids[0]) if post_ids else None
        with SessionLocal() as session:
            pending = session.get(Publication, publication_id)
            public_post_waiting_for_id = bool(
                pending and pending.metadata_snapshot.get("privacy_level") != "SELF_ONLY"
                and not post_id
            )
            pending_attempts = pending.status_check_attempts if pending is not None else 120
        if public_post_waiting_for_id:
            if pending_attempts >= 120:
                _set_publication_error(
                    publication_id, "TIKTOK_PUBLIC_POST_ID_PENDING", "MANUAL_REVIEW"
                )
            else:
                _schedule_status_check(publication_id, settings)
            return
        with SessionLocal.begin() as session:
            row = session.scalar(select(Publication).where(
                Publication.id == publication_id
            ).with_for_update())
            if row is None or row.status == "PUBLISHED":
                return
            previous = row.status
            row.status = "PUBLISHED"
            row.platform_post_id = post_id
            if post_id:
                account = session.scalar(select(TikTokAccount).limit(1))
                row.publication_url = _tiktok_publication_url(
                    account.username if account is not None else None, post_id
                )
            row.published_at = datetime.now(timezone.utc)
            row.next_status_check_at = None
            row.last_error_code = None
            _history(session, "publication", row.id, previous, row.status,
                     {"platform_post_id": post_id})
            content = session.get(Content, row.content_id)
            if content is not None:
                prior = content.status
                content.status = "PUBLISHED"
                _history(session, "content", content.id, prior, content.status,
                         {"publication_id": str(row.id)})
        return
    if provider_status == "FAILED":
        _set_publication_error(publication_id, str(result.get("fail_reason") or "TIKTOK_POST_FAILED"))
        return
    _set_publication_error(publication_id, "TIKTOK_STATUS_UNRECOGNIZED", "MANUAL_REVIEW")
