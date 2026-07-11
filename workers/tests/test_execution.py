from datetime import UTC, datetime, timedelta
from uuid import UUID

from burbot_persistence import DispatchIntent, JobRepository, StageAttempt, StageExecution
from burbot_workers.execution import MaintenanceService, PipelineRunner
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
