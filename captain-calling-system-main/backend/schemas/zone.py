"""Pydantic schemas for dining zones and table management."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ZoneCaptainSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    is_available: bool


class ZoneTableSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    table_number: str
    capacity: int
    status: str


class ZoneCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class ZoneUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class ZoneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    captain_id: int | None = None
    captain: ZoneCaptainSummary | None = None
    claimed_at: datetime | None = None
    is_active: bool
    tables: list[ZoneTableSummary] = []


class TableCreateRequest(BaseModel):
    table_number: str = Field(..., min_length=1, max_length=20)
    capacity: int = Field(default=4, ge=1, le=30)
    zone_id: int | None = Field(default=None, gt=0)

    @field_validator("table_number")
    @classmethod
    def strip_table_number(cls, value: str) -> str:
        return value.strip().upper()


class TableUpdateRequest(BaseModel):
    table_number: str | None = Field(default=None, min_length=1, max_length=20)
    capacity: int | None = Field(default=None, ge=1, le=30)
    zone_id: int | None = None

    @field_validator("table_number")
    @classmethod
    def strip_optional_table_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip().upper()


class BulkTablesCreateRequest(BaseModel):
    count: int = Field(..., ge=1, le=100)
    capacity: int = Field(default=4, ge=1, le=30)
    prefix: str = Field(default="T", min_length=1, max_length=10)

    @field_validator("prefix")
    @classmethod
    def strip_prefix(cls, value: str) -> str:
        return value.strip().upper()


class BulkAssignZoneRequest(BaseModel):
    table_ids: list[int] = Field(..., min_length=1)
    zone_id: int | None = None
