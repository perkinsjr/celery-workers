from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from burbot_contracts import CorrelationContext, JobStatus, StageName, TaskEnvelope
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import (
    DispatchIntent,
    Document,
    IdempotencyTombstone,
    Job,
    StageAttempt,
    StageExecution,
)


class IdempotencyConflictError(ValueError):
    pass


class InvalidTransitionError(RuntimeError):
    pass


class ExpiredResourceError(LookupError):
    def __init__(self, original_job_id: UUID) -> None:
        self.original_job_id = original_job_id
        super().__init__("idempotent resource has expired")


@dataclass(frozen=True)
class ClaimedStage:
    execution_id: UUID
    attempt_id: UUID
    fencing_token: int
    attempt_number: int


class JobRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create_or_get_job(
        self,
        *,
        owner_subject: str = "local-development",
        idempotency_key: str,
        payload_fingerprint: str,
        documents: list[dict[str, object]],
        now: datetime,
    ) -> tuple[Job, bool]:
        self.session.execute(
            delete(IdempotencyTombstone).where(
                IdempotencyTombstone.owner_subject == owner_subject,
                IdempotencyTombstone.idempotency_key == idempotency_key,
                IdempotencyTombstone.expires_at <= now,
            )
        )
        tombstone = self.session.get(IdempotencyTombstone, (owner_subject, idempotency_key))
        if tombstone is not None:
            if tombstone.payload_fingerprint != payload_fingerprint:
                raise IdempotencyConflictError("idempotency key was used with another payload")
            else:
                raise ExpiredResourceError(tombstone.original_job_id)
        existing = self.session.scalar(
            select(Job).where(
                Job.owner_subject == owner_subject,
                Job.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if existing.payload_fingerprint != payload_fingerprint:
                raise IdempotencyConflictError("idempotency key was used with another payload")
            return existing, False

        try:
            with self.session.begin_nested():
                job = Job(
                    owner_subject=owner_subject,
                    idempotency_key=idempotency_key,
                    payload_fingerprint=payload_fingerprint,
                    total_documents=len(documents),
                )
                self.session.add(job)
                self.session.flush()
                for item in documents:
                    document = Document(job_id=job.id, **item)
                    self.session.add(document)
                    self.session.flush()
                    execution = StageExecution(document_id=document.id, stage="ingest")
                    intent_id = uuid4()
                    envelope = TaskEnvelope(
                        task_name="burbot.ingest_document",
                        job_id=job.id,
                        document_id=document.id,
                        stage=StageName.INGEST,
                        dispatch_intent_id=intent_id,
                        correlation=CorrelationContext(correlation_id=job.id),
                    )
                    intent = DispatchIntent(
                        id=intent_id,
                        job_id=job.id,
                        document_id=document.id,
                        logical_key=f"document:{document.id}:ingest:initial",
                        task_name="burbot.ingest_document",
                        destination_queue="ingest",
                        envelope=envelope.model_dump(mode="json"),
                        available_at=now,
                    )
                    self.session.add_all((execution, intent))
                self.session.flush()
        except IntegrityError:
            winner = self.session.scalar(
                select(Job).where(
                    Job.owner_subject == owner_subject,
                    Job.idempotency_key == idempotency_key,
                )
            )
            if winner is None:
                raise
            if winner.payload_fingerprint != payload_fingerprint:
                raise IdempotencyConflictError(
                    "idempotency key was used with another payload"
                ) from None
            return winner, False
        return job, True

    def claim_stage(
        self,
        *,
        execution_id: UUID,
        lease_owner: str,
        celery_task_id: str,
        now: datetime,
        lease_duration: timedelta,
    ) -> ClaimedStage | None:
        eligible = and_(
            StageExecution.id == execution_id,
            StageExecution.status.in_(("queued", "retry_scheduled", "running")),
            or_(
                StageExecution.status != "retry_scheduled",
                StageExecution.next_attempt_at.is_(None),
                StageExecution.next_attempt_at <= now,
            ),
            or_(
                StageExecution.status != "running",
                StageExecution.lease_expires_at.is_(None),
                StageExecution.lease_expires_at <= now,
            ),
        )
        row = self.session.execute(
            update(StageExecution)
            .where(eligible)
            .values(
                status="running",
                lease_owner=lease_owner,
                lease_expires_at=now + lease_duration,
                fencing_token=StageExecution.fencing_token + 1,
                attempt_count=StageExecution.attempt_count + 1,
                version=StageExecution.version + 1,
            )
            .returning(
                StageExecution.id,
                StageExecution.fencing_token,
                StageExecution.attempt_count,
            )
            .execution_options(synchronize_session=False)
        ).one_or_none()
        if row is None:
            return None
        attempt = StageAttempt(
            execution_id=row.id,
            attempt_number=row.attempt_count,
            celery_task_id=celery_task_id,
            started_at=now,
        )
        self.session.add(attempt)
        self.session.flush()
        return ClaimedStage(row.id, attempt.id, row.fencing_token, row.attempt_count)

    def complete_stage(
        self,
        *,
        execution_id: UUID,
        attempt_id: UUID,
        fencing_token: int,
        now: datetime,
        outcome: str,
    ) -> None:
        changed = self.session.execute(
            update(StageExecution)
            .where(
                StageExecution.id == execution_id,
                StageExecution.status == "running",
                StageExecution.fencing_token == fencing_token,
            )
            .values(
                status=outcome,
                lease_owner=None,
                lease_expires_at=None,
                version=StageExecution.version + 1,
            )
        ).rowcount
        if changed != 1:
            raise InvalidTransitionError("stage is no longer owned by this fencing token")
        attempt = self.session.get(StageAttempt, attempt_id)
        if attempt is None or attempt.execution_id != execution_id:
            raise InvalidTransitionError("attempt does not belong to stage execution")
        attempt.finished_at = now
        attempt.outcome_class = outcome

    def stale_executions(self, *, now: datetime, limit: int = 100) -> list[StageExecution]:
        return list(
            self.session.scalars(
                select(StageExecution)
                .where(
                    StageExecution.status == "running",
                    StageExecution.lease_expires_at <= now,
                )
                .order_by(StageExecution.lease_expires_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )

    def get_job(self, job_id: UUID, *, owner_subject: str | None = None) -> Job | None:
        if owner_subject is None:
            return self.session.get(Job, job_id)
        return self.session.scalar(
            select(Job).where(Job.id == job_id, Job.owner_subject == owner_subject)
        )

    def pending_intents(self, *, job_id: UUID, now: datetime) -> list[DispatchIntent]:
        return list(
            self.session.scalars(
                select(DispatchIntent)
                .where(
                    DispatchIntent.job_id == job_id,
                    DispatchIntent.delivered_at.is_(None),
                    DispatchIntent.available_at <= now,
                )
                .order_by(DispatchIntent.created_at)
            )
        )

    def mark_intent_delivered(self, intent_id: UUID, *, now: datetime) -> bool:
        return (
            self.session.execute(
                update(DispatchIntent)
                .where(DispatchIntent.id == intent_id, DispatchIntent.delivered_at.is_(None))
                .values(
                    delivered_at=now,
                    delivery_attempts=DispatchIntent.delivery_attempts + 1,
                    last_delivery_error=None,
                )
            ).rowcount
            == 1
        )

    def record_intent_failure(self, intent_id: UUID, *, summary: str) -> None:
        self.session.execute(
            update(DispatchIntent)
            .where(DispatchIntent.id == intent_id, DispatchIntent.delivered_at.is_(None))
            .values(
                delivery_attempts=DispatchIntent.delivery_attempts + 1,
                last_delivery_error=summary[:500],
            )
        )

    def create_replay_intent(
        self,
        *,
        job_id: UUID,
        now: datetime,
        owner_subject: str | None = None,
    ) -> DispatchIntent:
        job = self.get_job(job_id, owner_subject=owner_subject)
        if job is None:
            raise LookupError("job not found")
        if job.status == "expiring":
            raise InvalidTransitionError("job is being retained and cannot be replayed")
        execution = self.session.scalar(
            select(StageExecution)
            .join(Document)
            .where(
                Document.job_id == job_id,
                StageExecution.status == "failed",
            )
            .order_by(StageExecution.updated_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if execution is None:
            raise InvalidTransitionError("job has no failed stage eligible for replay")
        document = self.session.scalar(
            select(Document).where(Document.id == execution.document_id).with_for_update()
        )
        locked_job = self.session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        assert document is not None and locked_job is not None
        if document.status == "failed":
            locked_job.failed_documents -= 1
        elif document.status == "succeeded":
            locked_job.completed_documents -= 1
        document.status = "queued"
        locked_job.status = JobStatus.QUEUED
        locked_job.terminal_at = None
        locked_job.failure_summary = None
        execution.status = "queued"
        execution.next_attempt_at = None
        execution.version += 1
        intent_id = uuid4()
        task_name = (
            "burbot.ingest_document" if execution.stage == "ingest" else "burbot.enrich_document"
        )
        envelope = TaskEnvelope(
            task_name=task_name,
            job_id=job_id,
            document_id=execution.document_id,
            stage=StageName(execution.stage),
            dispatch_intent_id=intent_id,
            domain_attempt=execution.attempt_count + 1,
            correlation=CorrelationContext(correlation_id=job_id),
        )
        intent = DispatchIntent(
            id=intent_id,
            job_id=job_id,
            document_id=execution.document_id,
            logical_key=(f"execution:{execution.id}:replay:{execution.attempt_count + 1}"),
            task_name=task_name,
            destination_queue=execution.stage,
            envelope=envelope.model_dump(mode="json"),
            available_at=now,
        )
        self.session.add(intent)
        self.session.flush()
        return intent

    def retain_terminal_jobs(
        self,
        *,
        terminal_before: datetime,
        tombstone_expires_at: datetime,
        now: datetime,
        limit: int = 100,
    ) -> int:
        jobs = list(
            self.session.scalars(
                select(Job)
                .where(
                    Job.status.in_(("completed", "completed_with_errors", "failed")),
                    Job.terminal_at.is_not(None),
                    Job.terminal_at <= terminal_before,
                )
                .order_by(Job.terminal_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for job in jobs:
            job.status = "expiring"
            self.session.flush()
            self.session.add(
                IdempotencyTombstone(
                    owner_subject=job.owner_subject,
                    idempotency_key=job.idempotency_key,
                    payload_fingerprint=job.payload_fingerprint,
                    original_job_id=job.id,
                    created_at=now,
                    expires_at=tombstone_expires_at,
                )
            )
            self.session.delete(job)
        self.session.execute(
            delete(IdempotencyTombstone).where(IdempotencyTombstone.expires_at <= now)
        )
        return len(jobs)
