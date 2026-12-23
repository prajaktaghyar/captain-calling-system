"""Authentication and role-based user management routes."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import Role, User, Zone
from backend.schemas.auth import (
    AvailabilityUpdate,
    DeleteUserRequest,
    LoginRequest,
    ResetPasswordRequest,
    RetentionUpdate,
    RoleResponse,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
    WorkHoursSummaryResponse,
)
from backend.services.access_service import (
    close_break_sessions,
    close_work_sessions,
    enforce_waiter_access,
    get_or_create_network_settings,
    get_work_hours_summary,
    start_break_session,
    start_work_session,
)
from backend.services.auth_service import (
    authenticate_user,
    create_user,
    delete_user_with_password,
    get_current_user,
    require_roles,
    reset_user_password,
    update_user,
)
from backend.services.security import create_access_token
from backend.services.waiter_request_service import list_active_waiters
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _build_token_response(user: User) -> TokenResponse:
    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role_name=user.role.name,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate a staff member, enforce waiter network/device rules, and start a work session."""
    user = authenticate_user(db, payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    client_ip = request.client.host if request.client else None
    enforce_waiter_access(db, user, client_ip, x_device_token)
    user.is_available = True
    db.flush()
    start_work_session(db, user)
    # Reload role relation cleanly after commit.
    user = authenticate_user(db, payload.username, payload.password) or user
    return _build_token_response(user)


@router.post("/logout")
async def logout(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Close the active work session and optionally release claimed zones."""
    closed_seconds = close_work_sessions(db, current_user)
    released_zones = 0

    settings = get_or_create_network_settings(db)
    if settings.auto_release_zone_on_logout:
        result = db.execute(
            update(Zone)
            .where(Zone.captain_id == current_user.id)
            .values(captain_id=None, claimed_at=None)
        )
        released_zones = int(result.rowcount or 0)
        if released_zones > 0:
            db.commit()
            await ws_manager.broadcast(
                {"event": "zone_updated", "action": "auto_released"},
                roles={"admin", "captain", "waiter"},
            )

    return {
        "status": "logged_out",
        "closed_duration_seconds": closed_seconds,
        "released_zones": released_zones,
    }


@router.get("/me/work-hours", response_model=WorkHoursSummaryResponse)
def read_my_work_hours(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Return active shift elapsed time, today's total seconds, and recent shift history."""
    return get_work_hours_summary(db, current_user)


@router.patch("/me/retention", response_model=UserResponse)
def update_my_retention(
    payload: RetentionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Update how many days completed requests remain visible in this waiter's history."""
    current_user.history_retention_days = payload.history_retention_days
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/token", response_model=TokenResponse)
def login_for_swagger(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """OAuth2 form-based login used by Swagger UI's 'Authorize' button."""
    user = authenticate_user(db, form_data.username, form_data.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _build_token_response(user)


@router.get("/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    """Return the currently authenticated user's profile and role."""
    return current_user


@router.get("/roles", response_model=list[RoleResponse])
def list_roles(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Role]:
    """Return all staff roles (requires any authenticated user)."""
    return list(db.execute(select(Role).order_by(Role.name)).scalars().all())


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_staff_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> User:
    """Create a new staff account (Admin role required)."""
    return create_user(db, payload)


@router.get("/users", response_model=list[UserResponse])
def list_staff_users(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[User]:
    """List all registered staff accounts (Admin role required)."""
    stmt = select(User).options(joinedload(User.role)).order_by(User.id)
    return list(db.execute(stmt).scalars().all())


@router.patch("/users/{user_id}", response_model=UserResponse)
def edit_staff_user(
    user_id: int,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> User:
    """Update a staff member's full name and role (Admin role required)."""
    return update_user(db, user_id, payload, admin_user)


@router.post("/users/{user_id}/delete")
def remove_staff_user(
    user_id: int,
    payload: DeleteUserRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Delete a staff member after verifying the admin's password."""
    return delete_user_with_password(db, user_id, payload.admin_password, admin_user)


@router.post("/users/{user_id}/reset-password")
def admin_reset_staff_password(
    user_id: int,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Reset a staff member's password after verifying the admin's password."""
    return reset_user_password(
        db,
        user_id,
        payload.admin_password,
        payload.new_password,
        admin_user,
    )


@router.get("/waiters", response_model=list[UserResponse])
def list_waiters(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain")),
) -> list[User]:
    """List active waiters and captains with their availability status."""
    return list_active_waiters(db)


@router.patch("/me/availability", response_model=UserResponse)
async def update_my_availability(
    payload: AvailabilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Toggle online/offline (break) status, track break duration, and broadcast to managers."""
    current_user.is_available = payload.is_available
    db.commit()
    db.refresh(current_user)

    if payload.is_available:
        close_break_sessions(db, current_user)
    else:
        start_break_session(db, current_user)

    db.refresh(current_user)
    await ws_manager.broadcast(
        {
            "event": "availability_updated",
            "user": UserResponse.model_validate(current_user).model_dump(mode="json"),
        },
        roles={"admin", "captain"},
    )
    return current_user
