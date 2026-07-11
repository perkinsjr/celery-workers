from burbot_workers.runtime import session_factory
from pytest import MonkeyPatch


def test_session_factory_is_cached_per_worker_process(monkeypatch: MonkeyPatch) -> None:
    session_factory.cache_clear()
    monkeypatch.setenv("BURBOT_DATABASE_URL", "sqlite+pysqlite:///:memory:")

    first = session_factory()
    second = session_factory()

    assert first is second
    session_factory.cache_clear()
