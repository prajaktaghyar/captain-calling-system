"""Pydantic schemas for authentication, roles, and staff user accounts."""

from datetime import datetime
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        return value.strip()


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    email: str | None = None
    is_active: bool
    is_available: bool
    history_retention_days: int = 15
    role: RoleResponse
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role_name: str = Field(..., min_length=2, max_length=50)

    @field_validator("username", "full_name", "role_name")
    @classmethod
    def normalize_strings(cls, value: str) -> str:
        return value.strip()

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        # Allow local-network domains like @restaurant.local in offline setups.
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Enter a valid email address (e.g., name@restaurant.local).")
        return cleaned

    @field_validator("role_name")
    @classmethod
    def lowercase_role(cls, value: str) -> str:
        return value.lower()


class UserUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    role_name: str = Field(..., min_length=2, max_length=50)

    @field_validator("full_name", "role_name")
    @classmethod
    def normalize_update_strings(cls, value: str) -> str:
        return value.strip()

    @field_validator("role_name")
    @classmethod
    def lowercase_update_role(cls, value: str) -> str:
        return value.lower()


class DeleteUserRequest(BaseModel):
    admin_password: str = Field(..., min_length=1, max_length=128)


class ResetPasswordRequest(BaseModel):
    admin_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AvailabilityUpdate(BaseModel):
    is_available: bool


class RetentionUpdate(BaseModel):
    history_retention_days: int = Field(..., ge=1, le=365)


class WorkSessionResponse(BaseModel):
    id: int
    login_at: datetime
    logout_at: datetime | None = None
    duration_seconds: int
    is_active: bool


class BreakSessionResponse(BaseModel):
    id: int
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int
    is_active: bool


class WorkHoursSummaryResponse(BaseModel):
    active_login_at: datetime | None = None
    active_elapsed_seconds: int
    today_total_seconds: int
    today_break_seconds: int = 0
    today_active_seconds: int = 0
    active_break_started_at: datetime | None = None
    active_break_elapsed_seconds: int = 0
    break_count_today: int = 0
    recent_sessions: list[WorkSessionResponse]
    recent_breaks: list[BreakSessionResponse] = []
