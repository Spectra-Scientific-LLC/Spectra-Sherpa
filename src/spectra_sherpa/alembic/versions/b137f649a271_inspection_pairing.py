"""Add empty managed assistant identities without adopting any existing grants."""

import sqlalchemy as sa
from alembic import op

revision = "b137f649a271"
down_revision = "a92ba18d32c1"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("inspection_pairing"):
        op.create_table(
            "inspection_pairing",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
            sa.Column("client_label", sa.String(80), nullable=False),
            sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_inspection_pairing_user_id", "inspection_pairing", ["user_id"])
    if not inspector.has_table("inspection_project_link"):
        op.create_table(
            "inspection_project_link",
            sa.Column(
                "pairing_id",
                sa.String(36),
                sa.ForeignKey("inspection_pairing.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="CASCADE"), primary_key=True),
            sa.Column(
                "grant_id",
                sa.String(36),
                sa.ForeignKey("inspection_grant.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
        )


def downgrade():
    bind = op.get_bind()
    tables = ("inspection_project_link", "inspection_pairing")
    present = [name for name in tables if sa.inspect(bind).has_table(name)]
    for name in present:
        if bind.scalar(sa.select(sa.literal(1)).select_from(sa.table(name)).limit(1)):
            raise RuntimeError("Managed inspection pairings must be reconciled before downgrade")
    for name in present:
        op.drop_table(name)
