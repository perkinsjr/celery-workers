from enum import StrEnum


class QueueName(StrEnum):
    INGEST = "ingest"
    ENRICHMENT = "enrichment"
    MAINTENANCE = "maintenance"


class StageName(StrEnum):
    INGEST = "ingest"
    ENRICHMENT = "enrichment"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_SCHEDULED = "retry_scheduled"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class FailureMode(StrEnum):
    NONE = "none"
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    SLOW = "slow"
    WORKER_LOSS = "worker_loss"

