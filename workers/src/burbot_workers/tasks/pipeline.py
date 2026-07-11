from typing import Any

from burbot_contracts import TaskEnvelope
from burbot_telemetry import bind_correlation, extracted_trace_context

from ..app import celery_app
from ..runtime import create_runner


@celery_app.task(name="burbot.ingest_document", bind=True)  # type: ignore[misc]
def ingest_document(self: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    message = TaskEnvelope.model_validate(envelope)
    if message.document_id is None:
        raise ValueError("ingest task requires document_id")
    with (
        extracted_trace_context(
            {"traceparent": message.correlation.traceparent}
            if message.correlation.traceparent
            else {}
        ),
        bind_correlation(job_id=str(message.job_id), task_id=self.request.id),
    ):
        result = create_runner().run(
            document_id=message.document_id,
            stage="ingest",
            celery_task_id=self.request.id,
        )
    return {"outcome": result.outcome, "attempt": result.attempt}


@celery_app.task(name="burbot.enrich_document", bind=True)  # type: ignore[misc]
def enrich_document(self: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    message = TaskEnvelope.model_validate(envelope)
    if message.document_id is None:
        raise ValueError("enrichment task requires document_id")
    with (
        extracted_trace_context(
            {"traceparent": message.correlation.traceparent}
            if message.correlation.traceparent
            else {}
        ),
        bind_correlation(job_id=str(message.job_id), task_id=self.request.id),
    ):
        result = create_runner().run(
            document_id=message.document_id,
            stage="enrichment",
            celery_task_id=self.request.id,
        )
    return {"outcome": result.outcome, "attempt": result.attempt}
