"""Record per-specimen development and held-out use across runs."""

import sqlalchemy as sa
from alembic import op

revision = "e2g7t0f3b763"
down_revision = "d1f6s9e2a652"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("heldout_member_use"):
        return
    op.create_table(
        "heldout_member_use",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("domain", sa.String(16), nullable=False),
        sa.Column("field", sa.String(128), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("first_run_id", sa.Integer(), nullable=False),
        sa.Column("last_run_id", sa.Integer(), nullable=False),
        sa.Column("last_run_key", sa.String(64), nullable=False),
        sa.Column("run_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "actor_id", "project_id", "domain", "field", "digest", "role", "channel", name="uq_heldout_member_use"
        ),
        sa.CheckConstraint("role IN ('development', 'held_out')", name="ck_heldout_member_use_role"),
        sa.CheckConstraint("length(digest) = 64", name="ck_heldout_member_use_digest"),
        sa.CheckConstraint("run_count >= 1", name="ck_heldout_member_use_count"),
    )
    op.create_index(
        "ix_heldout_member_use_actor_digest", "heldout_member_use", ["actor_id", "domain", "field", "digest"]
    )
    op.create_index(
        "ix_heldout_member_use_project_digest", "heldout_member_use", ["project_id", "domain", "field", "digest"]
    )


def downgrade():
    if sa.inspect(op.get_bind()).has_table("heldout_member_use"):
        op.drop_index("ix_heldout_member_use_project_digest", table_name="heldout_member_use")
        op.drop_index("ix_heldout_member_use_actor_digest", table_name="heldout_member_use")
        op.drop_table("heldout_member_use")
