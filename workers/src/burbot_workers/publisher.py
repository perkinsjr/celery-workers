from burbot_persistence import DispatchIntent
from burbot_telemetry import inject_trace_context
from celery import Celery  # type: ignore[import-untyped]


class CeleryIntentPublisher:
    def __init__(self, app: Celery) -> None:
        self.app = app

    def publish(self, intent: DispatchIntent) -> None:
        envelope = {**intent.envelope, "trace_context": inject_trace_context()}
        self.app.send_task(
            intent.task_name,
            kwargs={"envelope": envelope},
            queue=intent.destination_queue,
            task_id=str(intent.id),
        )
