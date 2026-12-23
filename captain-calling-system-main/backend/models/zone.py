"""Database model for restaurant dining zones claimed by captains (FCFS)."""

from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    captain_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    captain: Mapped["User | None"] = relationship(foreign_keys=[captain_id])
    tables: Mapped[list["RestaurantTable"]] = relationship(back_populates="zone")

    def __repr__(self) -> str:
        return f"<Zone id={self.id} name={self.name!r} captain_id={self.captain_id}>"
