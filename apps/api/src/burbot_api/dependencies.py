from typing import Annotated, cast

from fastapi import Depends, Request

from .services import JobService


def get_job_service(request: Request) -> JobService:
    return cast(JobService, request.app.state.job_service)


JobServiceDependency = Annotated[JobService, Depends(get_job_service)]
