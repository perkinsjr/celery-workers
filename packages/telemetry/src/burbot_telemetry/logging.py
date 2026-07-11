import json
import logging
from datetime import UTC, datetime
from typing import Any

from .correlation import current_correlation

SENSITIVE_KEYS = {
    "content",
    "document_id",
    "idempotency_key",
    "password",
    "payload",
    "secret",
    "token",
}


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if str(key).lower() in SENSITIVE_KEYS else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [sanitize(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        correlation = current_correlation()
        data: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in correlation.__dict__.items():
            if value is not None:
                data[key] = value
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            data.update(sanitize(fields))
        if record.exc_info and record.exc_info[0] is not None:
            data["error_class"] = record.exc_info[0].__name__
        return json.dumps(data, separators=(",", ":"), default=str)


def configure_json_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
