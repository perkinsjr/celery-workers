from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from burbot_contracts import (
    CorrelationContext,
    JobStatus,
    QueueName,
    StageName,
    TaskEnvelope,
)
from burbot_persistence import (
    ClaimedStage,
    DispatchIntent,
    Document,
    Job,
    JobRepository,
    StageAttempt,
    StageExecution,
)
from burbot_processing import (
    PermanentProcessingError,
    TransientProcessingError,
    enrich,
    normalize,
)
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker


class IntentPublisher(Protocol):
    def publish(self, intent: DispatchIntent) -> None: ...


@dataclass(frozen=True)
class ExecutionResult:
    outcome: str
    attempt: int | None = None


class PipelineRunner:
    def __init__(self, factory: sessionmaker[Session], *, max_attempts: int = 5) -> None:
        self.factory = factory
        self.max_attempts = max_attempts

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)

    def run(self, *, document_id: UUID, stage: str, celery_task_id: str) -> ExecutionResult:
        stage_name = StageName(stage)
        now = self.now()
        with self.factory.begin() as session:
            execution = session.scalar(
                select(StageExecution).where(
                    StageExecution.document_id == document_id,
                    StageExecution.stage == stage_name,
                )
            )
            if execution is None:
                return ExecutionResult("missing")
            claim = JobRepository(session).claim_stage(
                execution_id=execution.id,
                lease_owner=celery_task_id,
                celery_task_id=celery_task_id,
                now=now,
                lease_duration=timedelta(minutes=6),
            )
            if claim is None:
                return ExecutionResult("duplicate")

        with self.factory() as session:
            document = session.get(Document, document_id)
            if document is None:
                return ExecutionResult("missing", claim.attempt_number)
            content = (
                document.content if stage_name is StageName.INGEST else document.normalized_content
            )
            directive = document.failure_directive
        try:
            normalized_output = (
                normalize(content or "", directive, attempt=claim.attempt_number)
                if stage_name is StageName.INGEST
                else None
            )
            enrichment_output = (
                enrich(content or "", directive, attempt=claim.attempt_number)
                if stage_name is StageName.ENRICHMENT
                else None
            )
        except TransientProcessingError as error:
            return self._retry_or_fail(claim, document_id, stage_name, error, now)
        except PermanentProcessingError as error:
            self._fail(claim, document_id, error, now)
            return ExecutionResult("failed", claim.attempt_number)

        with self.factory.begin() as session:
            repository = JobRepository(session)
            repository.complete_stage(
                execution_id=claim.execution_id,
                attempt_id=claim.attempt_id,
                fencing_token=claim.fencing_token,
                now=now,
                outcome="succeeded",
            )
            durable_document = session.get(Document, document_id)
            if durable_document is None:
                return ExecutionResult("missing", claim.attempt_number)
            if stage_name is StageName.INGEST:
                assert normalized_output is not None
                durable_document.normalized_content = normalized_output.content
                durable_document.current_stage = StageName.ENRICHMENT
                durable_document.status = "queued"
                next_execution = StageExecution(document_id=document_id, stage=StageName.ENRICHMENT)
                session.add(next_execution)
                session.flush()
                session.add(
                    self._intent(
                        durable_document,
                        next_execution,
                        StageName.ENRICHMENT,
                        now,
                    )
                )
            else:
                assert enrichment_output is not None
                durable_document.enrichment_result = enrichment_output.as_dict()
                durable_document.status = "succeeded"
                self._terminalize_document(session, durable_document, failed=False, now=now)
        return ExecutionResult("succeeded", claim.attempt_number)

    def _retry_or_fail(
        self,
        claim: ClaimedStage,
        document_id: UUID,
        stage: StageName,
        error: Exception,
        now: datetime,
    ) -> ExecutionResult:
        attempt_number = claim.attempt_number
        if attempt_number >= self.max_attempts:
            self._fail(claim, document_id, error, now)
            return ExecutionResult("failed", attempt_number)
        available = now + timedelta(seconds=min(300, 2**attempt_number))
        with self.factory.begin() as session:
            changed = session.execute(
                update(StageExecution)
                .where(
                    StageExecution.id == claim.execution_id,
                    StageExecution.fencing_token == claim.fencing_token,
                    StageExecution.status == "running",
                )
                .values(
                    status="retry_scheduled",
                    lease_owner=None,
                    lease_expires_at=None,
                    next_attempt_at=available,
                    version=StageExecution.version + 1,
                )
            ).rowcount
            if changed != 1:
                return ExecutionResult("fenced", attempt_number)
            attempt = session.get(StageAttempt, claim.attempt_id)
            if attempt is not None:
                attempt.finished_at = now
                attempt.outcome_class = "transient"
                attempt.error_code = type(error).__name__
                attempt.error_summary = str(error)[:500]
            document = session.get(Document, document_id)
            execution = session.get(StageExecution, claim.execution_id)
            assert document is not None and execution is not None
            session.add(self._intent(document, execution, stage, available))
        return ExecutionResult("retry_scheduled", attempt_number)

    def _fail(
        self, claim: ClaimedStage, document_id: UUID, error: Exception, now: datetime
    ) -> None:
        with self.factory.begin() as session:
            repository = JobRepository(session)
            repository.complete_stage(
                execution_id=claim.execution_id,
                attempt_id=claim.attempt_id,
                fencing_token=claim.fencing_token,
                now=now,
                outcome="failed",
            )
            attempt = session.get(StageAttempt, claim.attempt_id)
            if attempt is not None:
                attempt.error_code = type(error).__name__
                attempt.error_summary = str(error)[:500]
            document = session.get(Document, document_id)
            if document is not None:
                document.status = "failed"
                self._terminalize_document(session, document, failed=True, now=now)

    @staticmethod
    def _intent(
        document: Document,
        execution: StageExecution,
        stage: StageName,
        available: datetime,
    ) -> DispatchIntent:
        intent_id = uuid4()
        task_name = (
            "burbot.ingest_document" if stage is StageName.INGEST else "burbot.enrich_document"
        )
        envelope = TaskEnvelope(
            task_name=task_name,
            job_id=document.job_id,
            document_id=document.id,
            stage=stage,
            dispatch_intent_id=intent_id,
            domain_attempt=execution.attempt_count + 1,
            correlation=CorrelationContext(correlation_id=document.job_id),
        )
        return DispatchIntent(
            id=intent_id,
            job_id=document.job_id,
            document_id=document.id,
            logical_key=f"execution:{execution.id}:attempt:{execution.attempt_count + 1}",
            task_name=task_name,
            destination_queue=(
                QueueName.INGEST if stage is StageName.INGEST else QueueName.ENRICHMENT
            ),
            envelope=envelope.model_dump(mode="json"),
            available_at=available,
        )

    @staticmethod
    def _terminalize_document(
        session: Session, document: Document, *, failed: bool, now: datetime
    ) -> None:
        job = session.scalar(select(Job).where(Job.id == document.job_id).with_for_update())
        assert job is not None
        if failed:
            job.failed_documents += 1
        else:
            job.completed_documents += 1
        terminal = job.completed_documents + job.failed_documents == job.total_documents
        if terminal:
            job.status = PipelineRunner._terminal_status(
                completed=job.completed_documents,
                failed=job.failed_documents,
            )
            job.terminal_at = now
        else:
            job.status = JobStatus.RUNNING

    @staticmethod
    def _terminal_status(*, completed: int, failed: int) -> JobStatus:
        if completed == 0:
            return JobStatus.FAILED
        if failed:
            return JobStatus.COMPLETED_WITH_ERRORS
        return JobStatus.COMPLETED


