from datetime import UTC, datetime

from burbot_api.services import JobService
from burbot_contracts import SubmissionRequest
from burbot_persistence import Base, DispatchIntent, Document, create_session_factory
from burbot_workers.execution import PipelineRunner
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


class RecordingPublisher:
    def __init__(self) -> None:
        self.published: list[object] = []

    def publish(self, intent: DispatchIntent) -> None:
        self.published.append(intent.id)

    def ping(self) -> bool:
        return True


class FixedRunner(PipelineRunner):
    @staticmethod
    def now() -> datetime:
        return datetime(2026, 7, 11, 12, 0, tzinfo=UTC)


def factory() -> sessionmaker[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return create_session_factory(engine)


def test_submit_process_and_poll_complete_lifecycle() -> None:
    sessions = factory()
    publisher = RecordingPublisher()
    service = JobService(sessions, publisher)
    submitted = service.submit(
        SubmissionRequest.model_validate(
            {
                "idempotency_key": "e2e-example-key",
                "documents": [{"external_id": "doc-1", "content": "Acme builds Tools"}],
            }
        )
    )
    with sessions() as session:
        document = session.scalar(select(Document))
        assert document is not None
        document_id = document.id

    runner = FixedRunner(sessions)
    ingest = runner.run(document_id=document_id, stage="ingest", celery_task_id="ingest-1")
    enrichment = runner.run(
        document_id=document_id,
        stage="enrichment",
        celery_task_id="enrich-1",
    )
    assert ingest.outcome == "succeeded"
    assert enrichment.outcome == "succeeded"

    progress = service.get_progress(submitted.job_id)
    assert progress.status == "completed"
    assert progress.completed_documents == 1
    assert progress.documents[0].status == "succeeded"
