import pytest
from burbot_contracts import MAX_BATCH_SIZE, SubmissionRequest
from pydantic import ValidationError


def document(index: int, **overrides: object) -> dict[str, object]:
    result: dict[str, object] = {"external_id": f"doc-{index}", "content": "synthetic text"}
    result.update(overrides)
    return result


def test_boundary_sized_submission_has_stable_json_round_trip() -> None:
    request = SubmissionRequest.model_validate(
        {
            "idempotency_key": "example-key-123",
            "documents": [document(index) for index in range(MAX_BATCH_SIZE)],
        }
    )

    assert SubmissionRequest.model_validate_json(request.model_dump_json()) == request
    assert len(request.documents) == MAX_BATCH_SIZE


def test_oversized_batch_is_rejected() -> None:
    with pytest.raises(ValidationError):
        SubmissionRequest.model_validate(
            {
                "idempotency_key": "example-key-123",
                "documents": [document(index) for index in range(MAX_BATCH_SIZE + 1)],
            }
        )


@pytest.mark.parametrize(
    "failure",
    [
        {"mode": "unknown"},
        {"mode": "transient", "transient_failures": 0},
        {"mode": "permanent", "transient_failures": 1},
        {"mode": "slow", "delay_seconds": 0},
    ],
)
def test_invalid_failure_directive_is_rejected(failure: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SubmissionRequest.model_validate(
            {
                "idempotency_key": "example-key-123",
                "documents": [document(1, failure=failure)],
            }
        )


def test_duplicate_external_ids_are_rejected() -> None:
    with pytest.raises(ValidationError, match="external_id values must be unique"):
        SubmissionRequest.model_validate(
            {
                "idempotency_key": "example-key-123",
                "documents": [document(1), document(1)],
            }
        )

