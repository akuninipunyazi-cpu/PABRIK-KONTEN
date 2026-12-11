from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    AgentRun,
    Approval,
    Content,
    ContentIdea,
    ContentStrategy,
    OutboxEvent,
    ResearchBrief,
    ResearchSource,
    Script,
    StatusHistory,
    WorkflowRun,
)
from app.db.session import SessionLocal
from app.intelligence.schemas import (
    FactCheckOutput,
    QCOutput,
    ResearchBriefOutput,
    ScriptOutput,
    SourceCandidate,
    StrategyOutput,
)

logger = logging.getLogger("pabrik_konten.agent_runs")


class ReviewConflict(Exception):
    pass


def _version(session: Session, model, content_id: UUID) -> int:
    current = session.scalar(select(func.max(model.version)).where(model.content_id == content_id))
    return (current or 0) + 1


def _payload_hash(value: dict) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_content_context(workflow_id: UUID) -> dict:
    with SessionLocal() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            raise LookupError("Workflow run not found")
        idea = session.get(ContentIdea, workflow.idea_id)
        content = session.get(Content, workflow.content_id)
        if idea is None or content is None:
            raise LookupError("Workflow source records are incomplete")
        return {
            "workflow_id": str(workflow.id),
            "content_id": str(content.id),
            "idea_id": str(idea.id),
            "raw_idea": idea.raw_idea,
            "category": idea.category,
            "target_audience": idea.target_audience,
            "domain_knowledge": idea.domain_knowledge,
            "status": content.status,
        }


def update_stage(workflow_id: UUID, status: str, *, actor: str = "content_intelligence") -> None:
    with SessionLocal.begin() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            raise LookupError("Workflow run not found")
        content = session.get(Content, workflow.content_id)
        idea = session.get(ContentIdea, workflow.idea_id)
        if content is None or idea is None:
            raise LookupError("Workflow source records are incomplete")

        for entity_type, entity in (("content", content), ("content_idea", idea)):
            previous = entity.status
            if previous != status:
                entity.status = status
                session.add(
                    StatusHistory(
                        entity_type=entity_type,
                        entity_id=entity.id,
                        previous_status=previous,
                        new_status=status,
                        actor=actor,
                        details={"workflow_id": str(workflow_id)},
                    )
                )
        previous_workflow_status = workflow.status
        workflow.status = status
        workflow.completed_at = None
        if status == "WAITING_SCRIPT_APPROVAL":
            workflow.lease_expires_at = None
        if previous_workflow_status != status:
            session.add(
                StatusHistory(
                    entity_type="workflow_run",
                    entity_id=workflow.id,
                    previous_status=previous_workflow_status,
                    new_status=status,
                    actor=actor,
                )
            )


def record_agent_run(
    workflow_id: UUID,
    content_id: UUID,
    *,
    agent_name: str,
    provider: str,
    input_data: dict,
    output_metadata: dict,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    estimated_cost_usd: float | None = None,
    duration_ms: int | None = None,
    status: str = "COMPLETED",
    error_code: str | None = None,
) -> None:
    with SessionLocal.begin() as session:
        session.add(
            AgentRun(
                workflow_id=workflow_id,
                content_id=content_id,
                agent_name=agent_name,
                status=status,
                provider=provider,
                model=model,
                input_fingerprint=_payload_hash(input_data),
                output_metadata=output_metadata,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_usd=estimated_cost_usd,
                duration_ms=duration_ms,
                error_code=error_code,
                completed_at=datetime.now(timezone.utc),
            )
        )
    logger.info(
        "agent_run_recorded",
        extra={"event_data": {
            "workflow_id": str(workflow_id),
            "content_id": str(content_id),
            "agent_name": agent_name,
            "provider": provider,
            "model": model,
            "status": status,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost_usd": estimated_cost_usd,
            "duration_ms": duration_ms,
            "error_code": error_code,
        }},
    )


def save_research(
    content_id: UUID,
    brief: ResearchBriefOutput,
    sources: list[SourceCandidate],
) -> UUID:
    with SessionLocal.begin() as session:
        version = _version(session, ResearchBrief, content_id)
        brief_payload = brief.model_dump(mode="json")
        row = ResearchBrief(content_id=content_id, version=version, payload=brief_payload)
        session.add(row)
        session.flush()
        for source in sources:
            data = source.model_dump(mode="json")
            session.add(
                ResearchSource(
                    content_id=content_id,
                    research_brief_id=row.id,
                    url=data["url"],
                    title=data["title"],
                    publisher=data.get("publisher"),
                    published_at=_parse_date(data.get("published_at")),
                    evidence=data.get("evidence"),
                    metadata_json=data.get("metadata", {}),
                )
            )
        return row.id


