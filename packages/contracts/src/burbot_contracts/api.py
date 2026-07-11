from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .enums import DocumentStatus, FailureMode, JobStatus

MAX_BATCH_SIZE = 100
MAX_DOCUMENT_LENGTH = 10_000

DocumentContent = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_DOCUMENT_LENGTH),
]
IdempotencyKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=8, max_length=128, pattern=r"^[\w.-]+$"),
]


class FailureDirective(BaseModel):
    """Deterministic fake failure requested for a synthetic document."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: FailureMode = FailureMode.NONE
    transient_failures: int = Field(default=0, ge=0, le=5)
    delay_seconds: float = Field(default=0, ge=0, le=30)

    @model_validator(mode="after")
    def validate_parameters(self) -> "FailureDirective":
        if self.mode is FailureMode.TRANSIENT and self.transient_failures == 0:
            raise ValueError("transient mode requires at least one transient failure")
        if self.mode is not FailureMode.TRANSIENT and self.transient_failures:
            raise ValueError("transient_failures is only valid for transient mode")
        if self.mode is FailureMode.SLOW and self.delay_seconds == 0:
            raise ValueError("slow mode requires a positive delay")
        if self.mode is not FailureMode.SLOW and self.delay_seconds:
            raise ValueError("delay_seconds is only valid for slow mode")
        return self


class SyntheticDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    external_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    content: DocumentContent
    failure: FailureDirective = Field(default_factory=FailureDirective)


class SubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    idempotency_key: IdempotencyKey
    documents: Annotated[list[SyntheticDocument], Field(min_length=1, max_length=MAX_BATCH_SIZE)]

    @model_validator(mode="after")
    def external_ids_are_unique(self) -> "SubmissionRequest":
        ids = [document.external_id for document in self.documents]
        if len(ids) != len(set(ids)):
            raise ValueError("external_id values must be unique within a submission")
        return self


class SubmissionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: UUID
    status: JobStatus


class DocumentProgress(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: UUID
    external_id: str
    status: DocumentStatus
    attempt_count: int = Field(ge=0)
    failure_summary: str | None = Field(default=None, max_length=500)


class JobProgress(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: UUID
    status: JobStatus
    total_documents: int = Field(ge=1)
    completed_documents: int = Field(ge=0)
    failed_documents: int = Field(ge=0)
    documents: list[DocumentProgress]

