"""Metadata for the report formats prepared from a saved workflow."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from spectra_sherpa.app.db.base import Base


class ReportExport(Base):
    __tablename__ = "report_export"
    __table_args__ = (Index("ix_report_export_actor_project", "user_id", "project_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    workflow_id: Mapped[int | None] = mapped_column(ForeignKey("workflow.id", ondelete="SET NULL"))
    workflow_name: Mapped[str] = mapped_column(String(255))
    run_ids: Mapped[list[int]] = mapped_column(JSON)
    format: Mapped[str] = mapped_column(String(16))
    prepared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
