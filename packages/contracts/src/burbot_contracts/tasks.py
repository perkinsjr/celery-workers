from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .enums import StageName

TaskName = Literal[
    "burbot.ingest_document",
    "burbot.enrich_document",
    "burbot.deliver_intents",
    "burbot.reconcile_stages",
    "burbot.expire_jobs",
]


class CorrelationContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    correlation_id: UUID
    traceparent: (
        Annotated[str, StringConstraints(pattern=r"^00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]$")]
        | None
    ) = None


class TaskEnvelope(BaseModel):
    """Small versioned message; canonical document content remains in PostgreSQL."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    task_name: TaskName
    job_id: UUID
    document_id: UUID | None = None
    stage: StageName | None = None
    dispatch_intent_id: UUID
    domain_attempt: int = Field(default=1, ge=1, le=20)
    correlation: CorrelationContext
