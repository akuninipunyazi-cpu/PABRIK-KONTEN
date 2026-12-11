import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Content, WorkflowRun
from app.db.session import get_db
from app.schemas.ideas import (
    ContentStatusResponse,
    IdeaWebhookRequest,
    IdeaWebhookResponse,
)
from app.services.intake import (
    SourceRowConflict,
    SpreadsheetNotConfigured,
    accept_idea,
)

router = APIRouter()


def _authorize(request: Request, provided_secret: str | None) -> None:
    configured = request.app.state.settings.webhook_secret.get_secret_value()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook is not configured",
        )
    if not provided_secret or not secrets.compare_digest(configured, provided_secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook credentials",
        )


@router.post(
    "/webhooks/ideas",
    response_model=IdeaWebhookResponse,
    status_code=status.HTTP_202_ACCEPTED,
    name="receive_idea",
)
def receive_idea(
    payload: IdeaWebhookRequest,
    request: Request,
    response: Response,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> IdeaWebhookResponse:
    _authorize(request, x_webhook_secret)
    try:
        result = accept_idea(
            session,
            payload,
            request.app.state.settings.google_sheets_spreadsheet_id,
        )
    except SpreadsheetNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="spreadsheet_id is required or must be configured on the server",
        ) from exc
    except SourceRowConflict as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This source row was already accepted with different data",
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not persist the idea; retry with the same source row",
        ) from exc

    if result.idempotent:
        response.status_code = status.HTTP_200_OK
    return IdeaWebhookResponse(
        content_id=result.content_id,
        workflow_id=result.workflow_id,
        status=result.status,
        idempotent=result.idempotent,
    )


@router.get(
    "/webhooks/contents/{content_id}/status",
    response_model=ContentStatusResponse,
    name="get_content_status",
)
def get_content_status(
    content_id: UUID,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> ContentStatusResponse:
    _authorize(request, x_webhook_secret)
    content = session.get(Content, content_id)
    if content is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Content was not found",
        )

    workflow = session.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.content_id == content_id)
        .order_by(WorkflowRun.created_at.desc())
        .limit(1)
    )
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workflow was not found",
        )

    return ContentStatusResponse(
        content_id=content.id,
        status=content.status,
        workflow_status=workflow.status,
        error_code=workflow.error_code,
    )


