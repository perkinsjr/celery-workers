from burbot_contracts import Settings
from burbot_persistence import create_database_engine, create_session_factory
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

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
    app.state.job_service = JobService(
        session_factory,
        publisher or UnconfiguredPublisher(),
    )
    app.include_router(health_router)
    app.include_router(jobs_router)
    return app
