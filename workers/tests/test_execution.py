from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from burbot_persistence import (
    DispatchIntent,
    Document,
    ExpiredResourceError,
    IdempotencyConflictError,
    Job,
    JobRepository,
    StageAttempt,
    StageExecution,
)
from burbot_workers.execution import MaintenanceService, PipelineRunner
from burbot_workers.publisher import CeleryIntentPublisher
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

NOW = datetime(2026, 7, 11, 12, 0, tzinfo=UTC)


def test_terminal_status_policy_is_explicit() -> None:
    from burbot_contracts import JobStatus

    assert PipelineRunner._terminal_status(completed=0, failed=1) is JobStatus.FAILED
    assert PipelineRunner._terminal_status(completed=1, failed=1) is JobStatus.COMPLETED_WITH_ERRORS
    assert PipelineRunner._terminal_status(completed=1, failed=0) is JobStatus.COMPLETED


class FixedRunner(PipelineRunner):
    @staticmethod
    def now() -> datetime:
        return NOW


class FakePublisher:
    def __init__(self) -> None:
        self.ids: list[object] = []

    def publish(self, intent: DispatchIntent) -> None:
        self.ids.append(intent.id)


def create_document(
    factory: sessionmaker[Session], *, directive: dict[str, object] | None = None
) -> tuple[UUID, UUID]:
    with factory.begin() as session:
        job, _ = JobRepository(session).create_or_get_job(
            idempotency_key="worker-example-key",
            payload_fingerprint="a" * 64,
            documents=[
                {
                    "external_id": "doc-1",
                    "content": "Acme builds Tools",
                    "failure_directive": directive or {},
                }
            ],
            now=NOW,
        )
        document_id = job.documents[0].id
        execution_id = job.documents[0].executions[0].id
    return document_id, execution_id


def test_duplicate_delivery_does_not_create_another_attempt(
    session_factory: sessionmaker[Session],
) -> None:
    document_id, _ = create_document(session_factory)
    runner = FixedRunner(session_factory)

    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="one").outcome
        == "succeeded"
    )
    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="two").outcome
        == "duplicate"
    )
    with session_factory() as session:
        assert session.scalar(select(func.count(StageAttempt.id))) == 1


def test_transient_failure_schedules_durable_retry_then_succeeds(
    session_factory: sessionmaker[Session],
) -> None:
    document_id, _ = create_document(
        session_factory,
        directive={"mode": "transient", "transient_failures": 1},
    )
    runner = FixedRunner(session_factory)

    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="one").outcome
        == "retry_scheduled"
    )
    with session_factory.begin() as session:
        execution = session.scalar(select(StageExecution).where(StageExecution.stage == "ingest"))
        assert execution is not None
        execution.next_attempt_at = NOW
    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="two").outcome
        == "succeeded"
    )
    with session_factory() as session:
        assert session.scalar(select(func.count(StageAttempt.id))) == 2
        assert session.scalar(select(func.count(DispatchIntent.id))) == 3


def test_permanent_failure_is_terminal_without_retry(
    session_factory: sessionmaker[Session],
) -> None:
    document_id, _ = create_document(session_factory, directive={"mode": "permanent"})
    runner = FixedRunner(session_factory)

    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="one").outcome
        == "failed"
    )
    with session_factory() as session:
        execution = session.scalar(select(StageExecution))
        assert execution is not None
        assert execution.status == "failed"
        assert session.scalar(select(func.count(StageAttempt.id))) == 1


def test_maintenance_delivers_due_intents(session_factory: sessionmaker[Session]) -> None:
    create_document(session_factory)
    publisher = FakePublisher()

    delivered = MaintenanceService(session_factory, publisher).deliver_due(now=NOW)

    assert delivered == 1
    assert len(publisher.ids) == 1


