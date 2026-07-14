from burbot_contracts import Settings
from burbot_telemetry import initialize_telemetry
from celery import Celery  # type: ignore[import-untyped]
from celery.signals import (  # type: ignore[import-untyped]
    beat_init,
    worker_process_init,
    worker_ready,
    worker_shutdown,
)

from .health import start_process_health_server, stop_process_health_server
from .routing import TASK_QUEUES, TASK_ROUTES
from .schedules import BEAT_SCHEDULE


def create_celery_app(settings: Settings | None = None) -> Celery:
    resolved = settings or Settings()
    app = Celery("burbot", broker=resolved.broker_url or "redis://localhost:6379/0")
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_queues=TASK_QUEUES,
        task_routes=TASK_ROUTES,
        task_default_queue="maintenance",
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_soft_time_limit=270,
        task_time_limit=300,
        worker_max_tasks_per_child=500,
        task_send_sent_event=True,
        worker_send_task_events=True,
        timezone="UTC",
        beat_schedule=BEAT_SCHEDULE,
        imports=("burbot_workers.tasks.pipeline", "burbot_workers.tasks.maintenance"),
    )
    return app


celery_app = create_celery_app()


def initialize_process_telemetry(**_kwargs: object) -> None:
    settings = Settings()
    initialize_telemetry(
        settings.service_name,
        exporter_endpoint=str(settings.otel_exporter_endpoint)
        if settings.otel_exporter_endpoint is not None
        else None,
    )


worker_process_init.connect(initialize_process_telemetry)
beat_init.connect(initialize_process_telemetry)
worker_ready.connect(start_process_health_server)
beat_init.connect(start_process_health_server)
worker_shutdown.connect(stop_process_health_server)