def save_fact_check(research_brief_id: UUID, report: FactCheckOutput) -> None:
    with SessionLocal.begin() as session:
        brief = session.get(ResearchBrief, research_brief_id)
        if brief is None:
            raise LookupError("Research brief not found")
        brief.payload = {**brief.payload, "fact_check": report.model_dump(mode="json")}


def save_strategy(content_id: UUID, research_brief_id: UUID, strategy: StrategyOutput) -> UUID:
    with SessionLocal.begin() as session:
        version = _version(session, ContentStrategy, content_id)
        row = ContentStrategy(
            content_id=content_id,
            research_brief_id=research_brief_id,
            version=version,
            payload=strategy.model_dump(mode="json"),
        )
        session.add(row)
        session.flush()
        content = session.get(Content, content_id)
        if content is not None:
            content.content_angle = strategy.angle
            content.format = strategy.format
        return row.id


def save_script(
    content_id: UUID,
    research_brief_id: UUID,
    strategy_id: UUID,
    script: ScriptOutput,
) -> tuple[UUID, int]:
    payload = script.model_dump(mode="json")
    body = "\n\n".join(
        [
            f"TITLE: {script.title}",
            f"ANGLE: {script.angle}",
            f"HOOK: {script.hook}",
            *[f"{beat.label} ({beat.estimated_seconds}s): {beat.narration}" for beat in script.beats],
            f"CTA: {script.cta}",
            f"CAPTION: {script.caption}",
            "HASHTAGS: " + " ".join(script.hashtags),
        ]
    )
    with SessionLocal.begin() as session:
        version = _version(session, Script, content_id)
        row = Script(
            content_id=content_id,
            version=version,
            body=body,
            structured_content=payload,
            qc_report={},
            research_brief_id=research_brief_id,
            strategy_id=strategy_id,
            status="DRAFT",
        )
        session.add(row)
        session.flush()
        content = session.get(Content, content_id)
        if content is not None:
            content.title = script.title
            content.duration = script.estimated_duration_seconds
        session.add(
            StatusHistory(
                entity_type="script",
                entity_id=row.id,
                previous_status=None,
                new_status="DRAFT",
                actor="scriptwriter",
                details={"content_id": str(content_id), "version": version},
            )
        )
        return row.id, version


def save_qc(script_id: UUID, report: QCOutput) -> None:
    with SessionLocal.begin() as session:
        script = session.get(Script, script_id)
        if script is None:
            raise LookupError("Script not found")
        previous = script.status
        script.qc_report = report.model_dump(mode="json")
        script.status = "WAITING_SCRIPT_APPROVAL" if report.passed else "QC_FAILED"
        session.add(
            StatusHistory(
                entity_type="script",
                entity_id=script.id,
                previous_status=previous,
                new_status=script.status,
                actor="script_qc",
                details={"finding_count": len(report.findings)},
            )
        )


def finish_content_workflow(workflow_id: UUID, status: str, *, error_code: str | None = None) -> None:
    with SessionLocal.begin() as session:
        workflow = session.get(WorkflowRun, workflow_id)
        if workflow is None:
            raise LookupError("Workflow run not found")
        content = session.get(Content, workflow.content_id)
        idea = session.get(ContentIdea, workflow.idea_id)
        if content is None or idea is None:
            raise LookupError("Workflow source records are incomplete")
        complete = status in {"SCRIPT_APPROVED", "MOCK_SCRIPT_APPROVED", "NEEDS_REVISION", "MANUAL_REVIEW"}
        for entity_type, entity in (("content", content), ("content_idea", idea)):
            previous = entity.status
            if previous != status:
                entity.status = status
                session.add(
                    StatusHistory(
                        entity_type=entity_type,
                        entity_id=entity.id,
                        previous_status=previous,
                        new_status=status,
                        actor="content_intelligence",
                        details={"workflow_id": str(workflow_id)},
                    )
                )
        previous_workflow_status = workflow.status
        workflow.status = "COMPLETED" if complete else status
        workflow.error_code = error_code
        workflow.lease_expires_at = None
        workflow.completed_at = datetime.now(timezone.utc) if complete else None
        if previous_workflow_status != workflow.status:
            session.add(
                StatusHistory(
                    entity_type="workflow_run",
                    entity_id=workflow.id,
                    previous_status=previous_workflow_status,
                    new_status=workflow.status,
                    actor="content_intelligence",
                    details={"content_status": status, "error_code": error_code},
                )
            )


