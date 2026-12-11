import logging
import time
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.health import router as health_router
from app.api.reviews import router as reviews_router
from app.api.production import router as production_router
from app.api.distribution import router as distribution_router
from app.api.analytics import router as analytics_router
from app.api.learning import router as learning_router
from app.api.operations import router as operations_router
from app.api.webhooks import router as webhooks_router
from app.config.settings import Settings, get_settings
from app.core.logging_config import configure_logging

configure_logging()
logger = logging.getLogger("pabrik_konten.api")


def create_app(settings: Settings | None = None, session_dependency: Callable | None = None) -> FastAPI:
    app = FastAPI(
        title="Pabrik Konten API",
        version="0.1.0",
        description="AI content workflows, video production, approved distribution, and analytics.",
    )
    app.state.settings = settings or get_settings()
    app.include_router(health_router)
    app.include_router(webhooks_router)
    app.include_router(reviews_router)
    app.include_router(production_router)
    app.include_router(distribution_router)
    app.include_router(analytics_router)
    app.include_router(learning_router)
    app.include_router(operations_router)

    if session_dependency is not None:
        from app.db.session import get_db

        app.dependency_overrides[get_db] = session_dependency

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                "request_failed",
                extra={
                    "event_data": {
                        "method": request.method,
                        "path": request.url.path,
                        "error_code": type(exc).__name__,
                    }
                },
            )
            raise
        logger.info(
            "request_completed",
            extra={
                "event_data": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            },
        )
        return response

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception):
        logger.error(
            "unhandled_request_error",
            extra={
                "event_data": {
                    "method": request.method,
                    "path": request.url.path,
                    "error_code": type(exc).__name__,
                }
            },
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    return app


app = create_app()
