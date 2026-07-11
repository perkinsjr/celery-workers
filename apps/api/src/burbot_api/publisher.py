from typing import Protocol

from burbot_persistence import DispatchIntent
from burbot_telemetry import inject_trace_context
from celery import Celery  # type: ignore[import-untyped]


class IntentPublisher(Protocol):
    def publish(self, intent: DispatchIntent) -> None: ...

    def ping(self) -> bool: ...


class UnconfiguredPublisher:
    def publish(self, intent: DispatchIntent) -> None:
        del intent
        raise RuntimeError("broker publisher is not configured")

    def ping(self) -> bool:
        return False


class CeleryBrokerPublisher:
    def __init__(self, broker_url: str) -> None:
        self.app = Celery("burbot-api-publisher", broker=broker_url)

    def publish(self, intent: DispatchIntent) -> None:
        envelope = {**intent.envelope, "trace_context": inject_trace_context()}
        self.app.send_task(
            intent.task_name,
            kwargs={"envelope": envelope},
            queue=intent.destination_queue,
            task_id=str(intent.id),
        )

    def ping(self) -> bool:
        try:
            with self.app.connection_for_read() as connection:
                connection.ensure_connection(max_retries=1, timeout=1)
            return True
        except Exception:
            return False
