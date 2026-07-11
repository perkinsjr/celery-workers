import json
import logging

from burbot_telemetry import JsonFormatter, bind_correlation, redact_text, sanitize


def test_sensitive_payload_and_identifiers_are_redacted() -> None:
    assert sanitize(
        {
            "content": "secret body",
            "idempotency_key": "key",
            "safe": {"token": "credential", "outcome": "failed"},
        }
    ) == {
        "content": "[REDACTED]",
        "idempotency_key": "[REDACTED]",
        "safe": {"token": "[REDACTED]", "outcome": "failed"},
    }


def test_json_log_contains_correlation_but_not_sensitive_fields() -> None:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "processed", (), None)
    record.fields = {"content": "private", "stage": "ingest"}
    with bind_correlation(correlation_id="request-1", job_id="job-1"):
        output = json.loads(JsonFormatter().format(record))

    assert output["correlation_id"] == "request-1"
    assert output["job_id"] == "job-1"
    assert output["content"] == "[REDACTED]"
    assert output["stage"] == "ingest"


def test_free_form_credentials_and_dsn_userinfo_are_redacted() -> None:
    message = (
        "authorization: Bearer abc.def api_key=topsecret "
        "postgresql://user:password@database/burbot client_secret=hush"
    )
    redacted = redact_text(message)

    assert "abc.def" not in redacted
    assert "topsecret" not in redacted
    assert "user:password" not in redacted
    assert "hush" not in redacted
    assert redacted.count("[REDACTED]") >= 4


def test_sensitive_key_vocabulary_is_redacted_recursively() -> None:
    fields = {
        key: "secret"
        for key in (
            "authorization",
            "api_key",
            "access_token",
            "client_secret",
            "password",
            "token",
            "dsn",
        )
    }
    assert set(sanitize(fields).values()) == {"[REDACTED]"}
