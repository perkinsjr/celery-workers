import pytest
from burbot_contracts import Settings
from pydantic import ValidationError


def test_settings_are_immutable() -> None:
    settings = Settings(_env_file=None)

    with pytest.raises(ValidationError):
        settings.service_name = "changed"


def test_production_requires_database_broker_and_telemetry() -> None:
    with pytest.raises(ValidationError, match="database_url, broker_url, otel_exporter_endpoint"):
        Settings(environment="production", _env_file=None)


def test_complete_production_settings_are_valid() -> None:
    settings = Settings(
        environment="production",
        database_url="postgresql+psycopg://user:pass@db/burbot",
        broker_url="redis://redis:6379/0",
        otel_exporter_endpoint="http://otel-collector:4317",
        api_key="production-key",
        _env_file=None,
    )

    assert settings.environment == "production"
