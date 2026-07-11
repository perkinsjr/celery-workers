from burbot_contracts import TaskEnvelope
from burbot_persistence import DispatchIntent
from burbot_telemetry import inject_trace_context
from celery import Celery  # type: ignore[import-untyped]


class CeleryIntentPublisher:
    def __init__(self, app: Celery) -> None:
        self.app = app

    def publish(self, intent: DispatchIntent) -> None:
        envelope = TaskEnvelope.model_validate(intent.envelope)
        trace_context = inject_trace_context()
        if traceparent := trace_context.get("traceparent"):
            envelope = envelope.model_copy(
                update={
                    "correlation": envelope.correlation.model_copy(
                        update={"traceparent": traceparent}
                    )
                }
            )
        self.app.send_task(
            intent.task_name,
            kwargs={"envelope": envelope.model_dump(mode="json")},
            queue=intent.destination_queue,
            task_id=str(intent.id),
        )
