from typing import Literal, Self

from pydantic import AnyUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Immutable process configuration shared by API and worker entry points."""

    model_config = SettingsConfigDict(
        env_prefix="BURBOT_",
        env_file=".env",
        extra="ignore",
        frozen=True,
    )

    environment: Literal["local", "test", "production"] = "local"
    database_url: str | None = None
    broker_url: str | None = None
    api_key: SecretStr | None = None
    otel_exporter_endpoint: AnyUrl | None = None
    service_name: str = "burbot"
    max_batch_size: int = 100
    max_document_length: int = 10_000
    retention_days: int = 30
    idempotency_tombstone_days: int = 90

    @model_validator(mode="after")
    def production_dependencies_are_configured(self) -> Self:
        if self.environment == "production":
            missing = [
                name
                for name in ("database_url", "broker_url", "otel_exporter_endpoint", "api_key")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"production configuration requires: {', '.join(missing)}")
        return self