def test_invalid_envelope_remains_pending_for_recovery(
    session_factory: sessionmaker[Session],
) -> None:
    create_document(session_factory)
    with session_factory.begin() as session:
        intent = session.scalar(select(DispatchIntent))
        assert intent is not None
        intent.envelope = {**intent.envelope, "schema_version": 2}

    class FakeCelery:
        def send_task(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("invalid message must not reach broker")

    publisher = CeleryIntentPublisher(FakeCelery())  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        MaintenanceService(session_factory, publisher).deliver_due(now=NOW)
    with session_factory() as session:
        intent = session.scalar(select(DispatchIntent))
        assert intent is not None
        assert intent.delivered_at is None


def test_reconciliation_skips_live_lease_and_recovers_expired_lease(
    session_factory: sessionmaker[Session],
) -> None:
    _, execution_id = create_document(session_factory)
    with session_factory.begin() as session:
        execution = session.get(StageExecution, execution_id)
        assert execution is not None
        execution.status = "running"
        execution.lease_owner = "worker"
        execution.lease_expires_at = NOW + timedelta(minutes=1)
    maintenance = MaintenanceService(session_factory, FakePublisher())
    assert maintenance.reconcile_stale(now=NOW) == 0
    assert maintenance.reconcile_stale(now=NOW + timedelta(minutes=2)) == 1
    with session_factory() as session:
        execution = session.get(StageExecution, execution_id)
        assert execution is not None
        assert execution.status == "queued"
        assert execution.lease_owner is None


def test_failed_replay_resets_accounting_before_success(
    session_factory: sessionmaker[Session],
) -> None:
    document_id, _ = create_document(session_factory, directive={"mode": "permanent"})
    runner = FixedRunner(session_factory)
    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="fail").outcome
        == "failed"
    )

    with session_factory.begin() as session:
        document = session.get(Document, document_id)
        assert document is not None
        document.failure_directive = {}
        repository = JobRepository(session)
        repository.create_replay_intent(job_id=document.job_id, now=NOW)
        job = session.get(Job, document.job_id)
        assert job is not None
        assert job.failed_documents == 0

    assert (
        runner.run(document_id=document_id, stage="ingest", celery_task_id="retry").outcome
        == "succeeded"
    )
    assert (
        runner.run(document_id=document_id, stage="enrichment", celery_task_id="enrich").outcome
        == "succeeded"
    )
    with session_factory() as session:
        job = session.scalar(select(Job))
        assert job is not None
        assert (job.completed_documents, job.failed_documents, job.total_documents) == (1, 0, 1)


def test_retention_preserves_idempotency_until_tombstone_expiry(
    session_factory: sessionmaker[Session],
) -> None:
    document_id, _ = create_document(session_factory)
    with session_factory.begin() as session:
        document = session.get(Document, document_id)
        assert document is not None
        job = session.get(Job, document.job_id)
        assert job is not None
        original_job_id = job.id
        job.status = "completed"
        job.completed_documents = 1
        job.terminal_at = NOW - timedelta(days=31)

    maintenance = MaintenanceService(session_factory, FakePublisher())
    assert (
        maintenance.expire_terminal_jobs(
            now=NOW,
            retention=timedelta(days=30),
            tombstone_retention=timedelta(days=90),
        )
        == 1
    )
    assert (
        maintenance.expire_terminal_jobs(
            now=NOW,
            retention=timedelta(days=30),
            tombstone_retention=timedelta(days=90),
        )
        == 0
    )

    with session_factory.begin() as session:
        with pytest.raises(ExpiredResourceError) as expired:
            JobRepository(session).create_or_get_job(
                idempotency_key="worker-example-key",
                payload_fingerprint="a" * 64,
                documents=[{"external_id": "doc-1", "content": "same"}],
                now=NOW + timedelta(days=1),
            )
        assert expired.value.original_job_id == original_job_id

    with session_factory.begin() as session:
        with pytest.raises(IdempotencyConflictError):
            JobRepository(session).create_or_get_job(
                idempotency_key="worker-example-key",
                payload_fingerprint="b" * 64,
                documents=[{"external_id": "doc-1", "content": "changed"}],
                now=NOW + timedelta(days=1),
            )

    with session_factory.begin() as session:
        replacement, created = JobRepository(session).create_or_get_job(
            idempotency_key="worker-example-key",
            payload_fingerprint="a" * 64,
            documents=[{"external_id": "doc-1", "content": "same"}],
            now=NOW + timedelta(days=91),
        )
        assert created
        assert replacement.id != original_job_id
