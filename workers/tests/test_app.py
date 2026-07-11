from burbot_contracts import Settings
from burbot_workers import create_celery_app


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
