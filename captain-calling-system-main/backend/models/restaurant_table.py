"""Database model for restaurant dining tables."""

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class RestaurantTable(Base):
    __tablename__ = "restaurant_tables"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    table_number: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    # Allowed values: available, occupied, reserved
    status: Mapped[str] = mapped_column(String(20), default="available", nullable=False)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    zone: Mapped["Zone | None"] = relationship(back_populates="tables")
    waiter_requests: Mapped[list["WaiterRequest"]] = relationship(back_populates="table")

    def __repr__(self) -> str:
        return f"<RestaurantTable id={self.id} table_number={self.table_number!r} status={self.status!r}>"
