from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import DispatchIntent, Document, Job, StageAttempt, StageExecution


class IdempotencyConflictError(ValueError):
    pass


class InvalidTransitionError(RuntimeError):
    pass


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
        idempotency_key: str,
        payload_fingerprint: str,
        documents: list[dict[str, object]],
        now: datetime,
    ) -> tuple[Job, bool]:
        existing = self.session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.payload_fingerprint != payload_fingerprint:
                raise IdempotencyConflictError("idempotency key was used with another payload")
            return existing, False

        try:
            with self.session.begin_nested():
                job = Job(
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
                    intent = DispatchIntent(
                        job_id=job.id,
                        document_id=document.id,
                        logical_key=f"document:{document.id}:ingest:initial",
                        task_name="burbot.ingest_document",
                        destination_queue="ingest",
                        envelope={"job_id": str(job.id), "document_id": str(document.id)},
                        available_at=now,
                    )
                    self.session.add_all((execution, intent))
                self.session.flush()
        except IntegrityError:
            winner = self.session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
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
