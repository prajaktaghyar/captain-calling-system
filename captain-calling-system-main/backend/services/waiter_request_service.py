"""Business logic for managing waiter / customer table assistance requests."""

from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.models import RestaurantTable, Role, User, WaiterRequest, Zone
from backend.schemas.waiter_request import WaiterRequestCreate
from backend.services.access_service import get_or_create_network_settings


def _get_request_or_404(db: Session, request_id: int) -> WaiterRequest:
    stmt = (
        select(WaiterRequest)
        .options(
            joinedload(WaiterRequest.table),
            joinedload(WaiterRequest.assigned_waiter),
        )
        .where(WaiterRequest.id == request_id)
    )
    req = db.execute(stmt).scalar_one_or_none()
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Waiter request #{request_id} not found.",
        )
    return req


def _validate_waiter_user(db: Session, waiter_id: int) -> User:
    stmt = (
        select(User)
        .options(joinedload(User.role))
        .where(User.id == waiter_id)
    )
    waiter = db.execute(stmt).scalar_one_or_none()
    if waiter is None or not waiter.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active staff member #{waiter_id} not found.",
        )
    if waiter.role.name not in {"waiter", "captain"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Requests can only be assigned to users with role 'waiter' or 'captain'.",
        )
    return waiter


def create_waiter_request(db: Session, payload: WaiterRequestCreate) -> WaiterRequest:
    """Create a new table assistance request."""
    table = db.execute(
        select(RestaurantTable).where(
            RestaurantTable.id == payload.table_id,
            RestaurantTable.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active table #{payload.table_id} not found.",
        )

    assigned_id = payload.assigned_waiter_id
    if assigned_id is not None:
        _validate_waiter_user(db, assigned_id)
    elif table.zone_id is not None:
        # Auto-assign to the captain who claimed this table's zone (if any).
        zone = db.execute(select(Zone).where(Zone.id == table.zone_id)).scalar_one_or_none()
        if zone is not None and zone.captain_id is not None:
            assigned_id = zone.captain_id

    req = WaiterRequest(
        table_id=payload.table_id,
        assigned_waiter_id=assigned_id,
        request_type=payload.request_type,
        status="pending",
        notes=payload.notes,
    )
    db.add(req)
    db.commit()
    return _get_request_or_404(db, req.id)


def purge_old_waiter_requests(db: Session) -> int:
    """Permanently delete completed/cancelled requests older than the configured retention days.

    Active requests ('pending' or 'accepted') are never auto-deleted.
    """
    settings = get_or_create_network_settings(db)
    retention_days = max(1, settings.request_retention_days or 15)
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

    result = db.execute(
        delete(WaiterRequest).where(
            WaiterRequest.status.in_(["completed", "cancelled"]),
            WaiterRequest.updated_at < cutoff,
        )
    )
    deleted_count = int(result.rowcount or 0)
    if deleted_count > 0:
        db.commit()
    return deleted_count


def list_waiter_requests(
    db: Session,
    current_user: User,
    status_filter: str | None = None,
) -> list[WaiterRequest]:
    """List waiter requests scoped by the logged-in user's role.

    - admin: see all requests.
    - captain / waiter: see requests assigned to them (including their claimed zone's calls)
      plus unassigned pending requests (e.g., unclaimed zone or escalated call).
    """
    purge_old_waiter_requests(db)

    stmt = (
        select(WaiterRequest)
        .options(
            joinedload(WaiterRequest.table),
            joinedload(WaiterRequest.assigned_waiter),
        )
        .order_by(WaiterRequest.created_at.desc(), WaiterRequest.id.desc())
    )

    if current_user.role.name in {"waiter", "captain"}:
        retention_days = max(1, current_user.history_retention_days or 15)
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        stmt = stmt.where(
            or_(
                WaiterRequest.assigned_waiter_id == current_user.id,
                (
                    WaiterRequest.assigned_waiter_id.is_(None)
                    & (WaiterRequest.status == "pending")
                ),
            )
        ).where(
            or_(
                WaiterRequest.status != "completed",
                WaiterRequest.updated_at >= cutoff,
            )
        )

    if status_filter:
        stmt = stmt.where(WaiterRequest.status == status_filter.strip().lower())

    return list(db.execute(stmt).scalars().all())


def assign_waiter_request(db: Session, request_id: int, waiter_id: int) -> WaiterRequest:
    """Assign a pending or accepted request to a specific waiter/captain."""
    req = _get_request_or_404(db, request_id)
    if req.status in {"completed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reassign a request that is already '{req.status}'.",
        )
    _validate_waiter_user(db, waiter_id)
    req.assigned_waiter_id = waiter_id
    db.commit()
    return _get_request_or_404(db, req.id)


def accept_waiter_request(db: Session, request_id: int, current_user: User) -> WaiterRequest:
    """Accept a pending request. Assigns it to the caller if unassigned."""
    req = _get_request_or_404(db, request_id)
    if req.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only 'pending' requests can be accepted (current status: '{req.status}').",
        )

    is_admin = current_user.role.name == "admin"
    if req.assigned_waiter_id is not None and req.assigned_waiter_id != current_user.id and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This request is assigned to another captain/waiter.",
        )

    if req.assigned_waiter_id is None:
        req.assigned_waiter_id = current_user.id

    req.status = "accepted"
    req.accepted_at = datetime.now(timezone.utc)
    db.commit()
    return _get_request_or_404(db, req.id)


def complete_waiter_request(db: Session, request_id: int, current_user: User) -> WaiterRequest:
    """Mark an accepted request as completed."""
    req = _get_request_or_404(db, request_id)
    if req.status != "accepted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only 'accepted' requests can be completed (current status: '{req.status}').",
        )

    is_admin = current_user.role.name == "admin"
    if req.assigned_waiter_id != current_user.id and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned captain/waiter or an admin can complete this request.",
        )

    req.status = "completed"
    db.commit()
    return _get_request_or_404(db, req.id)


def cancel_waiter_request(db: Session, request_id: int) -> WaiterRequest:
    """Cancel a pending or accepted request."""
    req = _get_request_or_404(db, request_id)
    if req.status in {"completed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel a request that is already '{req.status}'.",
        )

    req.status = "cancelled"
    db.commit()
    return _get_request_or_404(db, req.id)


def list_active_waiters(db: Session) -> list[User]:
    """Return active waiters and captains ordered by availability and name."""
    stmt = (
        select(User)
        .join(Role, User.role_id == Role.id)
        .options(joinedload(User.role))
        .where(
            User.is_active.is_(True),
            Role.name.in_(["waiter", "captain"]),
        )
        .order_by(User.is_available.desc(), User.full_name.asc())
    )
    return list(db.execute(stmt).scalars().all())
