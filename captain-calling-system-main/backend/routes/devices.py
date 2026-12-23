"""API endpoints for physical ESP32 table-calling button devices.

Supports two modes:
  1. Plug-and-Play (recommended): ESP32 boards identify themselves by their unique
     hardware ID (MAC address, `device_uid`). New boards auto-appear in
     Admin -> Table Devices so the restaurant admin can assign them to T1, T2, ...
     without re-flashing firmware.
  2. Legacy v1 mode: ESP32 sends `table_number` directly.

Device endpoints authenticate using the `X-Device-Key` header matching
`DEVICE_API_KEY` from `.env`. Admin management endpoints require an Admin JWT.
"""

from datetime import datetime, timezone
import hmac
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.config import get_settings
from backend.database import get_db
from backend.models import RestaurantTable, TableDevice, User, WaiterRequest, Zone
from backend.schemas.device import (
    DeviceCallRequest,
    DeviceHeartbeatRequest,
    DeviceHeartbeatResponse,
    DeviceStatusResponse,
    TableDeviceCreateRequest,
    TableDeviceResponse,
    TableDeviceUpdateRequest,
)
from backend.schemas.waiter_request import WaiterRequestCreate, WaiterRequestResponse
from backend.services.access_service import _ensure_utc
from backend.services.auth_service import require_roles
from backend.services.waiter_request_service import create_waiter_request
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/devices", tags=["ESP32 Devices"])

REQUEST_WS_ROLES = {"admin", "captain", "waiter"}
ONLINE_WINDOW_SECONDS = 90


def verify_device_key(
    x_device_key: str | None = Header(default=None, alias="X-Device-Key"),
) -> None:
    """Validate the X-Device-Key header against DEVICE_API_KEY in .env."""
    configured_key = (get_settings().device_api_key or "").strip()
    if not configured_key or configured_key == "CHANGE_ME_TO_A_DEVICE_API_KEY":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="DEVICE_API_KEY is not configured in .env on the server.",
        )
    if not x_device_key or not hmac.compare_digest(x_device_key, configured_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Device-Key header.",
        )


def _find_active_table(db: Session, table_number: str) -> RestaurantTable:
    cleaned = table_number.strip()
    stmt = select(RestaurantTable).where(
        func.lower(RestaurantTable.table_number) == cleaned.lower(),
        RestaurantTable.is_active.is_(True),
    )
    table = db.execute(stmt).scalar_one_or_none()
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active table '{cleaned}' not found.",
        )
    return table