class MaintenanceService:
    def __init__(self, factory: sessionmaker[Session], publisher: IntentPublisher) -> None:
        self.factory = factory
        self.publisher = publisher

    def deliver_due(self, *, now: datetime, limit: int = 100) -> int:
        with self.factory() as session:
            intents = list(
                session.scalars(
                    select(DispatchIntent)
                    .where(
                        DispatchIntent.delivered_at.is_(None),
                        DispatchIntent.available_at <= now,
                    )
                    .order_by(DispatchIntent.available_at)
                    .limit(limit)
                )
            )
            ids = [(intent.id, intent) for intent in intents]
        delivered = 0
        for intent_id, intent in ids:
            self.publisher.publish(intent)
            with self.factory.begin() as session:
                delivered += int(JobRepository(session).mark_intent_delivered(intent_id, now=now))
        return delivered

    def reconcile_stale(self, *, now: datetime, limit: int = 100) -> int:
        with self.factory.begin() as session:
            stale = JobRepository(session).stale_executions(now=now, limit=limit)
            for execution in stale:
                execution.status = "queued"
                execution.lease_owner = None
                execution.lease_expires_at = None
                execution.version += 1
                document = session.get(Document, execution.document_id)
                assert document is not None
                session.add(
                    PipelineRunner._intent(
                        document,
                        execution,
                        StageName(execution.stage),
                        now,
                    )
                )
            return len(stale)

    def expire_terminal_jobs(
        self,
        *,
        now: datetime,
        retention: timedelta,
        tombstone_retention: timedelta,
        limit: int = 100,
    ) -> int:
        with self.factory.begin() as session:
            return JobRepository(session).retain_terminal_jobs(
                terminal_before=now - retention,
                tombstone_expires_at=now + tombstone_retention,
                now=now,
                limit=limit,
            )
