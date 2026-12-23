"""Zone management and atomic First-Come, First-Served (FCFS) captain claiming routes."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import RestaurantTable, User, Zone
from backend.schemas.zone import ZoneCreateRequest, ZoneResponse, ZoneUpdateRequest
from backend.services.auth_service import get_current_user, require_roles
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/zones", tags=["Zones"])

ZONE_WS_ROLES = {"admin", "captain", "waiter"}


def _get_zone_with_relations(db: Session, zone_id: int) -> Zone | None:
    stmt = (
        select(Zone)
        .options(joinedload(Zone.captain), joinedload(Zone.tables))
        .where(Zone.id == zone_id, Zone.is_active.is_(True))
    )
    zone = db.execute(stmt).unique().scalar_one_or_none()
    if zone is not None:
        zone.tables = sorted(
            [t for t in zone.tables if t.is_active],
            key=lambda t: t.table_number.lower(),
        )
    return zone


async def _broadcast_zone_update(action: str, zone: Zone | None = None) -> None:
    payload: dict = {"event": "zone_updated", "action": action}
    if zone is not None:
        payload["zone"] = ZoneResponse.model_validate(zone).model_dump(mode="json")
    await ws_manager.broadcast(payload, roles=ZONE_WS_ROLES)


@router.get("", response_model=list[ZoneResponse])
def list_zones(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Zone]:
    """List all active dining zones with their attending captain and tables."""
    stmt = (
        select(Zone)
        .options(joinedload(Zone.captain), joinedload(Zone.tables))
        .where(Zone.is_active.is_(True))
        .order_by(Zone.id.asc())
    )
    zones = list(db.execute(stmt).unique().scalars().all())
    for zone in zones:
        zone.tables = sorted(
            [t for t in zone.tables if t.is_active],
            key=lambda t: t.table_number.lower(),
        )
    return zones


@router.post("", response_model=ZoneResponse, status_code=status.HTTP_201_CREATED)
async def create_zone(
    payload: ZoneCreateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> Zone:
    """Create a new dining zone (Admin only)."""
    existing = db.execute(
        select(Zone).where(func.lower(Zone.name) == payload.name.lower())
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Zone '{payload.name}' already exists.",
        )

    zone = Zone(name=payload.name, is_active=True)
    db.add(zone)
    db.commit()
    loaded = _get_zone_with_relations(db, zone.id)
    await _broadcast_zone_update("created", loaded)
    return loaded  # type: ignore[return-value]


@router.patch("/{zone_id}", response_model=ZoneResponse)
async def rename_zone(
    zone_id: int,
    payload: ZoneUpdateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> Zone:
    """Rename an existing zone (Admin only)."""
    zone = _get_zone_with_relations(db, zone_id)
    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone #{zone_id} not found.",
        )

    dup = db.execute(
        select(Zone).where(
            func.lower(Zone.name) == payload.name.lower(),
            Zone.id != zone_id,
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Zone '{payload.name}' already exists.",
        )

    zone.name = payload.name
    db.commit()
    loaded = _get_zone_with_relations(db, zone.id)
    await _broadcast_zone_update("updated", loaded)
    return loaded  # type: ignore[return-value]


@router.delete("/{zone_id}")
async def delete_zone(
    zone_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Delete a zone and detach its tables (Admin only)."""
    zone = db.execute(select(Zone).where(Zone.id == zone_id)).scalar_one_or_none()
    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone #{zone_id} not found.",
        )

    zone_name = zone.name
    db.execute(
        update(RestaurantTable)
        .where(RestaurantTable.zone_id == zone_id)
        .values(zone_id=None)
    )
    db.delete(zone)
    db.commit()
    await _broadcast_zone_update("deleted")
    return {"status": "deleted", "zone_id": zone_id, "name": zone_name}


@router.post("/{zone_id}/claim", response_model=ZoneResponse)
async def claim_zone(
    zone_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("captain", "waiter")),
) -> Zone:
    """Atomically claim a free zone on a First-Come, First-Served (FCFS) basis."""
    exists = db.execute(
        select(Zone).where(Zone.id == zone_id, Zone.is_active.is_(True))
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone #{zone_id} not found.",
        )

    # Atomic conditional UPDATE prevents race conditions if two captains tap Claim together.
    result = db.execute(
        update(Zone)
        .where(Zone.id == zone_id, Zone.captain_id.is_(None))
        .values(
            captain_id=current_user.id,
            claimed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    if result.rowcount == 0:
        current_zone = _get_zone_with_relations(db, zone_id)
        if current_zone and current_zone.captain_id == current_user.id:
            return current_zone
        owner = current_zone.captain.full_name if (current_zone and current_zone.captain) else "another captain"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{exists.name} is already claimed by {owner}. Please choose a free zone.",
        )

    loaded = _get_zone_with_relations(db, zone_id)
    await _broadcast_zone_update("claimed", loaded)
    return loaded  # type: ignore[return-value]


@router.post("/{zone_id}/release", response_model=ZoneResponse)
async def release_zone(
    zone_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "captain", "waiter")),
) -> Zone:
    """Release a claimed zone so another captain can take it."""
    zone = _get_zone_with_relations(db, zone_id)
    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone #{zone_id} not found.",
        )

    if zone.captain_id is None:
        return zone

    if zone.captain_id != current_user.id and current_user.role.name != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the captain attending this zone or an admin can release it.",
        )

    zone.captain_id = None
    zone.claimed_at = None
    db.commit()
    loaded = _get_zone_with_relations(db, zone_id)
    await _broadcast_zone_update("released", loaded)
    return loaded  # type: ignore[return-value]
