"""Pydantic schemas for physical ESP32 table-calling devices."""

from datetime import datetime
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.waiter_request import ALLOWED_REQUEST_TYPES


def _clean_uid(value: str) -> str:
    cleaned = value.strip().upper()
    if not cleaned:
        raise ValueError("device_uid must not be empty.")
    return cleaned


class DeviceCallRequest(BaseModel):
    # New plug-and-play mode sends device_uid (ESP32 MAC address).
    # Legacy v1 mode sends table_number directly. At least one is required.
    device_uid: str | None = Field(default=None, max_length=64)
    table_number: str | None = Field(default=None, max_length=20)
    request_type: str = Field(..., min_length=2, max_length=50)

    @field_validator("device_uid")
    @classmethod
    def normalize_device_uid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_uid(value)

    @field_validator("table_number")
    @classmethod
    def normalize_table_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("table_number must not be empty.")
        return cleaned

    @field_validator("request_type")
    @classmethod
    def validate_request_type(cls, value: str) -> str:
        normalized = value.strip().lower().replace(" ", "_")
        if normalized not in ALLOWED_REQUEST_TYPES:
            allowed = ", ".join(sorted(ALLOWED_REQUEST_TYPES))
            raise ValueError(f"Invalid request_type '{value}'. Allowed: {allowed}.")
        return normalized

    @model_validator(mode="after")
    def require_identifier(self):
        if not self.device_uid and not self.table_number:
            raise ValueError("Provide either device_uid or table_number.")
        return self


class DeviceHeartbeatRequest(BaseModel):
    device_uid: str = Field(..., min_length=2, max_length=64)
    firmware_version: str | None = Field(default=None, max_length=32)

    @field_validator("device_uid")
    @classmethod
    def normalize_uid(cls, value: str) -> str:
        return _clean_uid(value)


class DeviceHeartbeatResponse(BaseModel):
    device_uid: str
    assigned: bool
    table_number: str | None = None
    has_active_request: bool = False
    latest_status: str = "idle"
    latest_request_id: int | None = None
    latest_request_type: str | None = None


class DeviceStatusResponse(BaseModel):
    table_number: str | None = None
    has_active_request: bool
    latest_request_id: int | None = None
    latest_request_type: str | None = None
    latest_status: str = "idle"
    updated_at: datetime | None = None


class TableDeviceCreateRequest(BaseModel):
    device_uid: str = Field(..., min_length=2, max_length=64)
    label: str | None = Field(default=None, max_length=100)
    table_id: int | None = None

    @field_validator("device_uid")
    @classmethod
    def normalize_uid(cls, value: str) -> str:
        return _clean_uid(value)

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TableDeviceUpdateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    table_id: int | None = None

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TableDeviceResponse(BaseModel):
    id: int
    device_uid: str
    label: str | None = None
    table_id: int | None = None
    table_number: str | None = None
    zone_name: str | None = None
    firmware_version: str | None = None
    is_online: bool = False
    last_seen_at: datetime | None = None
    last_button_at: datetime | None = None
    last_button_type: str | None = None
    created_at: datetime
