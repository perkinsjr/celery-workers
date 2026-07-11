"""Create durable job processing tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260711_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamp_columns() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("payload_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("total_documents", sa.Integer(), nullable=False),
        sa.Column("completed_documents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_documents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_summary", sa.String(500)),
        sa.Column("terminal_at", sa.DateTime(timezone=True)),
        *timestamp_columns(),
        sa.CheckConstraint("total_documents > 0", name="ck_jobs_total_positive"),
        sa.CheckConstraint(
            "completed_documents >= 0 AND failed_documents >= 0",
            name="ck_jobs_counters_nonnegative",
        ),
        sa.CheckConstraint(
            "completed_documents + failed_documents <= total_documents",
            name="ck_jobs_counters_bounded",
        ),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("failure_directive", sa.JSON(), nullable=False),
        sa.Column("normalized_content", sa.Text()),
        sa.Column("enrichment_result", sa.JSON()),
        sa.Column("current_stage", sa.String(32), nullable=False, server_default="ingest"),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        *timestamp_columns(),
        sa.UniqueConstraint("job_id", "external_id", name="uq_document_external"),
    )
    op.create_table(
        "stage_executions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("fencing_token", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        *timestamp_columns(),
        sa.UniqueConstraint("document_id", "stage", name="uq_execution_document_stage"),
        sa.CheckConstraint("fencing_token >= 0", name="ck_execution_fencing_nonnegative"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_execution_attempt_nonnegative"),
    )
    op.create_index(
        "ix_execution_reconciliation", "stage_executions", ["status", "lease_expires_at"]
    )
    op.create_table(
        "stage_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "execution_id",
            sa.Uuid(),
            sa.ForeignKey("stage_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("celery_task_id", sa.String(128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("outcome_class", sa.String(32)),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_summary", sa.String(500)),
        sa.UniqueConstraint("execution_id", "attempt_number", name="uq_attempt_number"),
    )
    op.create_table(
        "dispatch_intents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE")),
        sa.Column("logical_key", sa.String(255), nullable=False),
        sa.Column("task_name", sa.String(128), nullable=False),
        sa.Column("destination_queue", sa.String(32), nullable=False),
        sa.Column("envelope", sa.JSON(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivery_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_delivery_error", sa.String(500)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        *timestamp_columns(),
        sa.UniqueConstraint("logical_key", name="uq_dispatch_logical_key"),
    )
    op.create_index("ix_dispatch_delivery", "dispatch_intents", ["delivered_at", "available_at"])


def downgrade() -> None:
    op.drop_table("dispatch_intents")
    op.drop_table("stage_attempts")
    op.drop_table("stage_executions")
    op.drop_table("documents")
    op.drop_table("jobs")
