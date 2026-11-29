"""Per-specimen record of development and held-out use across runs."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from spectra_sherpa.app.db.base import Base


class HeldoutMemberUse(Base):
    """One specimen token's use in one role and channel, counted over an actor's project runs.

    Only token digests are stored, never raw specimen identifiers. Each row is
    written only by an atomic upsert, so concurrent runs cannot lose a count.
    """

    __tablename__ = "heldout_member_use"
    __table_args__ = (
        UniqueConstraint(
            "actor_id", "project_id", "domain", "field", "digest", "role", "channel", name="uq_heldout_member_use"
        ),
        CheckConstraint("role IN ('development', 'held_out')", name="ck_heldout_member_use_role"),
        CheckConstraint("length(digest) = 64", name="ck_heldout_member_use_digest"),
        CheckConstraint("run_count >= 1", name="ck_heldout_member_use_count"),
        Index("ix_heldout_member_use_actor_digest", "actor_id", "domain", "field", "digest"),
        Index("ix_heldout_member_use_project_digest", "project_id", "domain", "field", "digest"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    domain: Mapped[str] = mapped_column(String(16))
    field: Mapped[str] = mapped_column(String(128))
    digest: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    # Provenance only: "ui" is caller-reported; "mcp" and "scheduler" are set by the server.
    channel: Mapped[str] = mapped_column(String(16))
    # Run ids are references only: deleting a run must not erase specimen history.
    first_run_id: Mapped[int] = mapped_column(Integer)
    last_run_id: Mapped[int] = mapped_column(Integer)
    # Run id plus execution time: SQLite can reuse a deleted run's id.
    last_run_key: Mapped[str] = mapped_column(String(64))
    run_count: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
