from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.db.models import (
    LearningInsight,
    LearningRecommendation,
    LearningRun,
    OutboxEvent,
    StatusHistory,
    WorkflowRun,
)
from app.db.session import SessionLocal
from app.learning.dataset import load_7d_dataset
from app.schemas.ideas import IdeaWebhookRequest
from app.services.intake import IntakeResult, accept_idea


class RecommendationDecisionConflict(Exception):
    """A recommendation has already received a different terminal decision."""


class RecommendationNotFound(Exception):
    """The requested recommendation does not exist."""


def _period_text(period_start: datetime | None, period_end: datetime) -> str:
    start = period_start.date().isoformat() if period_start else "all-history"
    return f"{start}/{period_end.date().isoformat()}"


def queue_learning_run(
    session: Session,
    *,
    settings: Settings,
    idempotency_key: str | None = None,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    requested_by: str = "api",
) -> tuple[LearningRun, bool]:
    now = datetime.now(timezone.utc)
    end = period_end or now
    start = period_start or (end - timedelta(days=settings.learning_lookback_days))
    key = idempotency_key or f"manual:{uuid4()}"
    run_id = uuid4()
    inserted_id = session.scalar(
        pg_insert(LearningRun)
        .values(
            id=run_id,
            idempotency_key=key,
            requested_by=requested_by,
            status="QUEUED",
            attempt_count=0,
            period_start=start,
            period_end=end,
            eligible_by_platform={},
            excluded_by_platform={},
            result_summary={},
        )
        .on_conflict_do_nothing(constraint="uq_learning_runs_idempotency_key")
        .returning(LearningRun.id)
    )
    if inserted_id is None:
        existing = session.scalar(
            select(LearningRun).where(LearningRun.idempotency_key == key)
        )
        if existing is None:
            raise RuntimeError("Learning run idempotency record could not be loaded")
        return existing, True

    session.add(
        OutboxEvent(
            topic="learning.run.requested",
            aggregate_id=run_id,
            event_payload={"run_id": str(run_id)},
            status="PENDING",
            available_at=now,
        )
    )
    session.add(
        StatusHistory(
            entity_type="learning_run",
            entity_id=run_id,
            previous_status=None,
            new_status="QUEUED",
            actor=requested_by[:80],
        )
    )
    session.flush()
    run = session.get(LearningRun, run_id)
    if run is None:
        raise RuntimeError("New learning run could not be loaded")
    return run, False


def schedule_due_learning_run(session: Session, now: datetime, settings: Settings) -> bool:
    if settings.learning_mode != "live":
        return False
    recovered = False
    stalled_runs = session.scalars(
        select(LearningRun)
        .where(
            LearningRun.status == "RUNNING",
            LearningRun.started_at <= now - timedelta(seconds=settings.workflow_lease_seconds),
        )
        .order_by(LearningRun.started_at)
        .limit(10)
        .with_for_update(skip_locked=True)
    ).all()
    for run in stalled_runs:
        previous = run.status
        if run.attempt_count >= settings.learning_retry_max_attempts:
            run.status = "FAILED"
            run.completed_at = now
            run.error_code = "LEARNING_RUN_MAX_ATTEMPTS"
        else:
            run.status = "QUEUED"
            run.started_at = None
            run.completed_at = None
            run.error_code = "LEARNING_RUN_STALLED"
            session.add(
                OutboxEvent(
                    topic="learning.run.requested",
                    aggregate_id=run.id,
                    event_payload={"run_id": str(run.id)},
                    status="PENDING",
                    available_at=now,
                )
            )
        session.add(
            StatusHistory(
                entity_type="learning_run",
                entity_id=run.id,
                previous_status=previous,
                new_status=run.status,
                actor="outbox_relay",
                details={"error_code": run.error_code},
            )
        )
        recovered = True
    iso = now.isocalendar()
    key = f"weekly:{iso.year}-W{iso.week:02d}"
    run_id = uuid4()
    period_end = now
    period_start = now - timedelta(days=settings.learning_lookback_days)
    inserted_id = session.scalar(
        pg_insert(LearningRun)
        .values(
            id=run_id,
            idempotency_key=key,
            requested_by="weekly_scheduler",
            status="QUEUED",
            attempt_count=0,
            period_start=period_start,
            period_end=period_end,
            eligible_by_platform={},
            excluded_by_platform={},
            result_summary={},
        )
        .on_conflict_do_nothing(constraint="uq_learning_runs_idempotency_key")
        .returning(LearningRun.id)
    )
    if inserted_id is None:
        return recovered
    session.add(
        OutboxEvent(
            topic="learning.run.requested",
            aggregate_id=run_id,
            event_payload={"run_id": str(run_id)},
            status="PENDING",
            available_at=now,
        )
    )
    session.add(
        StatusHistory(
            entity_type="learning_run",
            entity_id=run_id,
            previous_status=None,
            new_status="QUEUED",
            actor="weekly_scheduler",
        )
    )
    return True


