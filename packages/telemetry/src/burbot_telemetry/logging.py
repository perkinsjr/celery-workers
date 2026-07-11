import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from .correlation import current_correlation

SENSITIVE_KEYS = {
    "access_token",
    "api_key",
    "authorization",
    "client_secret",
    "content",
    "document_id",
    "idempotency_key",
    "password",
    "payload",
    "secret",
    "token",
    "dsn",
}

_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_DSN_CREDENTIALS = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?P<userinfo>[^@/\s]+)@", re.I)
_ASSIGNMENT = re.compile(
    r"(?i)\b(authorization|api_key|access_token|client_secret|password|token)\b\s*[:=]\s*([^\s,;]+)"
)


def redact_text(value: str) -> str:
    value = _BEARER.sub("Bearer [REDACTED]", value)
    value = _DSN_CREDENTIALS.sub(r"\g<scheme>[REDACTED]@", value)
    return _ASSIGNMENT.sub(lambda match: f"{match.group(1)}=[REDACTED]", value)


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if str(key).lower() in SENSITIVE_KEYS else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        correlation = current_correlation()
        data: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": redact_text(record.getMessage()),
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
