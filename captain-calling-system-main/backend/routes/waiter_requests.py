"""Routes for creating, assigning, accepting, completing, and cancelling waiter requests."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas.waiter_request import (
    WaiterRequestAssign,
    WaiterRequestCreate,
    WaiterRequestResponse,
)
from backend.services.auth_service import require_roles
from backend.services.waiter_request_service import (
    accept_waiter_request,
    assign_waiter_request,
    cancel_waiter_request,
    complete_waiter_request,
    create_waiter_request,
    list_waiter_requests,
)
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/waiter-requests", tags=["Waiter Requests"])

ALLOWED_STATUS_FILTERS = {"pending", "accepted", "completed", "cancelled"}
REQUEST_WS_ROLES = {"admin", "captain", "waiter"}


async def _broadcast_request_event(
    action: str,
    req,
    extra_user_ids: set[int] | None = None,
) -> None:
    payload = WaiterRequestResponse.model_validate(req).model_dump(mode="json")
    message = {
        "event": "waiter_request_updated",
        "action": action,
        "request": payload,
    }
    if req.assigned_waiter_id is not None:
        target_users = {req.assigned_waiter_id}
        if extra_user_ids:
            target_users.update(extra_user_ids)
        # Strict zone/assignee targeting: notify ONLY Admin and the assigned captain(s).
        await ws_manager.broadcast(message, roles={"admin"}, user_ids=target_users)
    else:
        await ws_manager.broadcast(message, roles=REQUEST_WS_ROLES)


@router.get("", response_model=list[WaiterRequestResponse])
def get_waiter_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain", "waiter")),
):
    """List waiter requests (scoped by role)."""
    if status_filter is not None and status_filter.strip().lower() not in ALLOWED_STATUS_FILTERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid status filter. Use: pending, accepted, completed, or cancelled.",
        )
    return list_waiter_requests(db, current_user, status_filter=status_filter)


@router.post(
    "",
    response_model=WaiterRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_waiter_request(
    payload: WaiterRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain", "waiter")),
):
    """Create a new customer request for a table and notify connected dashboards."""
    req = create_waiter_request(db, payload)
    await _broadcast_request_event("created", req)
    return req


@router.patch("/{request_id}/assign", response_model=WaiterRequestResponse)
async def assign_request(
    request_id: int,
    payload: WaiterRequestAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain")),
):
    """Assign a waiter request to a specific waiter or captain."""
    from backend.services.waiter_request_service import _get_request_or_404
    previous = _get_request_or_404(db, request_id)
    prev_user_id = previous.assigned_waiter_id
    req = assign_waiter_request(db, request_id, payload.waiter_id)
    extra = {prev_user_id} if prev_user_id is not None else None
    await _broadcast_request_event("assigned", req, extra_user_ids=extra)
    return req


@router.patch("/{request_id}/accept", response_model=WaiterRequestResponse)
async def accept_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain", "waiter")),
):
    """Accept a pending waiter request."""
    req = accept_waiter_request(db, request_id, current_user)
    await _broadcast_request_event("accepted", req)
    return req


@router.patch("/{request_id}/complete", response_model=WaiterRequestResponse)
async def complete_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain", "waiter")),
):
    """Mark an accepted waiter request as completed."""
    req = complete_waiter_request(db, request_id, current_user)
    await _broadcast_request_event("completed", req)
    return req


@router.patch("/{request_id}/cancel", response_model=WaiterRequestResponse)
async def cancel_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain")),
):
    """Cancel a pending or accepted waiter request."""
    req = cancel_waiter_request(db, request_id)
    await _broadcast_request_event("cancelled", req)
    return req
