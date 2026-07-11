from burbot_persistence import DispatchIntent
from celery import Celery  # type: ignore[import-untyped]


class CeleryIntentPublisher:
    def __init__(self, app: Celery) -> None:
        self.app = app

    def publish(self, intent: DispatchIntent) -> None:
        self.app.send_task(
            intent.task_name,
            kwargs={"envelope": intent.envelope},
            queue=intent.destination_queue,
            task_id=str(intent.id),
        )
