from burbot_contracts import Settings
from burbot_telemetry import initialize_telemetry

from .main import create_app
from .publisher import CeleryBrokerPublisher

settings = Settings()
if settings.broker_url is None:
    raise RuntimeError("BURBOT_BROKER_URL is required to start the API")
initialize_telemetry(
    settings.service_name,
    exporter_endpoint=str(settings.otel_exporter_endpoint)
    if settings.otel_exporter_endpoint is not None
    else None,
)
app = create_app(settings=settings, publisher=CeleryBrokerPublisher(settings.broker_url))
