from functools import lru_cache

from burbot_contracts import Settings
from burbot_persistence import create_database_engine, create_session_factory
from sqlalchemy.orm import Session, sessionmaker

from .execution import PipelineRunner


@lru_cache(maxsize=1)
def session_factory() -> sessionmaker[Session]:
    settings = Settings()
    if settings.database_url is None:
        raise RuntimeError("BURBOT_DATABASE_URL is required for worker tasks")
    return create_session_factory(create_database_engine(settings.database_url))


def create_runner() -> PipelineRunner:
    return PipelineRunner(session_factory())
