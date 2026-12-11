from __future__ import annotations

import json
from html import escape
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.api.webhooks import _authorize
from app.config.settings import get_settings
from app.db.models import Content, OutboxEvent, Publication, StatusHistory, TikTokAccount
from app.db.session import SessionLocal
from app.distribution.tiktok import TikTokClient
from app.schemas.distribution import (
    TikTokConnectResponse,
    TikTokPrepareRequest,
    TikTokPrepareResponse,
    TikTokPublicationList,
    TikTokPublishApproval,
)
from app.services.distribution import (
    DistributionConflict,
    approve_tiktok_publication,
    complete_tiktok_authorization,
    create_tiktok_authorization,
    list_tiktok_publications,
    prepare_tiktok_publication,
    _tiktok_publication_url,
)

router = APIRouter()


def _require_live(settings) -> None:
    if settings.distribution_mode != "live":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Distribution is disabled; set DISTRIBUTION_MODE=live after setup",
        )


@router.post(
    "/webhooks/distribution/tiktok/connect",
    response_model=TikTokConnectResponse,
    name="create_tiktok_authorization",
)
def connect_tiktok(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> TikTokConnectResponse:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    if settings.distribution_mode != "live" and settings.analytics_mode != "live":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TikTok connection is disabled; enable distribution or analytics setup",
        )
    try:
        return TikTokConnectResponse(authorization_url=create_tiktok_authorization(settings))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="TikTok OAuth is not configured") from exc


@router.get("/integrations/tiktok/callback", response_class=HTMLResponse, name="tiktok_oauth_callback")
def tiktok_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    if error:
        return HTMLResponse("<h1>TikTok connection was not completed</h1>", status_code=400)
    if not code or not state:
        return HTMLResponse("<h1>Invalid TikTok authorization callback</h1>", status_code=400)
    settings = request.app.state.settings or get_settings()
    try:
        display_name = complete_tiktok_authorization(settings, code=code, state=state)
    except (DistributionConflict, RuntimeError):
        return HTMLResponse("<h1>TikTok connection failed. Start the connection again.</h1>", status_code=400)
    except Exception:
        return HTMLResponse("<h1>TikTok connection failed. Start the connection again.</h1>", status_code=502)
    return HTMLResponse(
        f"<h1>TikTok connected</h1><p>Account: {escape(display_name)}</p><p>You may close this page.</p>"
    )


@router.get(
    "/webhooks/distribution/tiktok/pending",
    response_model=TikTokPublicationList,
    name="list_tiktok_publications",
)
def pending_tiktok_publications(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> TikTokPublicationList:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    _require_live(settings)
    try:
        return TikTokPublicationList(**list_tiktok_publications(settings))
    except DistributionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="TikTok publication queue is unavailable") from exc


@router.post(
    "/webhooks/distribution/tiktok/renders/{render_id}/prepare",
    response_model=TikTokPrepareResponse,
    status_code=status.HTTP_202_ACCEPTED,
    name="prepare_tiktok_publication",
)
def prepare_tiktok(
    render_id: UUID,
    payload: TikTokPrepareRequest,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> TikTokPrepareResponse:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    _require_live(settings)
    try:
        return TikTokPrepareResponse(**prepare_tiktok_publication(render_id, payload.render_version))
    except DistributionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/webhooks/distribution/tiktok/publications/{publication_id}/approval",
    name="approve_tiktok_publication",
)
def approve_tiktok(
    publication_id: UUID,
    payload: TikTokPublishApproval,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    _require_live(settings)
    try:
        result = approve_tiktok_publication(publication_id, payload, settings)
        return {"publication_id": str(publication_id), **result}
    except DistributionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/integrations/tiktok/webhooks/content-posting", name="tiktok_content_posting_webhook")
async def tiktok_content_posting_webhook(request: Request) -> dict[str, str]:
    settings = request.app.state.settings or get_settings()
    max_payload_bytes = 1024 * 1024
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > max_payload_bytes:
        raise HTTPException(status_code=413, detail="TikTok webhook payload is too large")
    body_buffer = bytearray()
    async for chunk in request.stream():
        body_buffer.extend(chunk)
        if len(body_buffer) > max_payload_bytes:
            raise HTTPException(status_code=413, detail="TikTok webhook payload is too large")
    raw_body = bytes(body_buffer)
    client = TikTokClient(settings)
    if not client.verify_webhook(raw_body, request.headers.get("TikTok-Signature")):
        raise HTTPException(status_code=401, detail="Invalid TikTok webhook signature")
    try:
        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise ValueError("Webhook root must be an object")
        content = payload.get("content")
        if isinstance(content, str):
            content = json.loads(content)
        content = content if isinstance(content, dict) else {}
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid TikTok webhook payload")
    publish_id = str(content.get("publish_id") or payload.get("publish_id") or "")
    event_name = str(payload.get("event") or "")
    accepted_events = {
        "post.publish.complete",
        "post.publish.failed",
        "post.publish.publicly_available",
        "post.publish.no_longer_publicaly_available",
    }
    if not publish_id or event_name not in accepted_events:
        return {"status": "ignored"}
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        publication = session.scalar(select(Publication).where(
            Publication.platform == "TIKTOK", Publication.publication_id == publish_id
        ).with_for_update())
        if publication is None or publication.status in {"FAILED", "CANCELLED"}:
            return {"status": "ignored"}
        if event_name in {
            "post.publish.publicly_available",
            "post.publish.no_longer_publicaly_available",
        }:
            post_id = str(content.get("post_id") or payload.get("post_id") or "") or None
            previous = publication.status
            account = session.scalar(select(TikTokAccount).limit(1))
            if event_name == "post.publish.publicly_available":
                publication.status = "PUBLISHED"
                publication.platform_post_id = post_id or publication.platform_post_id
                publication.publication_url = _tiktok_publication_url(
                    account.username if account is not None else None,
                    publication.platform_post_id,
                )
                publication.published_at = publication.published_at or now
                publication.last_error_code = None
                content_row = session.get(Content, publication.content_id)
                if content_row is not None and content_row.status != "PUBLISHED":
                    content_previous = content_row.status
                    content_row.status = "PUBLISHED"
                    session.add(StatusHistory(
                        entity_type="content", entity_id=content_row.id,
                        previous_status=content_previous, new_status="PUBLISHED",
                        actor="tiktok_webhook",
                        details={"publication_id": str(publication.id)},
                    ))
            else:
                publication.publication_url = None
                publication.last_error_code = "TIKTOK_POST_NO_LONGER_PUBLIC"
            publication.next_status_check_at = None
            if previous != publication.status or event_name.endswith("no_longer_publicaly_available"):
                session.add(StatusHistory(
                    entity_type="publication", entity_id=publication.id,
                    previous_status=previous, new_status=publication.status,
                    actor="tiktok_webhook",
                    details={"event": event_name, "platform_post_id": publication.platform_post_id},
                ))
            return {"status": "accepted"}
        if publication.status == "PUBLISHED":
            return {"status": "ignored"}
        publication.next_status_check_at = now
        session.add(OutboxEvent(
            topic="publication.tiktok.status.requested",
            aggregate_id=publication.id,
            event_payload={"publication_id": str(publication.id)},
            status="PENDING",
            available_at=now,
        ))
    return {"status": "accepted"}
