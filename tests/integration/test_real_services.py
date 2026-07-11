from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from burbot_api.publisher import CeleryBrokerPublisher
from burbot_contracts import Settings
from burbot_persistence import JobRepository, create_database_engine, create_session_factory
from burbot_workers import create_celery_app


def configured_settings() -> Settings:
    settings = Settings(_env_file=None)
    if settings.database_url is None or settings.broker_url is None:
        pytest.skip("real PostgreSQL and Redis URLs are not configured")
    return settings


def test_concurrent_idempotent_submission_has_one_winner() -> None:
    settings = configured_settings()
    assert settings.database_url is not None
    factory = create_session_factory(create_database_engine(settings.database_url))
    idempotency_key = f"integration-{uuid4()}"

    def submit() -> tuple[str, bool]:
        with factory.begin() as session:
            job, created = JobRepository(session).create_or_get_job(
                idempotency_key=idempotency_key,
                payload_fingerprint="a" * 64,
                documents=[{"external_id": "doc", "content": "content", "failure_directive": {}}],
                now=datetime.now(UTC),
            )
            return str(job.id), created

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: submit(), range(2)))

    assert len({job_id for job_id, _created in results}) == 1
    assert sum(created for _job_id, created in results) == 1


def test_redis_broker_is_reachable_and_routes_are_loaded() -> None:
    settings = configured_settings()
    assert settings.broker_url is not None

    assert CeleryBrokerPublisher(settings.broker_url).ping()
    routes = create_celery_app(settings).conf.task_routes
    assert routes["burbot.ingest_document"]["queue"] == "ingest"
    assert routes["burbot.enrich_document"]["queue"] == "enrichment"
    assert routes["burbot.deliver_intents"]["queue"] == "maintenance"
