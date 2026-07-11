from fastapi import APIRouter, Response, status
from sqlalchemy import text

from ..dependencies import JobServiceDependency

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness(service: JobServiceDependency, response: Response) -> dict[str, object]:
    database_ready = False
    try:
        with service.session_factory() as session:
            session.execute(text("SELECT 1"))
        database_ready = True
    except Exception:
        pass
    broker_ready = service.publisher.ping()
    ready = database_ready and broker_ready
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if ready else "not_ready",
        "dependencies": {"database": database_ready, "broker": broker_ready},
    }
