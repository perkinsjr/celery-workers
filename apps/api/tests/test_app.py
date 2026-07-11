from burbot_api import create_app
from burbot_api.routes.health import liveness, readiness
from burbot_api.services import JobService
from fastapi import Response
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session, sessionmaker

from .test_job_service import FakePublisher


def test_app_exposes_job_and_distinct_health_routes(
    session_factory: sessionmaker[Session],
) -> None:
    app = create_app(session_factory=session_factory, publisher=FakePublisher())
    routes = {
        (route.path, method)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }

    assert ("/v1/jobs", "POST") in routes
    assert ("/v1/jobs/{job_id}", "GET") in routes
    assert ("/v1/jobs/{job_id}/replay", "POST") in routes
    assert ("/health/live", "GET") in routes
    assert ("/health/ready", "GET") in routes


def test_liveness_is_process_local_and_readiness_checks_dependencies(
    session_factory: sessionmaker[Session],
) -> None:
    assert liveness() == {"status": "ok"}

    unavailable_response = Response()
    unavailable = readiness(
        JobService(session_factory, FakePublisher(available=False)),
        unavailable_response,
    )
    assert unavailable_response.status_code == 503
    assert unavailable["dependencies"] == {"database": True, "broker": False}

    ready_response = Response()
    ready = readiness(
        JobService(session_factory, FakePublisher(available=True)),
        ready_response,
    )
    assert ready_response.status_code == 200
    assert ready["status"] == "ready"
