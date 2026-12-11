import logging
from uuid import UUID

from app.config.settings import get_settings
from app.core.retries import is_retryable_error
from app.graphs.main import EVENT_SCHEMA_VERSION, WorkflowModule, run_main_graph
from app.services.workflows import claim_workflow, fail_workflow
from app.workers.celery_app import celery_app

logger = logging.getLogger("pabrik_konten.worker")


@celery_app.task(
    bind=True,
    name="app.workers.tasks.process_idea_workflow",
    max_retries=3,
)
def process_idea_workflow(
    self,
    workflow_id: str,
    event_schema_version: int = EVENT_SCHEMA_VERSION,
    workflow_module: WorkflowModule = "ideation",
) -> dict[str, str]:
    parsed_id = UUID(workflow_id)
    settings = get_settings()
    if not claim_workflow(parsed_id, settings):
        return {"status": "already_claimed_or_completed"}

    try:
        result = run_main_graph(
            workflow_module,
            workflow_id=workflow_id,
            event_schema_version=event_schema_version,
        )
        return {"status": result.get("status", "UNKNOWN")}
    except Exception as exc:
        should_retry = (
            is_retryable_error(exc, allow_database=True)
            and self.request.retries < self.max_retries
        )
        fail_workflow(parsed_id, type(exc).__name__, terminal=not should_retry)
        logger.error(
            "idea_workflow_failed",
            extra={
                "event_data": {
                    "workflow_id": workflow_id,
                    "error_code": type(exc).__name__,
                    "retry": should_retry,
                }
            },
        )
        if should_retry:
            delay = min(60, 2 ** (self.request.retries + 1))
            raise self.retry(exc=exc, countdown=delay)
        raise
