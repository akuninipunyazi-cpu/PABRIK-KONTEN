from datetime import datetime, timedelta, timezone
from math import ceil

from fastapi import APIRouter, Header, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.webhooks import _authorize
from app.db.models import (
    AgentRun,
    AnalyticsCollectionJob,
    OutboxEvent,
    Publication,
    VideoRender,
    WorkflowRun,
)
from app.db.session import SessionLocal

router = APIRouter(prefix="/webhooks/operations", tags=["operations"])


def _status_counts(session: Session, model, since: datetime) -> dict[str, int]:
    rows = session.execute(
        select(model.status, func.count())
        .where(model.created_at >= since)
        .group_by(model.status)
    ).all()
    return {str(status): int(count) for status, count in rows}


def _percentile(values: list[int], percentile: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, ceil(percentile * len(ordered)) - 1)
    return ordered[index]


@router.get("/metrics", name="operations_metrics")
def operations_metrics(
    request: Request,
    window_hours: int = Query(default=168, ge=1, le=720),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict:
    _authorize(request, x_webhook_secret)
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=window_hours)
    with SessionLocal() as session:
        totals = session.execute(
            select(
                func.count(AgentRun.id),
                func.coalesce(func.sum(AgentRun.input_tokens), 0),
                func.coalesce(func.sum(AgentRun.output_tokens), 0),
                func.sum(AgentRun.estimated_cost_usd),
            ).where(AgentRun.started_at >= since)
        ).one()
        durations = [
            int(value)
            for value in session.scalars(
                select(AgentRun.duration_ms)
                .where(AgentRun.started_at >= since, AgentRun.duration_ms.is_not(None))
                .order_by(AgentRun.started_at.desc())
                .limit(10000)
            ).all()
        ]
        provider_rows = session.execute(
            select(
                AgentRun.provider,
                AgentRun.model,
                AgentRun.status,
                func.count(),
                func.coalesce(func.sum(AgentRun.input_tokens), 0),
                func.coalesce(func.sum(AgentRun.output_tokens), 0),
                func.sum(AgentRun.estimated_cost_usd),
            )
            .where(AgentRun.started_at >= since)
            .group_by(AgentRun.provider, AgentRun.model, AgentRun.status)
        ).all()
        outbox_rows = session.execute(
            select(OutboxEvent.created_at, OutboxEvent.dispatched_at)
            .where(
                OutboxEvent.created_at >= since,
                OutboxEvent.dispatched_at.is_not(None),
            )
            .order_by(OutboxEvent.created_at.desc())
            .limit(10000)
        ).all()
        queue_ages = [
            max(0, int((dispatched - created).total_seconds() * 1000))
            for created, dispatched in outbox_rows
            if dispatched is not None
        ]

        return {
            "window": {
                "from": since.isoformat(),
                "to": now.isoformat(),
                "hours": window_hours,
            },
            "workflow_status_counts": _status_counts(session, WorkflowRun, since),
            "render_status_counts": _status_counts(session, VideoRender, since),
            "publication_status_counts": _status_counts(session, Publication, since),
            "analytics_job_status_counts": _status_counts(
                session, AnalyticsCollectionJob, since
            ),
            "outbox_status_counts": _status_counts(session, OutboxEvent, since),
            "agent_runs": {
                "count": int(totals[0] or 0),
                "input_tokens": int(totals[1] or 0),
                "output_tokens": int(totals[2] or 0),
                "estimated_cost_usd": (
                    round(float(totals[3]), 8) if totals[3] is not None else None
                ),
                "duration_ms_p50": _percentile(durations, 0.50),
                "duration_ms_p95": _percentile(durations, 0.95),
                "by_provider_model_status": [
                    {
                        "provider": provider,
                        "model": model,
                        "status": status,
                        "count": int(count),
                        "input_tokens": int(input_tokens or 0),
                        "output_tokens": int(output_tokens or 0),
                        "estimated_cost_usd": (
                            round(float(cost), 8) if cost is not None else None
                        ),
                    }
                    for (
                        provider,
                        model,
                        status,
                        count,
                        input_tokens,
                        output_tokens,
                        cost,
                    ) in provider_rows
                ],
            },
            "outbox_dispatch": {
                "dispatched_count": len(queue_ages),
                "queue_age_ms_p50": _percentile(queue_ages, 0.50),
                "queue_age_ms_p95": _percentile(queue_ages, 0.95),
            },
        }
