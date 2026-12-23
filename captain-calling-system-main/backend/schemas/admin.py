"""Pydantic schemas for Admin Dashboard waiter-calling statistics."""

from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class AdminStatsResponse(BaseModel):
    total_requests: int
    pending_requests: int
    accepted_requests: int
    completed_requests: int
    cancelled_requests: int
    total_staff: int
    available_waiters: int
    total_tables: int
    stats_reset_at: datetime | None = None


class RequestRetentionUpdate(BaseModel):
    request_retention_days: int = Field(..., ge=1, le=365)


class RequestRetentionResponse(BaseModel):
    request_retention_days: int
    deleted_count: int = 0


class AppSettingsResponse(BaseModel):
    restaurant_name: str
    auto_release_zone_on_logout: bool
    escalation_seconds: int = 60
    auto_release_break_minutes: int = 15


class AppSettingsUpdate(BaseModel):
    restaurant_name: str = Field(..., min_length=1, max_length=120)
    auto_release_zone_on_logout: bool = True
    escalation_seconds: int = Field(default=60, ge=0, le=3600)
    auto_release_break_minutes: int = Field(default=15, ge=0, le=240)

    @field_validator("restaurant_name")
    @classmethod
    def strip_restaurant_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Restaurant name must not be empty.")
        return cleaned