def pending_script_reviews(limit: int = 100, session: Session | None = None) -> list[dict]:
    if session is not None:
        return _pending_reviews_query(session, limit)
    with SessionLocal() as owned_session:
        return _pending_reviews_query(owned_session, limit)


def _pending_reviews_query(session: Session, limit: int) -> list[dict]:
    rows = session.scalars(
        select(Script)
        .where(Script.status == "WAITING_SCRIPT_APPROVAL")
        .order_by(Script.created_at)
        .limit(limit)
    ).all()
    return [
        {
            "script_id": str(row.id),
            "content_id": str(row.content_id),
            "version": row.version,
            "body": row.body or "",
            "structured_content": row.structured_content,
            "qc_report": row.qc_report,
            "mock": row.structured_content.get("provider_mode") == "mock",
        }
        for row in rows
    ]


def latest_review_for_workflow(
    workflow_id: UUID,
    script_id: UUID,
    script_version: int,
) -> dict | None:
    with SessionLocal() as session:
        approval = session.scalar(
            select(Approval)
            .join(WorkflowRun, WorkflowRun.content_id == Approval.content_id)
            .where(
                WorkflowRun.id == workflow_id,
                Approval.script_id == script_id,
                Approval.script_version == script_version,
            )
            .order_by(Approval.created_at.desc())
            .limit(1)
        )
        if approval is None:
            return None
        return {
            "decision": approval.decision,
            "feedback": approval.feedback,
            "script_version": approval.script_version,
        }


def queue_content_intelligence(content_id: UUID) -> dict:
    with SessionLocal.begin() as session:
        content = session.scalar(select(Content).where(Content.id == content_id).with_for_update())
        if content is None:
            raise LookupError("Content not found")
        workflow = session.scalar(
            select(WorkflowRun)
            .where(WorkflowRun.content_id == content_id)
            .order_by(WorkflowRun.created_at.desc())
            .with_for_update()
            .limit(1)
        )
        if workflow is None:
            raise LookupError("Workflow was not found")
        phase2_active_statuses = {
            "QUEUED_FOR_PHASE2",
            "RESEARCHING",
            "FACT_CHECKING",
            "STRATEGIZING",
            "SCRIPT_GENERATING",
            "SCRIPT_QC",
            "SCRIPT_REVISION_REQUESTED",
            "WAITING_SCRIPT_APPROVAL",
            "SCRIPT_APPROVED",
        }
        if workflow.status in {"QUEUED", "RUNNING"} and content.status in phase2_active_statuses:
            return {"status": content.status, "idempotent": True, "workflow_id": str(workflow.id)}
        if content.status != "IDEA_VALIDATED":
            raise ReviewConflict("Only an IDEA_VALIDATED content can start Phase 2")
        if workflow.status in {"QUEUED", "RUNNING"}:
            raise ReviewConflict("The Phase 1 workflow is still running; wait for IDEA_VALIDATED")

        previous = workflow.status
        workflow.status = "QUEUED"
        workflow.error_code = None
        workflow.completed_at = None
        workflow.lease_expires_at = None
        session.add(
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow.id,
                previous_status=previous,
                new_status="QUEUED",
                actor="phase2_api",
            )
        )
        for entity_type, entity in (
            ("content", content),
            ("content_idea", session.get(ContentIdea, workflow.idea_id)),
        ):
            if entity is None:
                continue
            old_status = entity.status
            entity.status = "QUEUED_FOR_PHASE2"
            session.add(
                StatusHistory(
                    entity_type=entity_type,
                    entity_id=entity.id,
                    previous_status=old_status,
                    new_status="QUEUED_FOR_PHASE2",
                    actor="phase2_api",
                    details={"workflow_id": str(workflow.id)},
                )
            )
        session.add(
            OutboxEvent(
                topic="content.workflow.resume_requested",
                aggregate_id=workflow.id,
                event_payload={"workflow_id": str(workflow.id)},
                status="PENDING",
                available_at=datetime.now(timezone.utc),
            )
        )
        return {"status": "QUEUED_FOR_PHASE2", "idempotent": False, "workflow_id": str(workflow.id)}