def _find_active_table_by_id(db: Session, table_id: int) -> RestaurantTable:
    table = db.execute(
        select(RestaurantTable).where(
            RestaurantTable.id == table_id,
            RestaurantTable.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active table #{table_id} not found.",
        )
    return table


def _is_online(last_seen_at: datetime | None, now: datetime) -> bool:
    if last_seen_at is None:
        return False
    return (now - _ensure_utc(last_seen_at)).total_seconds() <= ONLINE_WINDOW_SECONDS


def _serialize_device(device: TableDevice, now: datetime | None = None) -> TableDeviceResponse:
    ref_now = now or datetime.now(timezone.utc)
    table = device.table
    zone_name = table.zone.name if (table is not None and table.zone is not None) else None
    return TableDeviceResponse(
        id=device.id,
        device_uid=device.device_uid,
        label=device.label,
        table_id=device.table_id,
        table_number=table.table_number if table is not None else None,
        zone_name=zone_name,
        firmware_version=device.firmware_version,
        is_online=_is_online(device.last_seen_at, ref_now),
        last_seen_at=_ensure_utc(device.last_seen_at) if device.last_seen_at else None,
        last_button_at=_ensure_utc(device.last_button_at) if device.last_button_at else None,
        last_button_type=device.last_button_type,
        created_at=_ensure_utc(device.created_at),
    )


def _get_or_register_device(
    db: Session,
    device_uid: str,
    firmware_version: str | None = None,
) -> tuple[TableDevice, bool, bool]:
    """Return (device, is_new, came_back_online)."""
    now = datetime.now(timezone.utc)
    device = db.execute(
        select(TableDevice)
        .options(joinedload(TableDevice.table).joinedload(RestaurantTable.zone))
        .where(TableDevice.device_uid == device_uid)
    ).scalar_one_or_none()

    if device is None:
        device = TableDevice(
            device_uid=device_uid,
            firmware_version=firmware_version,
            last_seen_at=now,
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        return device, True, True

    was_online = _is_online(device.last_seen_at, now)
    device.last_seen_at = now
    if firmware_version:
        device.firmware_version = firmware_version
    db.commit()
    db.refresh(device)
    return device, False, not was_online


def _latest_status_for_table(db: Session, table: RestaurantTable) -> DeviceStatusResponse:
    latest = db.execute(
        select(WaiterRequest)
        .where(WaiterRequest.table_id == table.id)
        .order_by(WaiterRequest.updated_at.desc(), WaiterRequest.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None:
        return DeviceStatusResponse(
            table_number=table.table_number,
            has_active_request=False,
            latest_status="idle",
        )

    return DeviceStatusResponse(
        table_number=table.table_number,
        has_active_request=latest.status in {"pending", "accepted"},
        latest_request_id=latest.id,
        latest_request_type=latest.request_type,
        latest_status=latest.status,
        updated_at=latest.updated_at,
    )


def _clear_existing_device_for_table(
    db: Session,
    table_id: int,
    exclude_device_id: int | None = None,
) -> None:
    """Keep a clean 1-to-1 link: assigning a new box to a table unlinks the old box."""
    stmt = select(TableDevice).where(TableDevice.table_id == table_id)
    if exclude_device_id is not None:
        stmt = stmt.where(TableDevice.id != exclude_device_id)
    for old_device in db.execute(stmt).scalars().all():
        old_device.table_id = None


def _load_device_with_table(db: Session, device_id: int) -> TableDevice | None:
    return db.execute(
        select(TableDevice)
        .options(joinedload(TableDevice.table).joinedload(RestaurantTable.zone))
        .where(TableDevice.id == device_id)
    ).scalar_one_or_none()


# =============================================================================
# ESP32 Microcontroller Endpoints (X-Device-Key)
# =============================================================================

@router.post(
    "/heartbeat",
    response_model=DeviceHeartbeatResponse,
    dependencies=[Depends(verify_device_key)],
)
async def device_heartbeat(
    payload: DeviceHeartbeatRequest,
    db: Session = Depends(get_db),
) -> DeviceHeartbeatResponse:
    """Register/refresh an ESP32 board and return its assigned table & latest call status."""
    device, is_new, came_online = _get_or_register_device(
        db,
        payload.device_uid,
        firmware_version=payload.firmware_version,
    )

    if is_new or came_online:
        await ws_manager.broadcast(
            {
                "event": "table_device_updated",
                "action": "discovered" if is_new else "online",
                "device_uid": device.device_uid,
            },
            roles={"admin"},
        )

    table = device.table
    if table is None or not table.is_active:
        return DeviceHeartbeatResponse(
            device_uid=device.device_uid,
            assigned=False,
            table_number=None,
            has_active_request=False,
            latest_status="unassigned",
        )

    table_status = _latest_status_for_table(db, table)
    return DeviceHeartbeatResponse(
        device_uid=device.device_uid,
        assigned=True,
        table_number=table.table_number,
        has_active_request=table_status.has_active_request,
        latest_status=table_status.latest_status,
        latest_request_id=table_status.latest_request_id,
        latest_request_type=table_status.latest_request_type,
    )


@router.post(
    "/call",
    response_model=WaiterRequestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_device_key)],
)
async def device_create_call(
    payload: DeviceCallRequest,
    db: Session = Depends(get_db),
) -> WaiterRequestResponse:
    """Receive a physical button press from an ESP32 table unit."""
    table: RestaurantTable | None = None

    if payload.device_uid:
        device, _, _ = _get_or_register_device(db, payload.device_uid)
        device.last_button_at = datetime.now(timezone.utc)
        device.last_button_type = payload.request_type
        db.commit()
        db.refresh(device)

        await ws_manager.broadcast(
            {
                "event": "table_device_updated",
                "action": "button_pressed",
                "device_uid": device.device_uid,
                "request_type": payload.request_type,
            },
            roles={"admin"},
        )

        if device.table is None or not device.table.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Device {device.device_uid} is not assigned to a table yet. "
                    "Assign it in Admin -> Table Devices."
                ),
            )
        table = device.table
    else:
        table = _find_active_table(db, payload.table_number or "")

    # Prevent accidental button-mashing from flooding captains with duplicates.
    existing_pending = db.execute(
        select(WaiterRequest).where(
            WaiterRequest.table_id == table.id,
            WaiterRequest.request_type == payload.request_type,
            WaiterRequest.status == "pending",
        )
    ).scalar_one_or_none()
    if existing_pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A pending '{payload.request_type}' request already exists for Table {table.table_number}.",
        )

    # Auto-assign incoming ESP32 call to the captain attending this table's zone (if claimed).
    assigned_captain_id: int | None = None
    if table.zone_id is not None:
        zone = db.execute(select(Zone).where(Zone.id == table.zone_id)).scalar_one_or_none()
        if zone is not None and zone.captain_id is not None:
            assigned_captain_id = zone.captain_id

    req = create_waiter_request(
        db,
        WaiterRequestCreate(
            table_id=table.id,
            request_type=payload.request_type,
            assigned_waiter_id=assigned_captain_id,
            notes="Sent from ESP32 table device",
        ),
    )

    response = WaiterRequestResponse.model_validate(req)
    event_payload = {
        "event": "waiter_request_updated",
        "action": "created",
        "request": response.model_dump(mode="json"),
    }
    if assigned_captain_id is not None:
        # Strict zone notification: send ONLY to Admin and the captain attending this zone.
        await ws_manager.broadcast(
            event_payload,
            roles={"admin"},
            user_ids={assigned_captain_id},
        )
    else:
        # Unclaimed zone: notify Admin and all captains/waiters so someone can pick it up.
        await ws_manager.broadcast(event_payload, roles=REQUEST_WS_ROLES)
    return response


