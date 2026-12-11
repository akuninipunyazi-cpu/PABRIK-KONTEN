from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text

from app.db.session import engine

router = APIRouter()


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
def ready(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        checks["postgres"] = "unavailable"

    client = Redis.from_url(request.app.state.settings.redis_url, socket_connect_timeout=2)
    try:
        client.ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "unavailable"
    finally:
        client.close()

    ready_status = all(value == "ok" for value in checks.values())
    return JSONResponse(
        status_code=status.HTTP_200_OK if ready_status else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ready" if ready_status else "not_ready", "checks": checks},
    )
