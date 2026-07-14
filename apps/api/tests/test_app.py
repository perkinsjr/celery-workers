import json

import pytest
from burbot_api import create_app
from burbot_api.dependencies import require_principal
from burbot_api.routes.health import liveness, readiness
from burbot_api.services import JobService
from burbot_contracts import Settings
from fastapi import HTTPException, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from .test_job_service import FakePublisher


def request_for(app: object, headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    return Request({"type": "http", "app": app, "headers": headers or []})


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
        require_principal(request, None)
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException):
        require_principal(
            request,
            HTTPAuthorizationCredentials(scheme="Bearer", credentials="wrong-key"),
        )
    principal = require_principal(
        request,
        HTTPAuthorizationCredentials(scheme="Bearer", credentials="expected-key"),
    )
    assert principal.subject == "local-development"

    api_routes = {route.path: route for route in app.routes if isinstance(route, APIRoute)}
    assert api_routes["/v1/jobs"].dependant.dependencies
    assert not api_routes["/health/live"].dependencies
    assert not api_routes["/health/ready"].dependencies


def test_sentinel_mode_requires_and_parses_verified_principal(
    session_factory: sessionmaker[Session],
) -> None:
    app = create_app(
        session_factory=session_factory,
        publisher=FakePublisher(),
        settings=Settings(auth_mode="unkey_sentinel", _env_file=None),
    )
    with pytest.raises(HTTPException) as missing:
        require_principal(request_for(app), None)
    assert missing.value.status_code == 401

    payload = {
        "version": "v1",
        "subject": "customer-42",
        "type": "API_KEY",
        "source": {
            "key": {
                "keyId": "key_123",
                "keySpaceId": "ks_123",
                "permissions": ["documents.submit", "documents.read"],
            }
        },
    }
    request = request_for(
        app,
        [(b"x-unkey-principal", json.dumps(payload).encode())],
    )
    principal = require_principal(request, None)
    assert principal.subject == "customer-42"
    assert principal.permissions == frozenset({"documents.submit", "documents.read"})
