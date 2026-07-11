import sys

from burbot_telemetry import DomainMetrics, initialize_telemetry
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider


def test_domain_metric_attributes_are_low_cardinality() -> None:
    assert DomainMetrics.attributes(stage="ingest", outcome="retry_scheduled") == {
        "stage": "ingest",
        "outcome": "retry_scheduled",
    }


def test_exporter_initialization_failure_is_nonfatal() -> None:
    def fail(_traces: TracerProvider, _metrics: MeterProvider) -> None:
        raise ConnectionError("collector unavailable")

    runtime = initialize_telemetry("test-service", install_exporters=fail)

    assert runtime.exporter_enabled is False


def test_missing_otlp_exporter_dependency_is_nonfatal(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter", None)

    runtime = initialize_telemetry("test-service", exporter_endpoint="http://collector:4317")

    assert runtime.exporter_enabled is False
