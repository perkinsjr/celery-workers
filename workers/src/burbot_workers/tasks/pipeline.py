from typing import Any
from uuid import UUID

from burbot_telemetry import bind_correlation, extracted_trace_context

from ..app import celery_app
from ..runtime import create_runner


@celery_app.task(name="burbot.ingest_document", bind=True)  # type: ignore[misc]
def ingest_document(self: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    with (
        extracted_trace_context(envelope.get("trace_context", {})),
        bind_correlation(job_id=envelope.get("job_id"), task_id=self.request.id),
    ):
        result = create_runner().run(
            document_id=UUID(envelope["document_id"]),
            stage="ingest",
            celery_task_id=self.request.id,
        )
    return {"outcome": result.outcome, "attempt": result.attempt}


@celery_app.task(name="burbot.enrich_document", bind=True)  # type: ignore[misc]
def enrich_document(self: Any, envelope: dict[str, Any]) -> dict[str, Any]:
    with (
        extracted_trace_context(envelope.get("trace_context", {})),
        bind_correlation(job_id=envelope.get("job_id"), task_id=self.request.id),
    ):
        result = create_runner().run(
            document_id=UUID(envelope["document_id"]),
            stage="enrichment",
            celery_task_id=self.request.id,
        )
    return {"outcome": result.outcome, "attempt": result.attempt}
