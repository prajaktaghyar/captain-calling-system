"""Database model for physical ESP32 table-calling button devices."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TableDevice(Base):
    """Stores each physical ESP32 board identified by its unique hardware ID (MAC address)."""

    __tablename__ = "table_devices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    device_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    table_id: Mapped[int | None] = mapped_column(
        ForeignKey("restaurant_tables.id", ondelete="SET NULL"),
        nullable=True,
    )
    firmware_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_button_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_button_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )

    table: Mapped["RestaurantTable | None"] = relationship()

    def __repr__(self) -> str:
        return f"<TableDevice id={self.id} uid={self.device_uid!r} table_id={self.table_id}>"
