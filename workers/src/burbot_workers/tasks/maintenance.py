from typing import Any

from burbot_contracts import Settings
from burbot_persistence import create_database_engine, create_session_factory

from ..app import celery_app
from ..execution import MaintenanceService, PipelineRunner
from ..publisher import CeleryIntentPublisher


def maintenance_service() -> MaintenanceService:
    settings = Settings()
    if settings.database_url is None:
        raise RuntimeError("BURBOT_DATABASE_URL is required for maintenance tasks")
    factory = create_session_factory(create_database_engine(settings.database_url))
    return MaintenanceService(factory, CeleryIntentPublisher(celery_app))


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
