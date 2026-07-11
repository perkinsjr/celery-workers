from typing import Any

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
    # Retention is deliberately a no-op until tombstone semantics land; keeping
    # the separately routed task prevents accidental deletion of active work.
    return {"expired": 0, "status": "retention_policy_not_configured"}
