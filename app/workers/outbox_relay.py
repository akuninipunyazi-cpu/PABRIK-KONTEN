import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select

from app.config.settings import get_settings
from app.db.models import (
    Content,
    ContentIdea,
    LearningRun,
    OutboxEvent,
    StatusHistory,
    Publication,
    VideoRender,
    WorkflowRun,
)
from app.db.session import SessionLocal
from app.workers.celery_app import celery_app
from app.analytics.service import schedule_due_jobs
from app.learning.service import schedule_due_learning_run

logger = logging.getLogger("pabrik_konten.outbox")
MAX_DISPATCH_ATTEMPTS = 10
DISTRIBUTION_RECOVERY_DELAY = timedelta(minutes=20)
PRODUCTION_RECOVERY_DELAY = timedelta(hours=2)
WORKFLOW_RECOVERY_STATUSES = {
    "IDEA_RECEIVED": "idea.workflow.requested",
    "QUEUED_FOR_PHASE2": "content.workflow.resume_requested",
    "SCRIPT_REVISION_REQUESTED": "content.workflow.resume_requested",
    "SCRIPT_APPROVED": "content.workflow.resume_requested",
    "RESEARCHING": "content.workflow.resume_requested",
    "FACT_CHECKING": "content.workflow.resume_requested",
    "STRATEGIZING": "content.workflow.resume_requested",
    "SCRIPT_GENERATING": "content.workflow.resume_requested",
    "SCRIPT_QC": "content.workflow.resume_requested",
}
last_analytics_scan: datetime | None = None
last_learning_scan: datetime | None = None


def _mark_workflow_for_review(session, event: OutboxEvent, error_code: str) -> None:
    if event.topic == "learning.run.requested":
        run = session.get(LearningRun, event.aggregate_id)
        if run is not None and run.status == "QUEUED":
            previous = run.status
            run.status = "FAILED"
            run.error_code = error_code[:120]
            run.completed_at = datetime.now(timezone.utc)
            session.add(StatusHistory(
                entity_type="learning_run", entity_id=run.id,
                previous_status=previous, new_status=run.status,
                actor="outbox_relay", details={"error_code": run.error_code},
            ))
        return
    if event.topic.startswith("publication.tiktok."):
        publication = session.get(Publication, event.aggregate_id)
        if publication is None or publication.status in {"PUBLISHED", "CANCELLED"}:
            return
        previous = publication.status
        publication.status = "MANUAL_REVIEW"
        publication.last_error_code = error_code[:120]
        session.add(StatusHistory(
            entity_type="publication", entity_id=publication.id,
            previous_status=previous, new_status=publication.status,
            actor="outbox_relay", details={"error_code": error_code[:120]},
        ))
        return
    if event.topic == "content.production.requested":
        render = session.get(VideoRender, event.aggregate_id)
        if render is None or render.status in {"VIDEO_APPROVED", "MANUAL_REVIEW"}:
            return
        render_previous = render.status
        render.status = "MANUAL_REVIEW"
        render.error_code = error_code[:120]
        session.add(StatusHistory(
            entity_type="video_render", entity_id=render.id,
            previous_status=render_previous, new_status=render.status,
            actor="outbox_relay", details={"error_code": error_code[:120]},
        ))
        workflow = session.scalar(
            select(WorkflowRun)
            .where(WorkflowRun.content_id == render.content_id)
            .order_by(WorkflowRun.created_at.desc())
            .limit(1)
        )
        content = session.get(Content, render.content_id)
        idea = session.get(ContentIdea, workflow.idea_id) if workflow is not None else None
        for entity_type, entity in (("content", content), ("content_idea", idea)):
            if entity is None:
                continue
            previous = entity.status
            entity.status = "MANUAL_REVIEW"
            session.add(StatusHistory(
                entity_type=entity_type, entity_id=entity.id,
                previous_status=previous, new_status=entity.status,
                actor="outbox_relay", details={"error_code": error_code[:120]},
            ))
        if workflow is not None:
            previous = workflow.status
            workflow.status = "MANUAL_REVIEW"
            workflow.error_code = error_code[:120]
            workflow.lease_expires_at = None
            workflow.completed_at = datetime.now(timezone.utc)
            session.add(StatusHistory(
                entity_type="workflow_run", entity_id=workflow.id,
                previous_status=previous, new_status=workflow.status,
                actor="outbox_relay", details={"error_code": error_code[:120]},
            ))
        return

    workflow = session.get(WorkflowRun, event.aggregate_id)
    if workflow is None or workflow.status in {"COMPLETED", "MANUAL_REVIEW"}:
        return

    previous_workflow_status = workflow.status
    workflow.status = "MANUAL_REVIEW"
    workflow.error_code = error_code[:120]
    workflow.lease_expires_at = None
    for entity_type, entity in (
        ("content", session.get(Content, workflow.content_id)),
        ("content_idea", session.get(ContentIdea, workflow.idea_id)),
    ):
        if entity is not None:
            previous = entity.status
            entity.status = "MANUAL_REVIEW"
            session.add(
                StatusHistory(
                    entity_type=entity_type,
                    entity_id=entity.id,
                    previous_status=previous,
                    new_status="MANUAL_REVIEW",
                    actor="outbox_relay",
                    details={"error_code": error_code[:120]},
                )
            )
    session.add(
        StatusHistory(
            entity_type="workflow_run",
            entity_id=workflow.id,
            previous_status=previous_workflow_status,
            new_status="MANUAL_REVIEW",
            actor="outbox_relay",
            details={"error_code": error_code[:120]},
        )
    )