@router.get(
    "/by-uid/{device_uid}/status",
    response_model=DeviceStatusResponse,
    dependencies=[Depends(verify_device_key)],
)
def device_status_by_uid(
    device_uid: str,
    db: Session = Depends(get_db),
) -> DeviceStatusResponse:
    """Return latest request status using the ESP32's MAC address (device_uid)."""
    cleaned = device_uid.strip().upper()
    device = db.execute(
        select(TableDevice)
        .options(joinedload(TableDevice.table))
        .where(TableDevice.device_uid == cleaned)
    ).scalar_one_or_none()
    if device is None or device.table is None or not device.table.is_active:
        return DeviceStatusResponse(
            table_number=None,
            has_active_request=False,
            latest_status="unassigned",
        )
    return _latest_status_for_table(db, device.table)


@router.get(
    "/tables/{table_number}/status",
    response_model=DeviceStatusResponse,
    dependencies=[Depends(verify_device_key)],
)
def device_table_status(
    table_number: str,
    db: Session = Depends(get_db),
) -> DeviceStatusResponse:
    """Return the latest request status for a table (for ESP32 LED/vibration feedback)."""
    table = _find_active_table(db, table_number)
    return _latest_status_for_table(db, table)


# =============================================================================
# Admin Management Endpoints (Admin JWT)
# =============================================================================

@router.get("/admin", response_model=list[TableDeviceResponse])
def admin_list_table_devices(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[TableDeviceResponse]:
    """List all ESP32 table devices (unassigned devices first)."""
    devices = list(
        db.execute(
            select(TableDevice)
            .options(joinedload(TableDevice.table).joinedload(RestaurantTable.zone))
            .order_by(TableDevice.id.desc())
        ).scalars().all()
    )
    now = datetime.now(timezone.utc)
    # Sort unassigned first (so new boxes are easy to spot), then by table_number.
    devices.sort(
        key=lambda d: (
            0 if d.table_id is None else 1,
            (d.table.table_number.lower() if d.table else ""),
            d.device_uid,
        )
    )
    return [_serialize_device(d, now) for d in devices]


@router.post(
    "/admin",
    response_model=TableDeviceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_create_table_device(
    payload: TableDeviceCreateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> TableDeviceResponse:
    """Manually pre-register an ESP32 table device by its MAC address / Device ID."""
    existing = db.execute(
        select(TableDevice).where(TableDevice.device_uid == payload.device_uid)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device '{payload.device_uid}' already exists.",
        )

    if payload.table_id is not None:
        _find_active_table_by_id(db, payload.table_id)
        _clear_existing_device_for_table(db, payload.table_id)

    device = TableDevice(
        device_uid=payload.device_uid,
        label=payload.label,
        table_id=payload.table_id,
    )
    db.add(device)
    db.commit()
    loaded = _load_device_with_table(db, device.id)
    assert loaded is not None

    await ws_manager.broadcast(
        {"event": "table_device_updated", "action": "created", "device_uid": loaded.device_uid},
        roles={"admin"},
    )
    return _serialize_device(loaded)


@router.patch("/admin/{device_id}", response_model=TableDeviceResponse)
async def admin_update_table_device(
    device_id: int,
    payload: TableDeviceUpdateRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> TableDeviceResponse:
    """Assign/reassign an ESP32 device to a table or update its label."""
    device = _load_device_with_table(db, device_id)
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Table device #{device_id} not found.",
        )

    fields_set = payload.model_fields_set
    if "label" in fields_set:
        device.label = payload.label
    if "table_id" in fields_set:
        if payload.table_id is not None:
            _find_active_table_by_id(db, payload.table_id)
            _clear_existing_device_for_table(db, payload.table_id, exclude_device_id=device.id)
        device.table_id = payload.table_id

    db.commit()
    loaded = _load_device_with_table(db, device.id)
    assert loaded is not None

    await ws_manager.broadcast(
        {"event": "table_device_updated", "action": "updated", "device_uid": loaded.device_uid},
        roles={"admin"},
    )
    return _serialize_device(loaded)


@router.delete("/admin/{device_id}")
async def admin_delete_table_device(
    device_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Remove an ESP32 device record from the system."""
    device = db.execute(select(TableDevice).where(TableDevice.id == device_id)).scalar_one_or_none()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Table device #{device_id} not found.",
        )
    uid = device.device_uid
    db.delete(device)
    db.commit()

    await ws_manager.broadcast(
        {"event": "table_device_updated", "action": "deleted", "device_uid": uid},
        roles={"admin"},
    )
    return {"status": "deleted", "device_id": device_id, "device_uid": uid}
