from uuid import uuid4

import pytest
from burbot_contracts import TaskEnvelope
from pydantic import ValidationError


def envelope(**overrides: object) -> dict[str, object]:
    result: dict[str, object] = {
        "task_name": "burbot.ingest_document",
        "job_id": uuid4(),
        "document_id": uuid4(),
        "stage": "ingest",
        "dispatch_intent_id": uuid4(),
        "correlation": {"correlation_id": uuid4()},
    }
    result.update(overrides)
    return result


def test_task_envelope_contains_references_not_document_content() -> None:
    message = TaskEnvelope.model_validate(envelope())

    assert message.schema_version == 1
    assert "content" not in message.model_dump()


def test_unsupported_task_schema_version_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskEnvelope.model_validate(envelope(schema_version=2))


def test_unknown_task_name_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskEnvelope.model_validate(envelope(task_name="burbot.unregistered"))

