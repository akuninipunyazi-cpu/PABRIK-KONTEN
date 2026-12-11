from __future__ import annotations

import logging
from uuid import UUID

from app.graphs.main import EVENT_SCHEMA_VERSION, run_main_graph
from app.core.retries import is_retryable_error
from app.services.production import transition_render
from app.workers.celery_app import celery_app

logger = logging.getLogger("pabrik_konten.production_worker")


@celery_app.task(bind=True, name="app.workers.production_tasks.process_video_production", max_retries=2)
def process_video_production(
    self, render_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict:
    parsed_id = UUID(render_id)
    try:
        result = run_main_graph(
            "production",
            render_id=render_id,
            event_schema_version=event_schema_version,
        )
        logger.info(
            "video_production_completed",
            extra={"event_data": {"render_id": render_id, "status": result["status"]}},
        )
        return result
    except Exception as exc:
        retryable = is_retryable_error(exc)
        exhausted = not retryable or self.request.retries >= self.max_retries
        logger.error(
            "video_production_failed",
            extra={
                "event_data": {
                    "render_id": render_id,
                    "error_code": type(exc).__name__,
                    "retry": not exhausted,
                }
            },
        )
        if exhausted:
            transition_render(parsed_id, "MANUAL_REVIEW", error_code=type(exc).__name__)
            return {"status": "MANUAL_REVIEW", "error_code": type(exc).__name__}
        raise self.retry(exc=exc, countdown=min(60, 2 ** (self.request.retries + 1)))
