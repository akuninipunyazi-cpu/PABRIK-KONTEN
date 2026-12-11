import logging
from uuid import UUID

from app.graphs.main import EVENT_SCHEMA_VERSION, run_main_graph
from app.services.distribution import fail_distribution_task
from app.workers.celery_app import celery_app

logger = logging.getLogger("pabrik_konten.distribution_worker")


def _run(
    publication_id: str,
    action: str,
    event_schema_version: int = EVENT_SCHEMA_VERSION,
) -> dict:
    parsed_id = UUID(publication_id)
    try:
        run_main_graph(
            "distribution",
            publication_id=publication_id,
            action=action,
            event_schema_version=event_schema_version,
        )
        return {"publication_id": publication_id, "action": action, "status": "COMPLETED"}
    except Exception as exc:
        fail_distribution_task(parsed_id, type(exc).__name__)
        logger.error(
            "distribution_task_failed",
            extra={"event_data": {
                "publication_id": publication_id,
                "action": action,
                "error_code": type(exc).__name__,
            }},
        )
        return {"publication_id": publication_id, "action": action, "status": "MANUAL_REVIEW"}


@celery_app.task(name="app.workers.distribution_tasks.prepare_tiktok_variant", acks_late=True)
def prepare_tiktok_variant(
    publication_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict:
    return _run(publication_id, "prepare_variant", event_schema_version)


@celery_app.task(name="app.workers.distribution_tasks.publish_tiktok_video", acks_late=True)
def publish_tiktok_video(
    publication_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict:
    return _run(publication_id, "publish", event_schema_version)


@celery_app.task(name="app.workers.distribution_tasks.check_tiktok_status", acks_late=True)
def check_tiktok_status(
    publication_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict:
    return _run(publication_id, "check_status", event_schema_version)
