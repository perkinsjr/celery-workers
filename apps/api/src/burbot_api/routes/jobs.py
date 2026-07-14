from uuid import UUID

from burbot_contracts import JobProgress, SubmissionRequest, SubmissionResponse
from burbot_persistence import (
    ExpiredResourceError,
    IdempotencyConflictError,
    InvalidTransitionError,
)
from fastapi import APIRouter, HTTPException, status

from ..dependencies import JobServiceDependency, PrincipalDependency
from ..services import JobNotFoundError, PublicationError

router = APIRouter(
    prefix="/v1/jobs",
    tags=["jobs"],
)


def require_permission(principal: PrincipalDependency, permission: str) -> None:
    if permission not in principal.permissions:
        raise HTTPException(status_code=403, detail=f"missing permission: {permission}")


def publication_failure(error: PublicationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"code": "broker_publication_failed", "job_id": str(error.job_id)},
    )


@router.post("", response_model=SubmissionResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_job(
    request: SubmissionRequest,
    service: JobServiceDependency,
    principal: PrincipalDependency,
) -> SubmissionResponse:
    require_permission(principal, "documents.submit")
    try:
        return service.submit(request, owner_subject=principal.subject)
    except IdempotencyConflictError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except ExpiredResourceError as error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={
                "code": "idempotent_resource_expired",
                "original_job_id": str(error.original_job_id),
            },
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    except PublicationError as error:
        raise publication_failure(error) from error


@router.get("/{job_id}", response_model=JobProgress)
def get_job(
    job_id: UUID, service: JobServiceDependency, principal: PrincipalDependency
) -> JobProgress:
    require_permission(principal, "documents.read")
    try:
        return service.get_progress(job_id, owner_subject=principal.subject)
    except JobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="job not found"
        ) from error


@router.post("/{job_id}/replay", response_model=SubmissionResponse, status_code=202)
def replay_job(
    job_id: UUID, service: JobServiceDependency, principal: PrincipalDependency
) -> SubmissionResponse:
    require_permission(principal, "documents.replay")
    try:
        return service.replay(job_id, owner_subject=principal.subject)
    except JobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="job not found"
        ) from error
    except InvalidTransitionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except PublicationError as error:
        raise publication_failure(error) from error
