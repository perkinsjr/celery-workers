from burbot_contracts import Settings
from burbot_workers import create_celery_app
from burbot_workers.app import initialize_process_telemetry


def test_celery_uses_json_only_and_duplicate_safe_delivery_settings() -> None:
    app = create_celery_app(Settings(_env_file=None))

    assert app.conf.accept_content == ["json"]
    assert app.conf.task_serializer == "json"
    assert app.conf.task_acks_late is True
    assert app.conf.task_reject_on_worker_lost is True
    assert app.conf.worker_prefetch_multiplier == 1


def test_declared_tasks_route_to_specialized_queues() -> None:
    app = create_celery_app(Settings(_env_file=None))
    routes = app.conf.task_routes

    assert routes["burbot.ingest_document"]["queue"] == "ingest"
    assert routes["burbot.enrich_document"]["queue"] == "enrichment"
    assert routes["burbot.deliver_intents"]["queue"] == "maintenance"


def test_worker_process_telemetry_uses_configured_endpoint(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    initialized: list[tuple[str, str | None]] = []
    monkeypatch.setenv("BURBOT_SERVICE_NAME", "worker-test")
    monkeypatch.setenv("BURBOT_OTEL_EXPORTER_ENDPOINT", "http://collector:4317")
    monkeypatch.setattr(
        "burbot_workers.app.initialize_telemetry",
        lambda service_name, *, exporter_endpoint: initialized.append(
            (service_name, exporter_endpoint)
        ),
    )

    initialize_process_telemetry()

    assert initialized == [("worker-test", "http://collector:4317/")]
