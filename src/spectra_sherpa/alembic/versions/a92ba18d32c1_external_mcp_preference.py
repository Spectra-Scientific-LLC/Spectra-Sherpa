"""Persist external MCP access independently of BYOK workflow context."""

import sqlalchemy as sa
from alembic import op

revision = "a92ba18d32c1"
down_revision = "e2g7t0f3b763"
branch_labels = None
depends_on = None


def upgrade():
    if "allow_external_mcp" not in {
        col["name"] for col in sa.inspect(op.get_bind()).get_columns("user_egress_defaults")
    }:
        op.add_column(
            "user_egress_defaults",
            sa.Column("allow_external_mcp", sa.Boolean(), nullable=False, server_default=sa.true()),
        )


def downgrade():
    op.drop_column("user_egress_defaults", "allow_external_mcp")
