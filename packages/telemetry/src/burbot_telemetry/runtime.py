import logging
from collections.abc import Callable
from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from .logging import configure_json_logging

ExporterInstaller = Callable[[TracerProvider, MeterProvider], None]


@dataclass(frozen=True)
class TelemetryRuntime:
    exporter_enabled: bool


def initialize_telemetry(
    service_name: str,
    *,
    exporter_endpoint: str | None = None,
    install_exporters: ExporterInstaller | None = None,
) -> TelemetryRuntime:
    configure_json_logging()
    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    exporter_enabled = False
    metric_readers: list[PeriodicExportingMetricReader] = []
    if exporter_endpoint is not None:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
                OTLPMetricExporter,
            )
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

            insecure = exporter_endpoint.startswith("http://")
            tracer_provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=exporter_endpoint, insecure=insecure))
            )
            metric_readers.append(
                PeriodicExportingMetricReader(
                    OTLPMetricExporter(endpoint=exporter_endpoint, insecure=insecure)
                )
            )
            exporter_enabled = True
        except Exception as error:
            _log_exporter_failure(error)
    meter_provider = MeterProvider(resource=resource, metric_readers=metric_readers)
    if install_exporters is not None:
        try:
            install_exporters(tracer_provider, meter_provider)
            exporter_enabled = True
        except Exception as error:
            _log_exporter_failure(error)
    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(meter_provider)
    return TelemetryRuntime(exporter_enabled=exporter_enabled)


def _log_exporter_failure(error: Exception) -> None:
    logging.getLogger(__name__).warning(
        "telemetry exporter initialization failed",
        extra={"fields": {"error_class": type(error).__name__}},
    )
