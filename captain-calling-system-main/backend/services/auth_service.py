"""Authentication, user management, and role-based access control (RBAC)."""

from collections.abc import Callable
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import (
    AuthorizedDevice,
    BreakSession,
    PairingCode,
    Role,
    User,
    WaiterRequest,
    WorkSession,
    Zone,
)
from backend.schemas.auth import UserCreateRequest, UserUpdateRequest
from backend.services.security import decode_access_token, hash_password, verify_password

# Tells FastAPI where Swagger UI's "Authorize" button should send login requests.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")


def get_user_by_username(db: Session, username: str) -> User | None:
    stmt = (
        select(User)
        .options(joinedload(User.role))
        .where(User.username == username)
    )
    return db.execute(stmt).scalar_one_or_none()


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    """Return the User if credentials are valid and the account is active."""
    user = get_user_by_username(db, username)
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_user(db: Session, payload: UserCreateRequest) -> User:
    """Create a new staff user with a hashed password and validated role."""
    existing_username = db.execute(
        select(User).where(User.username == payload.username)
    ).scalar_one_or_none()
    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' is already taken.",
        )

    if payload.email:
        existing_email = db.execute(
            select(User).where(User.email == payload.email)
        ).scalar_one_or_none()
        if existing_email:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Email '{payload.email}' is already registered.",
            )

    role = db.execute(
        select(Role).where(Role.name == payload.role_name)
    ).scalar_one_or_none()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role '{payload.role_name}'.",
        )

    new_user = User(
        username=payload.username,
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
        is_available=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    # Reload with role relationship populated for the response schema.
    return get_user_by_username(db, new_user.username)  # type: ignore[return-value]


def update_user(
    db: Session,
    user_id: int,
    payload: UserUpdateRequest,
    admin_user: User,
) -> User:
    """Update a staff member's full name and/or role."""
    stmt = select(User).options(joinedload(User.role)).where(User.id == user_id)
    target_user = db.execute(stmt).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Staff member #{user_id} not found.",
        )

    role = db.execute(select(Role).where(Role.name == payload.role_name)).scalar_one_or_none()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role '{payload.role_name}'.",
        )

    if target_user.id == admin_user.id and role.name != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove the 'admin' role from your own account.",
        )

    target_user.full_name = payload.full_name
    target_user.role_id = role.id
    db.commit()
    db.refresh(target_user)
    return get_user_by_username(db, target_user.username)  # type: ignore[return-value]


def delete_user_with_password(
    db: Session,
    user_id: int,
    admin_password: str,
    admin_user: User,
) -> dict:
    """Verify the admin's password and permanently delete a staff member."""
    if not verify_password(admin_password, admin_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect admin password. Deletion cancelled.",
        )

    if user_id == admin_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own admin account.",
        )

    target_user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Staff member #{user_id} not found.",
        )

    deleted_username = target_user.username

    # Detach historical records so past waiter-call stats remain intact.
    db.execute(
        update(WaiterRequest)
        .where(WaiterRequest.assigned_waiter_id == user_id)
        .values(assigned_waiter_id=None)
    )
    db.execute(
        update(AuthorizedDevice)
        .where(AuthorizedDevice.authorized_by_id == user_id)
        .values(authorized_by_id=None)
    )
    db.execute(
        update(PairingCode)
        .where(PairingCode.created_by_id == user_id)
        .values(created_by_id=None)
    )
    db.execute(
        update(Zone)
        .where(Zone.captain_id == user_id)
        .values(captain_id=None, claimed_at=None)
    )
    db.execute(delete(WorkSession).where(WorkSession.user_id == user_id))
    db.execute(delete(BreakSession).where(BreakSession.user_id == user_id))

    db.delete(target_user)
    db.commit()
    return {"status": "deleted", "user_id": user_id, "username": deleted_username}


def reset_user_password(
    db: Session,
    user_id: int,
    admin_password: str,
    new_password: str,
    admin_user: User,
) -> dict:
    """Verify the admin's password and reset a staff member's password."""
    if not verify_password(admin_password, admin_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect admin password. Password was not changed.",
        )

    target_user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Staff member #{user_id} not found.",
        )

    target_user.password_hash = hash_password(new_password)
    db.commit()
    return {"status": "password_reset", "user_id": user_id, "username": target_user.username}


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency that extracts and verifies the logged-in user from the JWT."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    user_id_str = payload.get("sub")
    if not user_id_str or not str(user_id_str).isdigit():
        raise credentials_exception

    stmt = (
        select(User)
        .options(joinedload(User.role))
        .where(User.id == int(user_id_str))
    )
    user = db.execute(stmt).scalar_one_or_none()
    if user is None or not user.is_active:
        raise credentials_exception

    return user


def require_roles(*allowed_roles: str) -> Callable:
    """Dependency factory that restricts an endpoint to users with specific roles.

    Example:
        @router.get("/admin-only")
        def endpoint(user: User = Depends(require_roles("admin"))):
            ...
    """
    normalized = {role.lower() for role in allowed_roles}

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.name.lower() not in normalized:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return current_user

    return role_checker
