"""Persist external MCP access independently of BYOK workflow context."""

import sqlalchemy as sa
from alembic import op

revision = "a92ba18d32c1"
down_revision = "e2g7t0f3b763"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("user_egress_defaults"):
        return
    if "allow_external_mcp" not in {col["name"] for col in inspector.get_columns("user_egress_defaults")}:
        op.add_column(
            "user_egress_defaults",
            sa.Column("allow_external_mcp", sa.Boolean(), nullable=False, server_default=sa.true()),
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user_egress_defaults") and "allow_external_mcp" in {
        col["name"] for col in inspector.get_columns("user_egress_defaults")
    }:
        op.drop_column("user_egress_defaults", "allow_external_mcp")
