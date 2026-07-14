import json
import secrets
from typing import Annotated, cast

from burbot_contracts import Settings, UnkeyPrincipal
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from .services import JobService


def get_job_service(request: Request) -> JobService:
    return cast(JobService, request.app.state.job_service)


JobServiceDependency = Annotated[JobService, Depends(get_job_service)]

_bearer = HTTPBearer(auto_error=False)


def require_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UnkeyPrincipal:
    settings = cast(Settings, request.app.state.settings)
    if settings.auth_mode == "unkey_sentinel":
        raw_principal = request.headers.get("x-unkey-principal")
        if raw_principal is None:
            raise HTTPException(status_code=401, detail="missing Unkey principal")
        try:
            return UnkeyPrincipal.model_validate(json.loads(raw_principal))
        except (json.JSONDecodeError, ValidationError) as error:
            raise HTTPException(status_code=401, detail="invalid Unkey principal") from error

    expected = settings.api_key
    if (
        expected is None
        or credentials is None
        or credentials.scheme.lower() != "bearer"
        or not secrets.compare_digest(credentials.credentials, expected.get_secret_value())
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return UnkeyPrincipal.model_validate(
        {
            "version": "v1",
            "subject": "local-development",
            "type": "API_KEY",
            "source": {
                "key": {
                    "keyId": "local",
                    "keySpaceId": "local",
                    "permissions": ["documents.submit", "documents.read", "documents.replay"],
                }
            },
        }
    )


PrincipalDependency = Annotated[UnkeyPrincipal, Depends(require_principal)]
