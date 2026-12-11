from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.webhooks import _authorize
from app.db.session import get_db
from app.config.settings import get_settings
from app.harness.context import brand_guidelines_ready
from app.intelligence.schemas import (
    PendingScriptReviewsResponse,
    ReviewResponse,
    ReviewSubmission,
)
from app.intelligence.providers import ProviderNotConfigured, get_content_provider
from app.services.content_intelligence import (
    ReviewConflict,
    queue_content_intelligence,
    pending_script_reviews,
    submit_script_review,
)

router = APIRouter()


@router.get(
    "/webhooks/scripts/reviews/pending",
    response_model=PendingScriptReviewsResponse,
    name="pending_script_reviews",
)
def list_pending_reviews(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> PendingScriptReviewsResponse:
    _authorize(request, x_webhook_secret)
    return PendingScriptReviewsResponse(reviews=pending_script_reviews(limit, session))


@router.post(
    "/webhooks/contents/{content_id}/start-intelligence",
    response_model=ReviewResponse,
    name="start_content_intelligence",
)
def start_content_intelligence(
    content_id: UUID,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> ReviewResponse:
    _authorize(request, x_webhook_secret)
    settings = request.app.state.settings or get_settings()
    if settings.content_intelligence_mode == "disabled":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Content intelligence is disabled",
        )
    if settings.content_intelligence_mode == "live":
        if not brand_guidelines_ready():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approved core brand fields are required for live content generation",
            )
        try:
            get_content_provider("live", settings)
        except ProviderNotConfigured as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No approved live content provider is configured",
            ) from exc
    try:
        return ReviewResponse(**queue_content_intelligence(content_id))
    except ReviewConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/webhooks/scripts/{script_id}/review",
    response_model=ReviewResponse,
    name="submit_script_review",
)
def review_script(
    script_id: UUID,
    payload: ReviewSubmission,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> ReviewResponse:
    _authorize(request, x_webhook_secret)
    try:
        result = submit_script_review(script_id, payload)
    except ReviewConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ReviewResponse(**result)
