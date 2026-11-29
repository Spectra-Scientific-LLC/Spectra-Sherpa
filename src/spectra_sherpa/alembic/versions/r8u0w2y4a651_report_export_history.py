"""Record report export activity for the Workbench."""

import sqlalchemy as sa
from alembic import op

revision = "r8u0w2y4a651"
down_revision = "w2x4y6z8a650"
branch_labels = None
depends_on = None


def upgrade():
    # Adopt the shared table if profile bootstrap or hosted Alembic created it.
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("report_export"):
        columns = {column["name"] for column in inspector.get_columns("report_export")}
        if columns != {
            "id",
            "project_id",
            "user_id",
            "workflow_id",
            "workflow_name",
            "run_ids",
            "format",
            "prepared_at",
        }:
            raise RuntimeError("Existing report_export table does not match the report history schema.")
        indexes = {index["name"] for index in inspector.get_indexes("report_export")}
        if "ix_report_export_actor_project" not in indexes:
            op.create_index("ix_report_export_actor_project", "report_export", ["user_id", "project_id", "id"])
        return

    op.create_table(
        "report_export",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workflow_id", sa.Integer(), sa.ForeignKey("workflow.id", ondelete="SET NULL")),
        sa.Column("workflow_name", sa.String(255), nullable=False),
        sa.Column("run_ids", sa.JSON(), nullable=False),
        sa.Column("format", sa.String(16), nullable=False),
        sa.Column("prepared_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_report_export_actor_project", "report_export", ["user_id", "project_id", "id"])


def downgrade():
    rows = op.get_bind().execute(sa.text("SELECT 1 FROM report_export LIMIT 1"))
    if rows.first() is not None:
        raise RuntimeError("Refusing to discard retained report history.")
    op.drop_table("report_export")
