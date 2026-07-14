from pathlib import Path
from typing import Literal, Self

from pydantic import AnyUrl, SecretStr, field_validator, model_validator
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
    auth_mode: Literal["local_bearer", "unkey_sentinel"] = "local_bearer"
    database_url: str | None = None
    broker_url: str | None = None
    api_key: SecretStr | None = None
    otel_exporter_endpoint: AnyUrl | None = None
    service_name: str = "burbot"
    max_batch_size: int = 100
    max_document_length: int = 10_000
    retention_days: int = 30
    idempotency_tombstone_days: int = 90

    @field_validator("database_url", mode="before")
    @classmethod
    def use_psycopg_v3_driver(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        system_ca = Path("/etc/ssl/certs/ca-certificates.crt")
        if "sslrootcert=system" in value and system_ca.exists():
            value = value.replace("sslrootcert=system", f"sslrootcert={system_ca}")
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @model_validator(mode="after")
    def production_dependencies_are_configured(self) -> Self:
        if self.environment == "production":
            required = ["database_url", "broker_url", "otel_exporter_endpoint"]
            if self.auth_mode == "local_bearer":
                required.append("api_key")
            missing = [name for name in required if getattr(self, name) is None]
            if missing:
                raise ValueError(f"production configuration requires: {', '.join(missing)}")
        return self
