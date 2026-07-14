from datetime import UTC, datetime, timedelta

import pytest
from burbot_persistence import (
    DispatchIntent,
    Document,
    IdempotencyConflictError,
    InvalidTransitionError,
    Job,
    JobRepository,
    StageAttempt,
    StageExecution,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

NOW = datetime(2026, 7, 11, 12, 0, tzinfo=UTC)


def create_job(repository: JobRepository, *, fingerprint: str = "a" * 64) -> Job:
    job, created = repository.create_or_get_job(
        idempotency_key="idempotency-key",
        payload_fingerprint=fingerprint,
        documents=[
            {"external_id": "one", "content": "first", "failure_directive": {}},
            {"external_id": "two", "content": "second", "failure_directive": {}},
        ],
        now=NOW,
    )
    assert created
    return job


def test_create_job_atomically_builds_documents_executions_and_intents(session: Session) -> None:
    job = create_job(JobRepository(session))

    assert session.scalar(select(func.count(Document.id)).where(Document.job_id == job.id)) == 2
    assert session.scalar(select(func.count(StageExecution.id))) == 2
    assert session.scalar(select(func.count(DispatchIntent.id))) == 2


def test_equivalent_idempotent_create_returns_existing_job(session: Session) -> None:
    repository = JobRepository(session)
    original = create_job(repository)

    repeated, created = repository.create_or_get_job(
        idempotency_key="idempotency-key",
        payload_fingerprint="a" * 64,
        documents=[{"external_id": "ignored", "content": "ignored"}],
        now=NOW,
    )

    assert not created
    assert repeated.id == original.id
    assert session.scalar(select(func.count(Job.id))) == 1


def test_conflicting_idempotency_key_is_rejected(session: Session) -> None:
    repository = JobRepository(session)
    create_job(repository)

    with pytest.raises(IdempotencyConflictError):
        repository.create_or_get_job(
            idempotency_key="idempotency-key",
            payload_fingerprint="b" * 64,
            documents=[{"external_id": "other", "content": "other"}],
            now=NOW,
        )


def test_idempotency_keys_are_scoped_to_unkey_principal(session: Session) -> None:
    repository = JobRepository(session)
    first, first_created = repository.create_or_get_job(
        owner_subject="customer-a",
        idempotency_key="shared-key",
        payload_fingerprint="a" * 64,
        documents=[{"external_id": "one", "content": "first"}],
        now=NOW,
    )
    second, second_created = repository.create_or_get_job(
        owner_subject="customer-b",
        idempotency_key="shared-key",
        payload_fingerprint="b" * 64,
        documents=[{"external_id": "one", "content": "second"}],
        now=NOW,
    )

    assert first_created and second_created
    assert first.id != second.id
    assert repository.get_job(first.id, owner_subject="customer-b") is None


def test_claim_is_exclusive_and_records_attempt(session: Session) -> None:
    repository = JobRepository(session)
    create_job(repository)
    execution = session.scalar(select(StageExecution).limit(1))
    assert execution is not None

    claim = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="worker-1",
        celery_task_id="task-1",
        now=NOW,
        lease_duration=timedelta(minutes=5),
    )
    duplicate = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="worker-2",
        celery_task_id="task-2",
        now=NOW,
        lease_duration=timedelta(minutes=5),
    )

    assert claim is not None
    assert duplicate is None
    assert session.scalar(select(func.count(StageAttempt.id))) == 1


def test_expired_lease_increments_fencing_token_and_fences_old_completion(
    session: Session,
) -> None:
    repository = JobRepository(session)
    create_job(repository)
    execution = session.scalar(select(StageExecution).limit(1))
    assert execution is not None
    first = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="worker-1",
        celery_task_id="task-1",
        now=NOW,
        lease_duration=timedelta(seconds=1),
    )
    second = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="worker-2",
        celery_task_id="task-2",
        now=NOW + timedelta(seconds=2),
        lease_duration=timedelta(minutes=5),
    )
    assert first is not None and second is not None
    assert second.fencing_token == first.fencing_token + 1

    with pytest.raises(InvalidTransitionError):
        repository.complete_stage(
            execution_id=execution.id,
            attempt_id=first.attempt_id,
            fencing_token=first.fencing_token,
            now=NOW + timedelta(seconds=3),
            outcome="succeeded",
        )

    repository.complete_stage(
        execution_id=execution.id,
        attempt_id=second.attempt_id,
        fencing_token=second.fencing_token,
        now=NOW + timedelta(seconds=3),
        outcome="succeeded",
    )
    assert (
        repository.claim_stage(
            execution_id=execution.id,
            lease_owner="worker-3",
            celery_task_id="task-3",
            now=NOW + timedelta(minutes=10),
            lease_duration=timedelta(minutes=5),
        )
        is None
    )


def test_retry_cannot_be_claimed_before_next_attempt_time(session: Session) -> None:
    repository = JobRepository(session)
    create_job(repository)
    execution = session.scalar(select(StageExecution).limit(1))
    assert execution is not None
    execution.status = "retry_scheduled"
    execution.next_attempt_at = NOW + timedelta(minutes=1)
    session.flush()

    early = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="early",
        celery_task_id="early",
        now=NOW,
        lease_duration=timedelta(minutes=5),
    )
    due = repository.claim_stage(
        execution_id=execution.id,
        lease_owner="due",
        celery_task_id="due",
        now=NOW + timedelta(minutes=1),
        lease_duration=timedelta(minutes=5),
    )
    assert early is None
    assert due is not None
