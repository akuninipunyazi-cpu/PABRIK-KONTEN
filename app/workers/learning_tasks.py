from __future__ import annotations

import logging
from uuid import UUID

from app.config.settings import get_settings
from app.core.retries import is_retryable_error
from app.graphs.main import EVENT_SCHEMA_VERSION, run_main_graph
from app.learning.service import claim_learning_run, fail_learning_run
from app.workers.celery_app import celery_app

logger = logging.getLogger("pabrik_konten.learning_worker")


@celery_app.task(name="app.workers.learning_tasks.run_learning", acks_late=True)
def run_learning(
    run_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict[str, str]:
    parsed_id = UUID(run_id)
    settings = get_settings()
    if settings.learning_mode != "live" or not claim_learning_run(parsed_id):
        return {"run_id": run_id, "status": "SKIPPED"}
    try:
        result = run_main_graph(
            "learning",
            learning_run_id=run_id,
            event_schema_version=event_schema_version,
        )
        return {"run_id": run_id, "status": result.get("status", "COMPLETED")}
    except Exception as exc:
        error_code = type(exc).__name__[:120]
        retry_status = fail_learning_run(
            parsed_id,
            error_code,
            settings,
            retryable=is_retryable_error(exc, allow_database=True),
        )
        logger.error(
            "learning_run_failed",
            extra={"event_data": {"run_id": run_id, "error_code": error_code}},
        )
        return {"run_id": run_id, "status": retry_status, "error_code": error_code}
