from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Content, ContentIdea, OutboxEvent, StatusHistory, WorkflowRun
from app.schemas.ideas import IdeaWebhookRequest


class SourceRowConflict(Exception):
    """A source row was already accepted with different content."""


class SpreadsheetNotConfigured(Exception):
    """No spreadsheet identity was supplied or configured."""


@dataclass(frozen=True)
class IntakeResult:
    idea_id: UUID
    content_id: UUID
    workflow_id: UUID
    status: str
    idempotent: bool


def _fingerprint(payload: IdeaWebhookRequest) -> str:
    canonical = {
        "idea_id": payload.idea_id,
        "idea": payload.idea,
        "category": payload.category,
        "target_audience": payload.target_audience,
        "domain_knowledge": payload.domain_knowledge,
    }
    serialized = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _existing_result(
    session: Session, source_row_key: str, fingerprint: str
) -> IntakeResult | None:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.source == "google_sheets",
            ContentIdea.sheet_row_id == source_row_key,
        )
    )
    if idea is None:
        return None
    if idea.payload_fingerprint != fingerprint:
        raise SourceRowConflict

    content = session.scalar(select(Content).where(Content.idea_id == idea.id).order_by(Content.created_at))
    if content is None:
        raise RuntimeError("Accepted idea is missing its content record")
    workflow = session.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.content_id == content.id)
        .order_by(WorkflowRun.created_at)
    )
    if workflow is None:
        raise RuntimeError("Accepted idea is missing its workflow record")
    return IntakeResult(
        idea_id=idea.id,
        content_id=content.id,
        workflow_id=workflow.id,
        status=idea.status,
        idempotent=True,
    )


def accept_idea(
    session: Session,
    payload: IdeaWebhookRequest,
    configured_spreadsheet_id: str | None,
    *,
    source_row_key_override: str | None = None,
    commit: bool = True,
) -> IntakeResult:
    spreadsheet_id = payload.spreadsheet_id or configured_spreadsheet_id
    if not spreadsheet_id:
        raise SpreadsheetNotConfigured

    source_row_key = source_row_key_override or f"{spreadsheet_id}:{payload.sheet_id}:{payload.row_id}"
    fingerprint = _fingerprint(payload)
    existing = _existing_result(session, source_row_key, fingerprint)
    if existing:
        return existing

    idea_uuid = uuid4()
    content_uuid = uuid4()
    idea = ContentIdea(
        id=idea_uuid,
        source_idea_id=payload.idea_id,
        raw_idea=payload.idea,
        category=payload.category,
        target_audience=payload.target_audience,
        domain_knowledge=payload.domain_knowledge,
        source="google_sheets",
        spreadsheet_id=spreadsheet_id,
        sheet_id=str(payload.sheet_id),
        sheet_row_id=source_row_key,
        payload_fingerprint=fingerprint,
        status="IDEA_RECEIVED",
    )
    content = Content(
        id=content_uuid,
        idea_id=idea.id,
        target_audience=payload.target_audience,
        status="IDEA_RECEIVED",
    )
    workflow_id = uuid4()
    workflow = WorkflowRun(
        id=workflow_id,
        content_id=content.id,
        idea_id=idea.id,
        thread_id=str(workflow_id),
        status="QUEUED",
    )
    session.add_all(
        [
            idea,
            content,
            workflow,
            StatusHistory(
                entity_type="content_idea",
                entity_id=idea.id,
                previous_status=None,
                new_status="IDEA_RECEIVED",
                actor="google_sheets_webhook",
            ),
            StatusHistory(
                entity_type="content",
                entity_id=content.id,
                previous_status=None,
                new_status="IDEA_RECEIVED",
                actor="google_sheets_webhook",
            ),
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow.id,
                previous_status=None,
                new_status="QUEUED",
                actor="google_sheets_webhook",
            ),
            OutboxEvent(
                topic="idea.workflow.requested",
                aggregate_id=workflow.id,
                event_payload={"workflow_id": str(workflow.id)},
                status="PENDING",
                available_at=datetime.now(timezone.utc),
            ),
        ]
    )
    if commit:
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = _existing_result(session, source_row_key, fingerprint)
            if existing:
                return existing
            raise
    else:
        session.flush()

    return IntakeResult(
        idea_id=idea.id,
        content_id=content.id,
        workflow_id=workflow.id,
        status=idea.status,
        idempotent=False,
    )
