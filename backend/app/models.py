"""ORM models. Phase 0 holds only the system state row; domain tables arrive in phase 1."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SystemState(Base):
    """Single-row table holding the replay clock and the global ingest status."""

    __tablename__ = "system_state"
    __table_args__ = (CheckConstraint("id = 1", name="system_state_single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    global_ingest_status: Mapped[str] = mapped_column(String(16), default="ok")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
