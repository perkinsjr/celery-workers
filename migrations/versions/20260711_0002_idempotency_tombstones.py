"""Add retained idempotency tombstones."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260711_0002"
down_revision: str | None = "20260711_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "idempotency_tombstones",
        sa.Column("idempotency_key", sa.String(128), primary_key=True),
        sa.Column("payload_fingerprint", sa.String(64), nullable=False),
        sa.Column("original_job_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_idempotency_tombstones_expires_at",
        "idempotency_tombstones",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_table("idempotency_tombstones")
