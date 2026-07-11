import logging
from collections.abc import Callable
from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from .logging import configure_json_logging

ExporterInstaller = Callable[[TracerProvider, MeterProvider], None]


@dataclass(frozen=True)
class TelemetryRuntime:
    exporter_enabled: bool


def initialize_telemetry(
    service_name: str,
    *,
    install_exporters: ExporterInstaller | None = None,
) -> TelemetryRuntime:
    configure_json_logging()
    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    meter_provider = MeterProvider(resource=resource)
    exporter_enabled = False
    if install_exporters is not None:
        try:
            install_exporters(tracer_provider, meter_provider)
            exporter_enabled = True
        except Exception as error:
            logging.getLogger(__name__).warning(
                "telemetry exporter initialization failed",
                extra={"fields": {"error_class": type(error).__name__}},
            )
    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(meter_provider)
    return TelemetryRuntime(exporter_enabled=exporter_enabled)
