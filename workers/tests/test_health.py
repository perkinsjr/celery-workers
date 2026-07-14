from urllib.request import urlopen

from burbot_workers import health
from burbot_workers.health import ProcessHealthServer


def test_process_health_server_answers_http_checks() -> None:
    server = ProcessHealthServer(port=0)
    server.start()

    try:
        with urlopen(f"http://127.0.0.1:{server.port}/healthz", timeout=1) as response:
            assert response.status == 200
            assert response.read() == b'{"status":"ok"}\n'
    finally:
        server.stop()


def test_process_lifecycle_uses_port_and_starts_once(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    events: list[tuple[str, int | None]] = []

    class FakeServer:
        def __init__(self, *, port: int) -> None:
            events.append(("create", port))

        def start(self) -> None:
            events.append(("start", None))

        def stop(self) -> None:
            events.append(("stop", None))

    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setattr(health, "ProcessHealthServer", FakeServer)
    monkeypatch.setattr(health, "_process_health_server", None)

    health.start_process_health_server()
    health.start_process_health_server()
    health.stop_process_health_server()

    assert events == [("create", 9090), ("start", None), ("stop", None)]