def _recover_stalled_distribution(session, now: datetime) -> bool:
    cutoff = now - DISTRIBUTION_RECOVERY_DELAY
    publications = session.scalars(
        select(Publication)
        .where(
            Publication.updated_at <= cutoff,
            or_(
                Publication.status.in_(
                    {"PREPARING_MEDIA", "RENDERING_MEDIA", "UPLOADING"}
                ),
                and_(
                    Publication.status.in_({"SCHEDULED", "PUBLISH_QUEUED"}),
                    Publication.scheduled_at <= now,
                ),
                and_(
                    Publication.status == "PROCESSING",
                    or_(
                        Publication.next_status_check_at.is_(None),
                        Publication.next_status_check_at <= now,
                    ),
                ),
            ),
        )
        .order_by(Publication.updated_at)
        .limit(50)
        .with_for_update(skip_locked=True)
    ).all()
    for publication in publications:
        previous = publication.status
        if previous in {"PREPARING_MEDIA", "RENDERING_MEDIA"}:
            topic = "publication.tiktok_variant.requested"
        elif previous in {"SCHEDULED", "PUBLISH_QUEUED"}:
            topic = "publication.tiktok.publish.requested"
        elif previous in {"UPLOADING", "PROCESSING"} and publication.publication_id:
            topic = "publication.tiktok.status.requested"
        else:
            topic = None

        if topic is not None:
            recent_delivery = session.scalar(
                select(OutboxEvent.id)
                .where(
                    OutboxEvent.aggregate_id == publication.id,
                    OutboxEvent.topic == topic,
                    or_(
                        OutboxEvent.status == "PENDING",
                        and_(
                            OutboxEvent.status == "DISPATCHED",
                            OutboxEvent.dispatched_at.is_not(None),
                            OutboxEvent.dispatched_at >= cutoff,
                        ),
                    ),
                )
                .limit(1)
            )
            if recent_delivery is not None:
                continue
        else:
            publication.status = "MANUAL_REVIEW"
            publication.last_error_code = "TIKTOK_INIT_OUTCOME_UNKNOWN"
            publication.next_status_check_at = None
            session.add(StatusHistory(
                entity_type="publication", entity_id=publication.id,
                previous_status=previous, new_status=publication.status,
                actor="outbox_relay",
                details={"error_code": publication.last_error_code},
            ))
            logger.warning(
                "distribution_recovery_requires_review",
                extra={"event_data": {
                    "publication_id": str(publication.id),
                    "error_code": publication.last_error_code,
                }},
            )
            return True

        if previous in {"PREPARING_MEDIA", "RENDERING_MEDIA"}:
            publication.status = "PREPARING_MEDIA"
        elif previous == "UPLOADING":
            publication.status = "PROCESSING"
            publication.next_status_check_at = now
        elif previous == "PROCESSING":
            publication.next_status_check_at = now

        session.add(OutboxEvent(
            topic=topic,
            aggregate_id=publication.id,
            event_payload={"publication_id": str(publication.id)},
            status="PENDING",
            available_at=now,
        ))
        session.add(StatusHistory(
            entity_type="publication", entity_id=publication.id,
            previous_status=previous, new_status=publication.status,
            actor="outbox_relay",
            details={"recovered_stalled_state": previous, "outbox_topic": topic},
        ))
        logger.warning(
            "distribution_work_recovered",
            extra={"event_data": {
                "publication_id": str(publication.id),
                "previous_status": previous,
                "outbox_topic": topic,
            }},
        )
        return True
    return False


