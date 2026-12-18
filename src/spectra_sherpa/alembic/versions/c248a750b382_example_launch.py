"""Keep launch receipts in the same transaction as the bound example."""

import sqlalchemy as sa
from alembic import op

revision = "c248a750b382"
down_revision = "b137f649a271"


def upgrade():
    if sa.inspect(op.get_bind()).has_table("example_launch"):
        return
    op.create_table(
        "example_launch",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("launch_id", sa.String(36), primary_key=True),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="SET NULL")),
        sa.Column("workflow_id", sa.Integer(), sa.ForeignKey("workflow.id", ondelete="SET NULL")),
    )
    for field in ("project_id", "workflow_id"):
        op.create_index(f"ix_example_launch_{field}", "example_launch", [field])


def downgrade():
    if op.get_bind().scalar(sa.select(sa.literal(1)).select_from(sa.table("example_launch")).limit(1)):
        raise RuntimeError("Reconcile example launch receipts before downgrade")
    op.drop_table("example_launch")
