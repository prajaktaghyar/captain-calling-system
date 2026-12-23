"""Database models for authorized Wi-Fi settings and one-time smartphone pairing."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class NetworkSetting(Base):
    """Singleton row (id=1) storing authorized network rules configured by Admin."""

    __tablename__ = "network_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    network_name: Mapped[str] = mapped_column(String(120), default="Restaurant Wi-Fi", nullable=False)
    # Comma-separated IP/CIDR entries, e.g. "10.86.105.0/24,192.168.1.0/24,127.0.0.1"
    allowed_subnets: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    require_authorized_network: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    require_authorized_device: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    request_retention_days: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    stats_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    restaurant_name: Mapped[str] = mapped_column(String(120), default="Waiter Calling System", nullable=False)
    auto_release_zone_on_logout: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    escalation_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    auto_release_break_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class AuthorizedDevice(Base):
    """A smartphone permanently authorized once by the Admin."""

    __tablename__ = "authorized_devices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    device_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Store only SHA-256 hash of the random device token, never the raw token.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    authorized_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    authorized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PairingCode(Base):
    """Short-lived one-time code used to authorize a new smartphone."""

    __tablename__ = "pairing_codes"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
    device_name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