def _recover_stalled_production(session, now: datetime) -> bool:
    cutoff = now - PRODUCTION_RECOVERY_DELAY
    renders = session.scalars(
        select(VideoRender)
        .where(
            VideoRender.updated_at <= cutoff,
            VideoRender.status.in_({
                "PRODUCTION_QUEUED",
                "PRODUCTION_PLANNING",
                "VOICE_GENERATING",
                "RENDERING",
                "VIDEO_QC",
            }),
        )
        .order_by(VideoRender.updated_at)
        .limit(50)
        .with_for_update(skip_locked=True)
    ).all()
    for render in renders:
        recent_event = session.scalar(
            select(OutboxEvent.id)
            .where(
                OutboxEvent.aggregate_id == render.id,
                OutboxEvent.topic == "content.production.requested",
                or_(
                    OutboxEvent.status == "PENDING",
                    and_(
                        OutboxEvent.status == "DISPATCHED",
                        OutboxEvent.dispatched_at.is_not(None),
                        OutboxEvent.dispatched_at >= cutoff,
                    ),
                ),
            )
            .limit(1)
        )
        if recent_event is not None:
            continue
        previous = render.status
        session.add(OutboxEvent(
            topic="content.production.requested",
            aggregate_id=render.id,
            event_payload={"render_id": str(render.id)},
            status="PENDING",
            available_at=now,
        ))
        session.add(StatusHistory(
            entity_type="video_render",
            entity_id=render.id,
            previous_status=previous,
            new_status=previous,
            actor="outbox_relay",
            details={"recovered_stalled_status": previous},
        ))
        logger.warning(
            "production_work_recovered",
            extra={"event_data": {
                "render_id": str(render.id),
                "content_id": str(render.content_id),
                "previous_status": previous,
            }},
        )
        return True
    return False


