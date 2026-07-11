from collections.abc import Awaitable, Callable
from uuid import uuid4

from burbot_contracts import Settings
from burbot_persistence import create_database_engine, create_session_factory
from burbot_telemetry import bind_correlation
from fastapi import FastAPI
from opentelemetry import trace
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import Response

from .publisher import IntentPublisher, UnconfiguredPublisher
from .routes import health_router, jobs_router
from .services import JobService


def create_app(
    *,
    session_factory: sessionmaker[Session] | None = None,
    publisher: IntentPublisher | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings()
    if session_factory is None:
        if resolved_settings.database_url is None:
            raise RuntimeError("BURBOT_DATABASE_URL is required to start the API")
        session_factory = create_session_factory(
            create_database_engine(resolved_settings.database_url)
        )
    app = FastAPI(title="Burbot", version="0.1.0")
    app.state.settings = resolved_settings

    @app.middleware("http")
    async def correlation_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        correlation_id = str(uuid4())
        tracer = trace.get_tracer("burbot.api")
        with (
            tracer.start_as_current_span("http.request"),
            bind_correlation(correlation_id=correlation_id),
        ):
            response = await call_next(request)
            response.headers["x-correlation-id"] = correlation_id
            return response

    app.state.job_service = JobService(
        session_factory,
        publisher or UnconfiguredPublisher(),
        environment=resolved_settings.environment,
    )
    app.include_router(health_router)
    app.include_router(jobs_router)
    return app
