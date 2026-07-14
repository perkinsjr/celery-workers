"""scope jobs and idempotency to an authenticated principal

Revision ID: 20260711_0003
Revises: 20260711_0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260711_0003"
down_revision: str | None = "20260711_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "owner_subject",
            sa.String(length=255),
            nullable=False,
            server_default="local-development",
        ),
    )
    op.drop_constraint("jobs_idempotency_key_key", "jobs", type_="unique")
    op.create_unique_constraint(
        "uq_job_owner_idempotency", "jobs", ["owner_subject", "idempotency_key"]
    )
    op.create_index("ix_jobs_owner_subject", "jobs", ["owner_subject"])
    op.alter_column("jobs", "owner_subject", server_default=None)

    op.add_column(
        "idempotency_tombstones",
        sa.Column(
            "owner_subject",
            sa.String(length=255),
            nullable=False,
            server_default="local-development",
        ),
    )
    op.drop_constraint("idempotency_tombstones_pkey", "idempotency_tombstones", type_="primary")
    op.create_primary_key(
        "idempotency_tombstones_pkey",
        "idempotency_tombstones",
        ["owner_subject", "idempotency_key"],
    )
    op.alter_column("idempotency_tombstones", "owner_subject", server_default=None)


def downgrade() -> None:
    op.drop_constraint("idempotency_tombstones_pkey", "idempotency_tombstones", type_="primary")
    op.create_primary_key(
        "idempotency_tombstones_pkey", "idempotency_tombstones", ["idempotency_key"]
    )
    op.drop_column("idempotency_tombstones", "owner_subject")

    op.drop_index("ix_jobs_owner_subject", table_name="jobs")
    op.drop_constraint("uq_job_owner_idempotency", "jobs", type_="unique")
    op.create_unique_constraint("jobs_idempotency_key_key", "jobs", ["idempotency_key"])
    op.drop_column("jobs", "owner_subject")
