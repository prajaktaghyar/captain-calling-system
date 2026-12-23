"""Restaurant table lookup and Admin CRUD routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import RestaurantTable, User, WaiterRequest, Zone
from backend.schemas.waiter_request import TableResponse
from backend.schemas.zone import (
    BulkAssignZoneRequest,
    BulkTablesCreateRequest,
    TableCreateRequest,
    TableUpdateRequest,
)
from backend.services.auth_service import get_current_user, require_roles
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/tables", tags=["Tables"])

ZONE_WS_ROLES = {"admin", "captain", "waiter"}


def _validate_zone(db: Session, zone_id: int | None) -> None:
    if zone_id is None:
        return
    zone = db.execute(
        select(Zone).where(Zone.id == zone_id, Zone.is_active.is_(True))
    ).scalar_one_or_none()
    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone #{zone_id} not found.",
        )


@router.get("", response_model=list[TableResponse])
def list_tables(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RestaurantTable]:
    """Return all active restaurant tables ordered by table number."""
    stmt = (
        select(RestaurantTable)
        .where(RestaurantTable.is_active.is_(True))
        .order_by(RestaurantTable.table_number.asc())
    )
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=TableResponse, status_code=status.HTTP_201_CREATED)
async def create_table(
    payload: TableCreateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> RestaurantTable:
    """Create a new table and optionally assign it to a zone (Admin only)."""
    existing = db.execute(
        select(RestaurantTable).where(
            func.lower(RestaurantTable.table_number) == payload.table_number.lower()
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Table '{payload.table_number}' already exists.",
        )

    _validate_zone(db, payload.zone_id)

    table = RestaurantTable(
        table_number=payload.table_number,
        capacity=payload.capacity,
        zone_id=payload.zone_id,
        status="available",
        is_active=True,
    )
    db.add(table)
    db.commit()
    db.refresh(table)
    await ws_manager.broadcast({"event": "zone_updated", "action": "table_created"}, roles=ZONE_WS_ROLES)
    return table


@router.post("/bulk", response_model=list[TableResponse], status_code=status.HTTP_201_CREATED)
async def create_tables_bulk(
    payload: BulkTablesCreateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[RestaurantTable]:
    """Quickly create multiple sequentially numbered tables (e.g. T1..T10)."""
    existing_numbers = {
        row.lower()
        for row in db.execute(select(RestaurantTable.table_number)).scalars().all()
    }

    created: list[RestaurantTable] = []
    next_num = 1
    while len(created) < payload.count:
        candidate = f"{payload.prefix}{next_num}"
        next_num += 1
        if candidate.lower() in existing_numbers:
            continue
        table = RestaurantTable(
            table_number=candidate,
            capacity=payload.capacity,
            zone_id=None,
            status="available",
            is_active=True,
        )
        db.add(table)
        existing_numbers.add(candidate.lower())
        created.append(table)

    db.commit()
    for t in created:
        db.refresh(t)

    await ws_manager.broadcast({"event": "zone_updated", "action": "tables_created"}, roles=ZONE_WS_ROLES)
    return created


@router.post("/bulk-assign", response_model=list[TableResponse])
async def bulk_assign_zone(
    payload: BulkAssignZoneRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[RestaurantTable]:
    """Assign all selected tables to a single zone (or unassign them) in one step."""
    _validate_zone(db, payload.zone_id)

    tables = list(
        db.execute(
            select(RestaurantTable).where(RestaurantTable.id.in_(payload.table_ids))
        )
        .scalars()
        .all()
    )
    if not tables:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching tables found.",
        )

    for table in tables:
        table.zone_id = payload.zone_id

    db.commit()
    for table in tables:
        db.refresh(table)

    await ws_manager.broadcast({"event": "zone_updated", "action": "tables_assigned"}, roles=ZONE_WS_ROLES)
    return tables


@router.patch("/{table_id}", response_model=TableResponse)
async def update_table(
    table_id: int,
    payload: TableUpdateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> RestaurantTable:
    """Rename a table, change capacity, or move it to another zone (Admin only)."""
    table = db.execute(
        select(RestaurantTable).where(RestaurantTable.id == table_id)
    ).scalar_one_or_none()
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Table #{table_id} not found.",
        )

    data = payload.model_dump(exclude_unset=True)
    if "table_number" in data and data["table_number"] is not None:
        dup = db.execute(
            select(RestaurantTable).where(
                func.lower(RestaurantTable.table_number) == data["table_number"].lower(),
                RestaurantTable.id != table_id,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Table '{data['table_number']}' already exists.",
            )
        table.table_number = data["table_number"]

    if "capacity" in data and data["capacity"] is not None:
        table.capacity = data["capacity"]

    if "zone_id" in data:
        _validate_zone(db, data["zone_id"])
        table.zone_id = data["zone_id"]

    db.commit()
    db.refresh(table)
    await ws_manager.broadcast({"event": "zone_updated", "action": "table_updated"}, roles=ZONE_WS_ROLES)
    return table


@router.delete("/{table_id}")
async def delete_table(
    table_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Delete a table and its historical requests (Admin only)."""
    table = db.execute(
        select(RestaurantTable).where(RestaurantTable.id == table_id)
    ).scalar_one_or_none()
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Table #{table_id} not found.",
        )

    table_number = table.table_number
    db.execute(delete(WaiterRequest).where(WaiterRequest.table_id == table_id))
    db.delete(table)
    db.commit()
    await ws_manager.broadcast({"event": "zone_updated", "action": "table_deleted"}, roles=ZONE_WS_ROLES)
    return {"status": "deleted", "table_id": table_id, "table_number": table_number}
