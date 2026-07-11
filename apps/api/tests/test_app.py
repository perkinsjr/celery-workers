import pytest
from burbot_api import create_app
from burbot_api.dependencies import require_api_key
from burbot_api.routes.health import liveness, readiness
from burbot_api.services import JobService
from burbot_contracts import Settings
from fastapi import HTTPException, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from .test_job_service import FakePublisher


def request_for(app: object) -> Request:
    return Request({"type": "http", "app": app, "headers": []})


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


def test_jobs_require_matching_bearer_key_but_health_stays_public(
    session_factory: sessionmaker[Session],
) -> None:
    app = create_app(
        session_factory=session_factory,
        publisher=FakePublisher(),
        settings=Settings(api_key="expected-key", _env_file=None),
    )
    request = request_for(app)

    with pytest.raises(HTTPException) as missing:
        require_api_key(request, None)
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException):
        require_api_key(
            request,
            HTTPAuthorizationCredentials(scheme="Bearer", credentials="wrong-key"),
        )
    require_api_key(
        request,
        HTTPAuthorizationCredentials(scheme="Bearer", credentials="expected-key"),
    )

    api_routes = {route.path: route for route in app.routes if isinstance(route, APIRoute)}
    assert api_routes["/v1/jobs"].dependencies
    assert not api_routes["/health/live"].dependencies
    assert not api_routes["/health/ready"].dependencies
