from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, status

from app.api.webhooks import _authorize
from app.config.settings import get_settings
from app.intelligence.providers import ProviderNotConfigured, get_content_provider
from app.harness.context import brand_guidelines_ready
from app.production.schemas import VideoReviewSubmission
from app.schemas.production import (
    PendingVideoReviewsResponse,
    ProductionActionResponse,
)
from app.services.production import (
    ProductionConflict,
    pending_video_reviews,
    queue_video_production,
    submit_video_review,
)

router = APIRouter()


def _require_live_production(settings) -> None:
    if settings.production_mode != "live":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live production is disabled; set PRODUCTION_MODE=live after configuring providers",
        )
    if not brand_guidelines_ready():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Complete and approve app/harness/brand_profile.toml before production",
        )
    required = (
        settings.elevenlabs_api_key and settings.elevenlabs_api_key.get_secret_value(),
        settings.elevenlabs_voice_id,
        settings.minio_access_key and settings.minio_access_key.get_secret_value(),
        settings.minio_secret_key and settings.minio_secret_key.get_secret_value(),
        settings.video_renderer_token and settings.video_renderer_token.get_secret_value(),
    )
    if not all(required):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice generation, storage, or rendering configuration is incomplete",
        )
    try:
        provider = get_content_provider("live", settings)
    except ProviderNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No live model provider is configured for production planning",
        ) from exc
    if not callable(getattr(provider, "generate_structured", None)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Configured model provider does not support structured production planning",
        )


@router.post(
    "/webhooks/contents/{content_id}/start-production",
    response_model=ProductionActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    name="start_video_production",
)
def start_video_production(
    content_id: UUID,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> ProductionActionResponse:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    _require_live_production(settings)
    try:
        result = queue_video_production(content_id, settings)
    except ProductionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ProductionActionResponse(**result)


@router.get(
    "/webhooks/videos/reviews/pending",
    response_model=PendingVideoReviewsResponse,
    name="pending_video_reviews",
)
def list_pending_video_reviews(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> PendingVideoReviewsResponse:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    if settings.production_mode != "live":
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Video review is disabled")
    try:
        return PendingVideoReviewsResponse(reviews=pending_video_reviews(limit))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Video review preview storage is unavailable",
        ) from exc


@router.post(
    "/webhooks/renders/{render_id}/review",
    response_model=ProductionActionResponse,
    name="submit_video_review",
)
def review_video(
    render_id: UUID,
    payload: VideoReviewSubmission,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> ProductionActionResponse:
    _authorize(request, x_webhook_secret)
    try:
        result = submit_video_review(render_id, payload)
    except ProductionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ProductionActionResponse(
        content_id=result.get("content_id", ""),
        render_id=str(render_id),
        render_version=payload.render_version,
        status=result["status"], idempotent=result.get("idempotent", False),
    )
