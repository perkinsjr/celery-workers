import pytest
from burbot_processing import (
    PermanentProcessingError,
    TransientProcessingError,
    enrich,
    normalize,
)


def test_normalization_and_enrichment_are_deterministic() -> None:
    normalized = normalize("  Acme   builds Tools ", {}, attempt=1)
    assert normalized.content == "Acme builds Tools"
    assert enrich(normalized.content, {}, attempt=1) == enrich(normalized.content, {}, attempt=9)


def test_transient_directive_fails_only_configured_attempts() -> None:
    directive = {"mode": "transient", "transient_failures": 2}
    with pytest.raises(TransientProcessingError):
        normalize("data", directive, attempt=2)
    assert normalize("data", directive, attempt=3).content == "data"


def test_permanent_directive_never_becomes_retryable() -> None:
    with pytest.raises(PermanentProcessingError):
        normalize("data", {"mode": "permanent"}, attempt=1)
