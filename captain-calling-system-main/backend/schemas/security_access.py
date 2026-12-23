"""Pydantic schemas for authorized network settings and smartphone pairing."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class NetworkSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    network_name: str
    allowed_subnets: str
    require_authorized_network: bool
    require_authorized_device: bool
    client_ip: str | None = None
    updated_at: datetime


class NetworkSettingsUpdate(BaseModel):
    network_name: str = Field(..., min_length=1, max_length=120)
    allowed_subnets: str = Field(default="", max_length=500)
    require_authorized_network: bool = False
    require_authorized_device: bool = False

    @field_validator("network_name", "allowed_subnets")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class PairingCodeCreate(BaseModel):
    device_name: str = Field(..., min_length=2, max_length=120)
    expires_minutes: int = Field(default=15, ge=1, le=120)

    @field_validator("device_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class PairingCodeResponse(BaseModel):
    code: str
    device_name: str
    expires_at: datetime


class PairDeviceRequest(BaseModel):
    code: str = Field(..., min_length=4, max_length=16)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()


class PairDeviceResponse(BaseModel):
    device_id: int
    device_name: str
    device_token: str
    authorized_at: datetime


class AuthorizedDeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_name: str
    is_active: bool
    authorized_at: datetime
    last_seen_at: datetime | None = None


class DeviceCheckResponse(BaseModel):
    authorized: bool
    device_name: str | None = None
    require_authorized_device: bool
    require_authorized_network: bool
    network_allowed: bool
    network_name: str
    client_ip: str | None = None
