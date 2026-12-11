from __future__ import annotations

import logging
from uuid import UUID

from app.analytics.providers import AnalyticsProviderError
from app.analytics.service import claim_job, fail_job
from app.config.settings import get_settings
from app.graphs.main import EVENT_SCHEMA_VERSION, run_main_graph
from app.workers.celery_app import celery_app

logger = logging.getLogger("pabrik_konten.analytics_worker")


@celery_app.task(name="app.workers.analytics_tasks.collect_snapshot", acks_late=True)
def collect_snapshot(
    job_id: str, event_schema_version: int = EVENT_SCHEMA_VERSION
) -> dict[str, str]:
    parsed_id = UUID(job_id)
    settings = get_settings()
    if settings.analytics_mode != "live" or not claim_job(parsed_id):
        return {"job_id": job_id, "status": "SKIPPED"}
    try:
        result = run_main_graph(
            "analytics",
            analytics_job_id=job_id,
            event_schema_version=event_schema_version,
        )
        return {"job_id": job_id, "status": result.get("status", "COMPLETED")}
    except AnalyticsProviderError as exc:
        result_status = fail_job(parsed_id, exc, settings)
        logger.warning(
            "analytics_collection_failed",
            extra={"event_data": {
                "job_id": job_id, "error_code": exc.code,
                "retryable": exc.retryable, "status": result_status,
            }},
        )
        return {"job_id": job_id, "status": result_status}
    except Exception as exc:
        safe_error = AnalyticsProviderError(
            "ANALYTICS_INTERNAL_ERROR", retryable=False
        )
        result_status = fail_job(parsed_id, safe_error, settings)
        logger.error(
            "analytics_collection_internal_error",
            extra={"event_data": {
                "job_id": job_id, "error_code": type(exc).__name__,
                "status": result_status,
            }},
        )
        return {"job_id": job_id, "status": result_status}
