from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b'{"status":"ok"}\n'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *args: object) -> None:
        return


class ProcessHealthServer:
    def __init__(self, *, port: int) -> None:
        self._server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
        self._thread = Thread(
            target=self._server.serve_forever,
            name="burbot-health-server",
            daemon=True,
        )

    @property
    def port(self) -> int:
        return int(self._server.server_port)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


_process_health_server: ProcessHealthServer | None = None


def start_process_health_server(**_kwargs: object) -> None:
    global _process_health_server
    if _process_health_server is not None:
        return
    _process_health_server = ProcessHealthServer(port=int(os.getenv("PORT", "8080")))
    _process_health_server.start()


def stop_process_health_server(**_kwargs: object) -> None:
    global _process_health_server
    if _process_health_server is None:
        return
    _process_health_server.stop()
    _process_health_server = None
