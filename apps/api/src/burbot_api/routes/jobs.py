from uuid import UUID

from burbot_contracts import JobProgress, SubmissionRequest, SubmissionResponse
from burbot_persistence import IdempotencyConflictError, InvalidTransitionError
from fastapi import APIRouter, HTTPException, status

from ..dependencies import JobServiceDependency
from ..services import JobNotFoundError, PublicationError

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


@router.post("", response_model=SubmissionResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_job(request: SubmissionRequest, service: JobServiceDependency) -> SubmissionResponse:
    try:
        return service.submit(request)
    except IdempotencyConflictError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except PublicationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "broker_publication_failed",
                "job_id": str(error.job_id),
            },
        ) from error


@router.get("/{job_id}", response_model=JobProgress)
def get_job(job_id: UUID, service: JobServiceDependency) -> JobProgress:
    try:
        return service.get_progress(job_id)
    except JobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="job not found"
        ) from error


@router.post("/{job_id}/replay", response_model=SubmissionResponse, status_code=202)
def replay_job(job_id: UUID, service: JobServiceDependency) -> SubmissionResponse:
    try:
        return service.replay(job_id)
    except JobNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="job not found"
        ) from error
    except InvalidTransitionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except PublicationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "broker_publication_failed", "job_id": str(error.job_id)},
        ) from error
