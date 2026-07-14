import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from burbot_contracts import (
    DocumentProgress,
    FailureMode,
    JobProgress,
    SubmissionRequest,
    SubmissionResponse,
)
from burbot_persistence import Document, JobRepository
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from ..publisher import IntentPublisher


class PublicationError(RuntimeError):
    def __init__(self, job_id: UUID) -> None:
        self.job_id = job_id
        super().__init__("job committed but broker publication failed")


class JobNotFoundError(LookupError):
    pass


class JobService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        publisher: IntentPublisher,
        environment: str = "local",
    ) -> None:
        self.session_factory = session_factory
        self.publisher = publisher
        self.environment = environment

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def fingerprint(request: SubmissionRequest) -> str:
        payload = request.model_dump_json(
            exclude={"idempotency_key"},
            exclude_none=False,
        ).encode()
        return hashlib.sha256(payload).hexdigest()

    def submit(
        self, request: SubmissionRequest, *, owner_subject: str = "local-development"
    ) -> SubmissionResponse:
        if self.environment == "production" and any(
            document.failure.mode is not FailureMode.NONE for document in request.documents
        ):
            raise ValueError("failure injection is disabled in production")
        now = self.now()
        documents: list[dict[str, Any]] = [
            {
                "external_id": item.external_id,
                "content": item.content,
                "failure_directive": item.failure.model_dump(mode="json"),
            }
            for item in request.documents
        ]
        with self.session_factory.begin() as session:
            repository = JobRepository(session)
            job, _ = repository.create_or_get_job(
                owner_subject=owner_subject,
                idempotency_key=request.idempotency_key,
                payload_fingerprint=self.fingerprint(request),
                documents=documents,
                now=now,
            )
            job_id = job.id

        try:
            self._publish_pending(job_id, now=now)
        except Exception as error:
            with self.session_factory.begin() as session:
                repository = JobRepository(session)
                for intent in repository.pending_intents(job_id=job_id, now=now):
                    repository.record_intent_failure(intent.id, summary=type(error).__name__)
            raise PublicationError(job_id) from error
        return SubmissionResponse(job_id=job_id, status="queued")

    def _publish_pending(self, job_id: UUID, *, now: datetime) -> None:
        with self.session_factory() as session:
            intents = JobRepository(session).pending_intents(job_id=job_id, now=now)
            for intent in intents:
                self.publisher.publish(intent)
                intent_id = intent.id
                with self.session_factory.begin() as marking_session:
                    JobRepository(marking_session).mark_intent_delivered(intent_id, now=now)

    def get_progress(
        self, job_id: UUID, *, owner_subject: str = "local-development"
    ) -> JobProgress:
        with self.session_factory() as session:
            job = JobRepository(session).get_job(job_id, owner_subject=owner_subject)
            if job is None:
                raise JobNotFoundError
            documents = list(
                session.scalars(
                    select(Document)
                    .options(selectinload(Document.executions))
                    .where(Document.job_id == job_id)
                    .order_by(Document.external_id)
                )
            )
            return JobProgress(
                job_id=job.id,
                status=job.status,
                total_documents=job.total_documents,
                completed_documents=job.completed_documents,
                failed_documents=job.failed_documents,
                documents=[
                    DocumentProgress(
                        document_id=document.id,
                        external_id=document.external_id,
                        status=document.status,
                        attempt_count=sum(
                            execution.attempt_count for execution in document.executions
                        ),
                        failure_summary=job.failure_summary
                        if document.status == "failed"
                        else None,
                    )
                    for document in documents
                ],
            )

    def replay(
        self, job_id: UUID, *, owner_subject: str = "local-development"
    ) -> SubmissionResponse:
        now = self.now()
        with self.session_factory.begin() as session:
            job = JobRepository(session).get_job(job_id, owner_subject=owner_subject)
            if job is None:
                raise JobNotFoundError
            JobRepository(session).create_replay_intent(
                job_id=job_id, owner_subject=owner_subject, now=now
            )
            job.status = "queued"
        try:
            self._publish_pending(job_id, now=now)
        except Exception as error:
            raise PublicationError(job_id) from error
        return SubmissionResponse(job_id=job_id, status="queued")
