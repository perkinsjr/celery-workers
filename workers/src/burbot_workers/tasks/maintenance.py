from datetime import timedelta
from typing import Any

from burbot_contracts import Settings

from ..app import celery_app
from ..execution import MaintenanceService, PipelineRunner
from ..publisher import CeleryIntentPublisher
from ..runtime import session_factory


def maintenance_service() -> MaintenanceService:
    return MaintenanceService(session_factory(), CeleryIntentPublisher(celery_app))


@celery_app.task(name="burbot.deliver_intents")  # type: ignore[misc]
def deliver_intents() -> int:
    return maintenance_service().deliver_due(now=PipelineRunner.now())


@celery_app.task(name="burbot.reconcile_stages")  # type: ignore[misc]
def reconcile_stages() -> int:
    return maintenance_service().reconcile_stale(now=PipelineRunner.now())


@celery_app.task(name="burbot.expire_jobs")  # type: ignore[misc]
def expire_jobs() -> dict[str, Any]:
    settings = Settings()
    expired = maintenance_service().expire_terminal_jobs(
        now=PipelineRunner.now(),
        retention=timedelta(days=settings.retention_days),
        tombstone_retention=timedelta(days=settings.idempotency_tombstone_days),
    )
    return {"expired": expired, "status": "complete"}
