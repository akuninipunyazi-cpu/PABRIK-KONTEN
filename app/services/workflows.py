from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from app.config.settings import Settings
from app.db.models import Content, ContentIdea, StatusHistory, WorkflowRun
from app.db.session import SessionLocal


def claim_workflow(workflow_id: UUID, settings: Settings) -> bool:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        workflow = session.scalar(
            select(WorkflowRun)
            .where(WorkflowRun.id == workflow_id)
            .with_for_update()
        )
        if workflow is None:
            return False
        lease_expired = workflow.lease_expires_at is None or workflow.lease_expires_at <= now
        resumable_statuses = {
            "RUNNING",
            "IDEA_VALIDATED",
            "RESEARCHING",
            "FACT_CHECKING",
            "STRATEGIZING",
            "SCRIPT_GENERATING",
            "SCRIPT_QC",
            "SCRIPT_REVISION_REQUESTED",
        }
        claimable = workflow.status in {"QUEUED", "FAILED"} or (
            workflow.status in resumable_statuses
            and lease_expired
            and (workflow.status != "IDEA_VALIDATED" or workflow.lease_expires_at is not None)
        )
        if not claimable:
            return False
        previous = workflow.status
        workflow.status = "RUNNING"
        workflow.attempt_count += 1
        workflow.lease_expires_at = now + timedelta(seconds=settings.workflow_lease_seconds)
        workflow.started_at = now
        workflow.error_code = None
        session.add(
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow_id,
                previous_status=previous,
                new_status="RUNNING",
                actor="celery_worker",
            )
        )
    return True


def load_workflow_state(workflow_id: UUID) -> dict:
    with SessionLocal() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            raise LookupError("Workflow run not found")
        idea = session.get(ContentIdea, workflow.idea_id)
        content = session.get(Content, workflow.content_id)
        if idea is None or content is None:
            raise LookupError("Workflow source records are incomplete")
        return {
            "idea_id": str(idea.id),
            "content_id": str(content.id),
            "workflow_id": str(workflow.id),
            "source_row_key": idea.sheet_row_id,
            "raw_idea": idea.raw_idea,
            "category": idea.category,
            "target_audience": idea.target_audience,
            "domain_knowledge": idea.domain_knowledge,
            "status": idea.status,
            "error_code": None,
        }


def finish_workflow(workflow_id: UUID, result: dict) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            raise LookupError("Workflow run not found")
        content = session.get(Content, workflow.content_id)
        idea = session.get(ContentIdea, workflow.idea_id)
        if content is None or idea is None:
            raise LookupError("Workflow source records are incomplete")

        next_status = result["status"]
        previous_workflow_status = workflow.status
        is_validated_handoff = next_status == "IDEA_VALIDATED"
        workflow.status = "IDEA_VALIDATED" if is_validated_handoff else (
            "COMPLETED" if next_status == "NEEDS_REVISION" else "FAILED"
        )
        workflow.error_code = result.get("error_code")
        workflow.completed_at = None if is_validated_handoff else now
        if not is_validated_handoff:
            workflow.lease_expires_at = None

        for entity_type, entity, entity_id in (
            ("content_idea", idea, idea.id),
            ("content", content, content.id),
        ):
            previous = entity.status
            entity.status = next_status
            if previous != next_status:
                session.add(
                    StatusHistory(
                        entity_type=entity_type,
                        entity_id=entity_id,
                        previous_status=previous,
                        new_status=next_status,
                        actor="langgraph",
                        details={"workflow_id": str(workflow_id)},
                    )
                )
        session.add(
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow.id,
                previous_status=previous_workflow_status,
                new_status=workflow.status,
                actor="langgraph",
                details={"error_code": result.get("error_code")},
            )
        )


def fail_workflow(workflow_id: UUID, error_code: str, *, terminal: bool = False) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            return
        previous = workflow.status
        failed_status = "MANUAL_REVIEW" if terminal else "FAILED"
        workflow.status = failed_status
        workflow.error_code = error_code[:120]
        workflow.lease_expires_at = None
        if not terminal:
            workflow.completed_at = None
            session.add(
                StatusHistory(
                    entity_type="workflow_run",
                    entity_id=workflow.id,
                    previous_status=previous,
                    new_status=failed_status,
                    actor="celery_worker",
                    details={"error_code": error_code[:120], "retry_pending": True},
                )
            )
            return

        content = session.get(Content, workflow.content_id)
        idea = session.get(ContentIdea, workflow.idea_id)
        for entity_type, entity in (("content", content), ("content_idea", idea)):
            if entity is not None:
                old_status = entity.status
                entity.status = failed_status
                session.add(
                    StatusHistory(
                        entity_type=entity_type,
                        entity_id=entity.id,
                        previous_status=old_status,
                        new_status=failed_status,
                        actor="celery_worker",
                        details={"error_code": error_code[:120]},
                    )
                )
        session.add(
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow.id,
                previous_status=previous,
                new_status=failed_status,
                actor="celery_worker",
                details={"error_code": error_code[:120], "failed_at": now.isoformat()},
            )
        )


def run_checkpointer_setup(settings: Settings) -> None:
    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(settings.checkpoint_database_url) as checkpointer:
        checkpointer.setup()
