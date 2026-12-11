from celery import Celery

from app.config.settings import get_settings
from app.core.logging_config import configure_logging

configure_logging()
settings = get_settings()
celery_app = Celery(
    "pabrik_konten",
    broker=settings.redis_url,
    include=[
        "app.workers.production_tasks",
        "app.workers.distribution_tasks",
        "app.workers.analytics_tasks",
        "app.workers.learning_tasks",
    ],
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    broker_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout_seconds
    },
)
celery_app.autodiscover_tasks(["app.workers"])
