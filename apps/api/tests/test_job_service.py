from uuid import UUID

import pytest
from burbot_api.publisher import IntentPublisher
from burbot_api.services import JobService, PublicationError
from burbot_contracts import SubmissionRequest
from burbot_persistence import DispatchIntent, Job, StageExecution
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, sessionmaker


class FakePublisher(IntentPublisher):
    def __init__(self, *, available: bool = True, fail: bool = False) -> None:
        self.available = available
        self.fail = fail
        self.published: list[UUID] = []

    def publish(self, intent: DispatchIntent) -> None:
        if self.fail:
            raise ConnectionError("synthetic broker outage")
        self.published.append(intent.id)

    def ping(self) -> bool:
        return self.available


def submission(*, content: str = "synthetic document") -> SubmissionRequest:
    return SubmissionRequest.model_validate(
        {
            "idempotency_key": "example-key-123",
            "documents": [{"external_id": "doc-1", "content": content}],
        }
    )


def test_submit_commits_then_publishes_reference_only_intent(
    session_factory: sessionmaker[Session],
) -> None:
    publisher = FakePublisher()
    service = JobService(session_factory, publisher)

    response = service.submit(submission())

    assert publisher.published
    with session_factory() as session:
        intent = session.scalar(select(DispatchIntent))
        assert intent is not None
        assert intent.delivered_at is not None
        assert "content" not in intent.envelope
        assert session.scalar(select(func.count(Job.id))) == 1
    assert service.get_progress(response.job_id).total_documents == 1


def test_lost_response_retry_reuses_job_and_intent(session_factory: sessionmaker[Session]) -> None:
    publisher = FakePublisher()
    service = JobService(session_factory, publisher)

    first = service.submit(submission())
    repeated = service.submit(submission())

    assert repeated.job_id == first.job_id
    assert len(publisher.published) == 1
    with session_factory() as session:
        assert session.scalar(select(func.count(Job.id))) == 1
        assert session.scalar(select(func.count(DispatchIntent.id))) == 1


def test_publish_failure_leaves_committed_job_for_reconciliation(
    session_factory: sessionmaker[Session],
) -> None:
    service = JobService(session_factory, FakePublisher(fail=True))

    with pytest.raises(PublicationError) as caught:
        service.submit(submission())

    progress = service.get_progress(caught.value.job_id)
    assert progress.status == "queued"
    with session_factory() as session:
        intent = session.scalar(select(DispatchIntent))
        assert intent is not None
        assert intent.delivered_at is None
        assert intent.delivery_attempts == 1
        assert intent.last_delivery_error == "ConnectionError"


def test_replay_rejects_active_work_and_accepts_failed_stage(
    session_factory: sessionmaker[Session],
) -> None:
    publisher = FakePublisher()
    service = JobService(session_factory, publisher)
    submitted = service.submit(submission())

    from burbot_persistence import InvalidTransitionError

    with pytest.raises(InvalidTransitionError):
        service.replay(submitted.job_id)

    with session_factory.begin() as session:
        execution = session.scalar(select(StageExecution))
        assert execution is not None
        execution.status = "failed"
    replayed = service.replay(submitted.job_id)

    assert replayed.job_id == submitted.job_id
    assert len(publisher.published) == 2


def test_progress_eager_loads_attempts_without_per_document_queries(
    session_factory: sessionmaker[Session],
) -> None:
    service = JobService(session_factory, FakePublisher())
    submitted = service.submit(
        SubmissionRequest.model_validate(
            {
                "idempotency_key": "progress-query-key",
                "documents": [
                    {"external_id": f"doc-{index}", "content": "synthetic"} for index in range(5)
                ],
            }
        )
    )
    engine = session_factory.kw["bind"]
    statements: list[str] = []

    def count_queries(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", count_queries)
    try:
        progress = service.get_progress(submitted.job_id)
    finally:
        event.remove(engine, "before_cursor_execute", count_queries)

    assert len(progress.documents) == 5
    assert len(statements) == 3


def test_production_rejects_failure_injection_before_persistence(
    session_factory: sessionmaker[Session],
) -> None:
    service = JobService(session_factory, FakePublisher(), environment="production")
    request = SubmissionRequest.model_validate(
        {
            "idempotency_key": "production-failure-key",
            "documents": [
                {
                    "external_id": "doc-1",
                    "content": "synthetic",
                    "failure": {"mode": "permanent"},
                }
            ],
        }
    )

    with pytest.raises(ValueError, match="disabled in production"):
        service.submit(request)
    with session_factory() as session:
        assert session.scalar(select(func.count(Job.id))) == 0