def submit_script_review(script_id: UUID, submission) -> dict:
    with SessionLocal.begin() as session:
        existing = session.scalar(
            select(Approval).where(Approval.submission_key == submission.submission_key)
        )
        if existing is not None:
            if (
                existing.script_id != script_id
                or existing.script_version != submission.script_version
                or existing.decision != submission.decision
                or existing.feedback != submission.feedback
                or existing.reviewer != submission.reviewer
            ):
                raise ReviewConflict("Submission key was already used with different review data")
            current_content = session.get(Content, existing.content_id)
            return {
                "status": current_content.status if current_content is not None else "recorded",
                "idempotent": True,
            }

        script = session.scalar(select(Script).where(Script.id == script_id).with_for_update())
        if script is None:
            raise LookupError("Script not found")
        if script.version != submission.script_version or script.status != "WAITING_SCRIPT_APPROVAL":
            raise ReviewConflict("The reviewed script version is no longer awaiting approval")
        content = session.get(Content, script.content_id)
        workflow = session.scalar(
            select(WorkflowRun).where(WorkflowRun.content_id == script.content_id).order_by(WorkflowRun.created_at.desc()).limit(1)
        )
        if content is None or workflow is None:
            raise LookupError("Content workflow was not found")
        if (
            content.status != "WAITING_SCRIPT_APPROVAL"
            or workflow.status != "WAITING_SCRIPT_APPROVAL"
        ):
            raise ReviewConflict("The content workflow is no longer waiting for script review")
        previous_workflow_status = workflow.status
        previous_script_status = script.status

        session.add(
            Approval(
                content_id=script.content_id,
                script_id=script.id,
                script_version=script.version,
                decision=submission.decision,
                reviewer=submission.reviewer,
                feedback=submission.feedback,
                submission_key=submission.submission_key,
            )
        )
        old_status = content.status
        if submission.decision == "APPROVED":
            is_mock = script.structured_content.get("provider_mode") == "mock"
            next_status = "MOCK_SCRIPT_APPROVED" if is_mock else "SCRIPT_APPROVED"
            script.status = "MOCK_APPROVED" if is_mock else "APPROVED"
            workflow.status = "QUEUED" if not is_mock else "COMPLETED"
            workflow.completed_at = None if not is_mock else datetime.now(timezone.utc)
        elif submission.decision == "REVISION_REQUESTED":
            next_status = "SCRIPT_REVISION_REQUESTED"
            script.status = "REVISION_REQUESTED"
            workflow.status = "QUEUED"
            workflow.completed_at = None
        else:
            next_status = "NEEDS_REVISION"
            script.status = "REJECTED"
            workflow.status = "COMPLETED"
            workflow.completed_at = datetime.now(timezone.utc)

        session.add(
            StatusHistory(
                entity_type="script",
                entity_id=script.id,
                previous_status=previous_script_status,
                new_status=script.status,
                actor="google_sheets_reviewer",
                details={"decision": submission.decision, "script_version": script.version},
            )
        )

        content.status = next_status
        idea = session.get(ContentIdea, workflow.idea_id)
        if idea is not None:
            old_idea_status = idea.status
            idea.status = next_status
            session.add(
                StatusHistory(
                    entity_type="content_idea",
                    entity_id=idea.id,
                    previous_status=old_idea_status,
                    new_status=next_status,
                    actor="google_sheets_reviewer",
                    details={"script_id": str(script.id), "script_version": script.version},
                )
            )
        session.add(
            StatusHistory(
                entity_type="content",
                entity_id=content.id,
                previous_status=old_status,
                new_status=next_status,
                actor="google_sheets_reviewer",
                details={"script_id": str(script.id), "script_version": script.version},
            )
        )
        session.add(
            StatusHistory(
                entity_type="workflow_run",
                entity_id=workflow.id,
                previous_status=previous_workflow_status,
                new_status=workflow.status,
                actor="google_sheets_reviewer",
                details={"decision": submission.decision, "script_version": script.version},
            )
        )

        if submission.decision == "REVISION_REQUESTED" or (
            submission.decision == "APPROVED" and script.structured_content.get("provider_mode") != "mock"
        ):
            session.add(
                OutboxEvent(
                    topic="content.workflow.resume_requested",
                    aggregate_id=workflow.id,
                    event_payload={"workflow_id": str(workflow.id)},
                    status="PENDING",
                    available_at=datetime.now(timezone.utc),
                )
            )
        return {"status": next_status, "idempotent": False}


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