def _recover_stalled_workflow(session, now: datetime) -> bool:
    workflow = session.scalar(
        select(WorkflowRun)
        .where(
            WorkflowRun.status == "RUNNING",
            WorkflowRun.lease_expires_at.is_not(None),
            WorkflowRun.lease_expires_at <= now,
        )
        .order_by(WorkflowRun.lease_expires_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if workflow is None:
        return False
    content = session.get(Content, workflow.content_id)
    idea = session.get(ContentIdea, workflow.idea_id)
    content_status = content.status if content is not None else None
    topic = WORKFLOW_RECOVERY_STATUSES.get(content_status or "")
    if content is None or idea is None or topic is None:
        previous = workflow.status
        workflow.status = "MANUAL_REVIEW"
        workflow.error_code = "WORKFLOW_RECOVERY_CONTEXT_UNAVAILABLE"
        workflow.lease_expires_at = None
        workflow.completed_at = now
        for entity_type, entity in (("content", content), ("content_idea", idea)):
            if entity is None:
                continue
            entity_previous = entity.status
            entity.status = "MANUAL_REVIEW"
            session.add(StatusHistory(
                entity_type=entity_type,
                entity_id=entity.id,
                previous_status=entity_previous,
                new_status=entity.status,
                actor="outbox_relay",
                details={"error_code": workflow.error_code},
            ))
        session.add(StatusHistory(
            entity_type="workflow_run",
            entity_id=workflow.id,
            previous_status=previous,
            new_status=workflow.status,
            actor="outbox_relay",
            details={"error_code": workflow.error_code},
        ))
        logger.error(
            "workflow_recovery_requires_review",
            extra={"event_data": {
                "workflow_id": str(workflow.id),
                "content_id": str(workflow.content_id),
                "error_code": workflow.error_code,
            }},
        )
        return True

    previous = workflow.status
    workflow.status = "QUEUED"
    workflow.lease_expires_at = None
    workflow.error_code = None
    session.add(OutboxEvent(
        topic=topic,
        aggregate_id=workflow.id,
        event_payload={"workflow_id": str(workflow.id)},
        status="PENDING",
        available_at=now,
    ))
    session.add(StatusHistory(
        entity_type="workflow_run",
        entity_id=workflow.id,
        previous_status=previous,
        new_status=workflow.status,
        actor="outbox_relay",
        details={
            "recovered_stalled_status": content_status,
            "outbox_topic": topic,
        },
    ))
    logger.warning(
        "workflow_work_recovered",
        extra={"event_data": {
            "workflow_id": str(workflow.id),
            "content_id": str(workflow.content_id),
            "previous_status": previous,
            "content_status": content_status,
            "outbox_topic": topic,
        }},
    )
    return True


def dispatch_one() -> bool:
    global last_analytics_scan, last_learning_scan
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        settings = get_settings()
        if (
            settings.analytics_mode == "live"
            and (last_analytics_scan is None
                 or now - last_analytics_scan >= timedelta(seconds=settings.analytics_schedule_poll_seconds))
        ):
            schedule_due_jobs(session, now, settings)
            last_analytics_scan = now
        if (
            settings.learning_mode == "live"
            and (last_learning_scan is None
                 or now - last_learning_scan >= timedelta(seconds=settings.learning_schedule_poll_seconds))
        ):
            schedule_due_learning_run(session, now, settings)
            last_learning_scan = now
        if _recover_stalled_distribution(session, now):
            return True
        if _recover_stalled_production(session, now):
            return True
        if _recover_stalled_workflow(session, now):
            return True
        event = session.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.status == "PENDING",
                OutboxEvent.available_at <= now,
            )
            .order_by(OutboxEvent.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return False

        try:
            task_by_topic = {
                "idea.workflow.requested": (
                    "app.workers.tasks.process_idea_workflow", "workflow_id", "ideation"
                ),
                "content.workflow.resume_requested": (
                    "app.workers.tasks.process_idea_workflow", "workflow_id", "content_intelligence"
                ),
                "content.production.requested": (
                    "app.workers.production_tasks.process_video_production", "render_id", None
                ),
                "publication.tiktok_variant.requested": (
                    "app.workers.distribution_tasks.prepare_tiktok_variant", "publication_id", None
                ),
                "publication.tiktok.publish.requested": (
                    "app.workers.distribution_tasks.publish_tiktok_video", "publication_id", None
                ),
                "publication.tiktok.status.requested": (
                    "app.workers.distribution_tasks.check_tiktok_status", "publication_id", None
                ),
                "analytics.snapshot.requested": (
                    "app.workers.analytics_tasks.collect_snapshot", "job_id", None
                ),
                "learning.run.requested": (
                    "app.workers.learning_tasks.run_learning", "run_id", None
                ),
            }
            task = task_by_topic.get(event.topic)
            if task is None:
                raise ValueError("Unsupported outbox topic")
            task_name, argument_name, workflow_module = task
            task_kwargs = {"event_schema_version": event.schema_version}
            if workflow_module is not None:
                task_kwargs["workflow_module"] = workflow_module
            celery_app.send_task(
                task_name,
                args=[event.event_payload[argument_name]],
                kwargs=task_kwargs,
                task_id=str(event.id),
            )
        except Exception as exc:
            event.attempts += 1
            event.last_error_code = type(exc).__name__[:120]
            if event.attempts >= MAX_DISPATCH_ATTEMPTS:
                event.status = "FAILED"
                _mark_workflow_for_review(session, event, event.last_error_code)
            else:
                delay = min(300, 2 ** min(event.attempts, 8))
                event.available_at = now + timedelta(seconds=delay)
            logger.warning(
                "outbox_dispatch_failed",
                extra={
                    "event_data": {
                        "outbox_id": str(event.id),
                        "attempt": event.attempts,
                        "manual_review": event.status == "FAILED",
                        "error_code": type(exc).__name__,
                    }
                },
            )
        else:
            event.status = "DISPATCHED"
            event.dispatched_at = now
            event.last_error_code = None
            logger.info(
                "outbox_dispatched",
                extra={"event_data": {
                    "outbox_id": str(event.id),
                    "topic": event.topic,
                    "event_schema_version": event.schema_version,
                    "queue_age_ms": round((now - event.created_at).total_seconds() * 1000, 2),
                }},
            )
    return True


def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)
    while True:
        found = dispatch_one()
        if not found:
            time.sleep(settings.outbox_poll_interval_seconds)


if __name__ == "__main__":
    main()
