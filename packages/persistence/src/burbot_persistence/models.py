from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("owner_subject", "idempotency_key", name="uq_job_owner_idempotency"),
        CheckConstraint("total_documents > 0", name="ck_jobs_total_positive"),
        CheckConstraint(
            "completed_documents >= 0 AND failed_documents >= 0",
            name="ck_jobs_counters_nonnegative",
        ),
        CheckConstraint(
            "completed_documents + failed_documents <= total_documents",
            name="ck_jobs_counters_bounded",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_subject: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    total_documents: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_documents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_documents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failure_summary: Mapped[str | None] = mapped_column(String(500))
    terminal_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    documents: Mapped[list[Document]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    dispatch_intents: Mapped[list[DispatchIntent]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("job_id", "external_id", name="uq_document_external"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    failure_directive: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    normalized_content: Mapped[str | None] = mapped_column(Text)
    enrichment_result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    current_stage: Mapped[str] = mapped_column(String(32), default="ingest", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    job: Mapped[Job] = relationship(back_populates="documents")
    executions: Mapped[list[StageExecution]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class StageExecution(TimestampMixin, Base):
    __tablename__ = "stage_executions"
    __table_args__ = (
        UniqueConstraint("document_id", "stage", name="uq_execution_document_stage"),
        CheckConstraint("fencing_token >= 0", name="ck_execution_fencing_nonnegative"),
        CheckConstraint("attempt_count >= 0", name="ck_execution_attempt_nonnegative"),
        Index("ix_execution_reconciliation", "status", "lease_expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(128))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fencing_token: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    document: Mapped[Document] = relationship(back_populates="executions")
    attempts: Mapped[list[StageAttempt]] = relationship(
        back_populates="execution", cascade="all, delete-orphan"
    )


class StageAttempt(Base):
    __tablename__ = "stage_attempts"
    __table_args__ = (UniqueConstraint("execution_id", "attempt_number", name="uq_attempt_number"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("stage_executions.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    celery_task_id: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome_class: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_summary: Mapped[str | None] = mapped_column(String(500))

    execution: Mapped[StageExecution] = relationship(back_populates="attempts")


class DispatchIntent(TimestampMixin, Base):
    __tablename__ = "dispatch_intents"
    __table_args__ = (
        UniqueConstraint("logical_key", name="uq_dispatch_logical_key"),
        Index("ix_dispatch_delivery", "delivered_at", "available_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    logical_key: Mapped[str] = mapped_column(String(255), nullable=False)
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    destination_queue: Mapped[str] = mapped_column(String(32), nullable=False)
    envelope: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_delivery_error: Mapped[str | None] = mapped_column(String(500))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped[Job] = relationship(back_populates="dispatch_intents")


class IdempotencyTombstone(Base):
    __tablename__ = "idempotency_tombstones"

    owner_subject: Mapped[str] = mapped_column(String(255), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    payload_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    original_job_id: Mapped[UUID] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
