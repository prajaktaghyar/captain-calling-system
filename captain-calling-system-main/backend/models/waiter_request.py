"""Database model for waiter / customer table assistance requests."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class WaiterRequest(Base):
    __tablename__ = "waiter_requests"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("restaurant_tables.id"), nullable=False)
    assigned_waiter_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # e.g., call_waiter, water, bill, cleaning, assistance
    request_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # Allowed values: pending, accepted, completed, cancelled
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    table: Mapped["RestaurantTable"] = relationship(back_populates="waiter_requests")
    assigned_waiter: Mapped["User | None"] = relationship(back_populates="assigned_requests")

    def __repr__(self) -> str:
        return f"<WaiterRequest id={self.id} type={self.request_type!r} status={self.status!r}>"
