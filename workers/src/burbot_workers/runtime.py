from burbot_contracts import Settings
from burbot_persistence import create_database_engine, create_session_factory

from .execution import PipelineRunner


def create_runner() -> PipelineRunner:
    settings = Settings()
    if settings.database_url is None:
        raise RuntimeError("BURBOT_DATABASE_URL is required for worker tasks")
    return PipelineRunner(create_session_factory(create_database_engine(settings.database_url)))
