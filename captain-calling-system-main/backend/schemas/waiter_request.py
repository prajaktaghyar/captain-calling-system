"""Pydantic schemas for restaurant tables and waiter requests."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_REQUEST_TYPES = {
    "call_waiter",
    "water",
    "bill",
    "menu",
    "cleaning",
    "assistance",
}

WaiterRequestStatus = Literal["pending", "accepted", "completed", "cancelled"]


class TableResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    table_number: str
    capacity: int
    status: str
    zone_id: int | None = None
    is_active: bool


class AssignedWaiterSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    is_available: bool


class WaiterRequestCreate(BaseModel):
    table_id: int = Field(..., gt=0)
    request_type: str = Field(..., min_length=2, max_length=50)
    assigned_waiter_id: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("request_type")
    @classmethod
    def validate_request_type(cls, value: str) -> str:
        normalized = value.strip().lower().replace(" ", "_")
        if normalized not in ALLOWED_REQUEST_TYPES:
            allowed = ", ".join(sorted(ALLOWED_REQUEST_TYPES))
            raise ValueError(f"Invalid request_type '{value}'. Allowed: {allowed}.")
        return normalized

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class WaiterRequestAssign(BaseModel):
    waiter_id: int = Field(..., gt=0)


class WaiterRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    table_id: int
    table: TableResponse
    assigned_waiter_id: int | None = None
    assigned_waiter: AssignedWaiterSummary | None = None
    request_type: str
    status: str
    notes: str | None = None
    escalated_at: datetime | None = None
    accepted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
