"""Retain canonical execution snapshot receipts for future runs."""

import sqlalchemy as sa
from alembic import op

revision = "d1f6s9e2a652"
down_revision = "r8u0w2y4a651"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("execution_run_snapshot"):
        return
    op.create_table(
        "execution_run_snapshot",
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("execution_run.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("snapshot_digest", sa.String(64), nullable=False),
        sa.Column("started_via", sa.String(16), nullable=False),
        sa.CheckConstraint("length(snapshot_digest) = 64", name="ck_execution_run_snapshot_digest"),
        sa.CheckConstraint(
            "started_via IN ('ui', 'api', 'mcp', 'scheduler')",
            name="ck_execution_run_snapshot_started_via",
        ),
    )


def downgrade():
    if sa.inspect(op.get_bind()).has_table("execution_run_snapshot"):
        op.drop_table("execution_run_snapshot")