def claim_learning_run(run_id: UUID) -> bool:
    with SessionLocal.begin() as session:
        run = session.scalar(
            select(LearningRun).where(LearningRun.id == run_id).with_for_update()
        )
        if run is None or run.status != "QUEUED":
            return False
        previous = run.status
        run.status = "RUNNING"
        run.attempt_count += 1
        run.started_at = datetime.now(timezone.utc)
        run.completed_at = None
        run.error_code = None
        session.add(
            StatusHistory(
                entity_type="learning_run",
                entity_id=run.id,
                previous_status=previous,
                new_status=run.status,
                actor="learning_worker",
            )
        )
        return True


def load_learning_inputs(run_id: UUID) -> dict[str, Any]:
    with SessionLocal() as session:
        run = session.get(LearningRun, run_id)
        if run is None:
            raise LookupError("Learning run was not found")
        dataset = load_7d_dataset(
            session,
            period_start=run.period_start,
            period_end=run.period_end,
        )
        period = _period_text(run.period_start, run.period_end)
        return {
            "run_id": str(run.id),
            "analysis_period": period,
            **dataset,
        }


def persist_learning_results(run_id: UUID, inputs: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    platform_results = analysis.get("platforms", {})
    eligible_by_platform: dict[str, int] = {}
    excluded_by_platform = {
        platform: dict(reasons)
        for platform, reasons in inputs.get("excluded_by_platform", {}).items()
    }
    valid_snapshot_counts = {
        platform: len(rows) for platform, rows in inputs.get("datasets", {}).items()
    }

    for platform in set(valid_snapshot_counts) | set(excluded_by_platform) | set(platform_results):
        result = platform_results.get(platform, {})
        summary = result.get("summary", {})
        model_count = int(summary.get("eligible_model_count", 0))
        eligible_by_platform[platform] = model_count
        missing_features = max(0, valid_snapshot_counts.get(platform, 0) - model_count)
        if missing_features:
            excluded_by_platform.setdefault(platform, {})["incomplete_prepublication_features"] = missing_features

    with SessionLocal.begin() as session:
        run = session.scalar(select(LearningRun).where(LearningRun.id == run_id).with_for_update())
        if run is None:
            raise LookupError("Learning run was not found")
        if run.status != "RUNNING":
            return {"run_id": str(run_id), "status": run.status}

        for platform, result in platform_results.items():
            for item in result.get("insights", []):
                session.add(
                    LearningInsight(
                        run_id=run_id,
                        analysis_period=analysis["analysis_period"],
                        platform=platform,
                        category=item.get("category"),
                        insight_type=item["insight_type"],
                        insight=item["insight"],
                        confidence=item.get("confidence"),
                        recommendation=item.get("recommendation"),
                        evidence_json=item.get("evidence_json", {}),
                        source_publication_ids=item.get("source_publication_ids", []),
                    )
                )
            for item in result.get("recommendations", []):
                session.add(LearningRecommendation(run_id=run_id, **item))

        has_descriptive_data = any(valid_snapshot_counts.values())
        previous_status = run.status
        run.status = "COMPLETED" if has_descriptive_data else "INSUFFICIENT_DATA"
        run.eligible_by_platform = eligible_by_platform
        run.excluded_by_platform = excluded_by_platform
        run.result_summary = {
            "analysis_period": analysis.get("analysis_period"),
            "source_publication_count": inputs.get("source_count", 0),
            "valid_7d_snapshot_count": valid_snapshot_counts,
            "platforms": platform_results,
        }
        run.completed_at = now
        run.error_code = None
        session.add(
            StatusHistory(
                entity_type="learning_run",
                entity_id=run.id,
                previous_status=previous_status,
                new_status=run.status,
                actor="learning_graph",
            )
        )
        return {"run_id": str(run_id), "status": run.status, **run.result_summary}


def fail_learning_run(
    run_id: UUID,
    error_code: str,
    settings: Settings,
    *,
    retryable: bool = False,
) -> str:
    with SessionLocal.begin() as session:
        run = session.scalar(select(LearningRun).where(LearningRun.id == run_id).with_for_update())
        if run is None or run.status in {"COMPLETED", "INSUFFICIENT_DATA"}:
            return "SKIPPED"
        previous = run.status
        run.error_code = error_code[:120]
        now = datetime.now(timezone.utc)
        retry = retryable and run.attempt_count < settings.learning_retry_max_attempts
        run.status = "QUEUED" if retry else "FAILED"
        run.completed_at = None if retry else now
        if retry:
            run.started_at = None
            delay = settings.learning_retry_base_seconds * (2 ** max(0, run.attempt_count - 1))
            session.add(
                OutboxEvent(
                    topic="learning.run.requested",
                    aggregate_id=run.id,
                    event_payload={"run_id": str(run.id)},
                    status="PENDING",
                    available_at=now + timedelta(seconds=min(delay, 3600)),
                )
            )
        session.add(
            StatusHistory(
                entity_type="learning_run",
                entity_id=run.id,
                previous_status=previous,
                new_status=run.status,
                actor="learning_worker",
                details={"error_code": run.error_code, "retry_pending": retry},
            )
        )
        return run.status


def get_learning_run(session: Session, run_id: UUID) -> LearningRun | None:
    return session.get(LearningRun, run_id)


def list_learning_recommendations(
    session: Session,
    *,
    decision: str | None = "PENDING_REVIEW",
    limit: int = 200,
) -> list[LearningRecommendation]:
    statement = select(LearningRecommendation).order_by(LearningRecommendation.created_at.desc())
    if decision:
        statement = statement.where(LearningRecommendation.decision == decision)
    return list(session.scalars(statement.limit(limit)).all())


def list_learning_insights(
    session: Session,
    *,
    run_id: UUID | None = None,
    limit: int = 500,
) -> list[LearningInsight]:
    statement = select(LearningInsight).order_by(LearningInsight.created_at.desc())
    if run_id is not None:
        statement = statement.where(LearningInsight.run_id == run_id)
    return list(session.scalars(statement.limit(limit)).all())


def submit_recommendation_decision(
    session: Session,
    *,
    recommendation_id: UUID,
    payload: Any,
    settings: Settings,
) -> dict[str, Any]:
    recommendation = session.scalar(
        select(LearningRecommendation)
        .where(LearningRecommendation.id == recommendation_id)
        .with_for_update()
    )
    if recommendation is None:
        raise RecommendationNotFound

    if recommendation.decision in {"ACCEPTED", "REJECTED"}:
        if recommendation.decision != payload.decision:
            raise RecommendationDecisionConflict
        workflow_id = None
        if recommendation.content_id is not None:
            workflow = session.scalar(
                select(WorkflowRun)
                .where(WorkflowRun.content_id == recommendation.content_id)
                .order_by(WorkflowRun.created_at.desc())
                .limit(1)
            )
            workflow_id = workflow.id if workflow else None
        return {
            "recommendation_id": recommendation.id,
            "decision": recommendation.decision,
            "content_id": recommendation.content_id,
            "workflow_id": workflow_id,
            "reviewed_at": recommendation.reviewed_at,
            "idempotent": True,
        }

    try:
        content_id = None
        workflow_id = None
        if payload.decision == "ACCEPTED":
            idea_payload = IdeaWebhookRequest(
                spreadsheet_id=payload.spreadsheet_id,
                sheet_id=payload.sheet_id,
                row_id=payload.row_id,
                idea=payload.idea,
                category=payload.category,
                target_audience=payload.target_audience,
                domain_knowledge=payload.domain_knowledge,
            )
            intake_result: IntakeResult = accept_idea(
                session,
                idea_payload,
                settings.google_sheets_spreadsheet_id,
                source_row_key_override=f"learning-recommendation:{recommendation.id}",
                commit=False,
            )
            content_id = intake_result.content_id
            workflow_id = intake_result.workflow_id

        recommendation.decision = payload.decision
        recommendation.reviewer = payload.reviewer
        recommendation.rejection_reason = payload.reason if payload.decision == "REJECTED" else None
        recommendation.reviewed_at = datetime.now(timezone.utc)
        recommendation.content_id = content_id
        session.add(
            StatusHistory(
                entity_type="learning_recommendation",
                entity_id=recommendation.id,
                previous_status="PENDING_REVIEW",
                new_status=payload.decision,
                actor="google_sheets",
                details={
                    "reviewer": recommendation.reviewer,
                    "content_id": str(content_id) if content_id else None,
                },
            )
        )
        session.commit()
        return {
            "recommendation_id": recommendation.id,
            "decision": recommendation.decision,
            "content_id": content_id,
            "workflow_id": workflow_id,
            "reviewed_at": recommendation.reviewed_at,
            "idempotent": False,
        }
    except Exception:
        session.rollback()
        raise
