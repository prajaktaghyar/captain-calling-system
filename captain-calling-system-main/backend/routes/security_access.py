"""Routes for authorized Wi-Fi settings and one-time smartphone pairing."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import AuthorizedDevice, User
from backend.schemas.security_access import (
    AuthorizedDeviceResponse,
    DeviceCheckResponse,
    NetworkSettingsResponse,
    NetworkSettingsUpdate,
    PairDeviceRequest,
    PairDeviceResponse,
    PairingCodeCreate,
    PairingCodeResponse,
)
from backend.services.access_service import (
    find_active_device,
    generate_pairing_code,
    get_or_create_network_settings,
    is_ip_allowed,
    parse_and_validate_subnets,
    redeem_pairing_code,
)
from backend.services.auth_service import require_roles

router = APIRouter(prefix="/api/security", tags=["Network & Device Access"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/settings", response_model=NetworkSettingsResponse)
def get_security_settings(
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> NetworkSettingsResponse:
    settings = get_or_create_network_settings(db)
    return NetworkSettingsResponse(
        network_name=settings.network_name,
        allowed_subnets=settings.allowed_subnets,
        require_authorized_network=settings.require_authorized_network,
        require_authorized_device=settings.require_authorized_device,
        client_ip=_client_ip(request),
        updated_at=settings.updated_at,
    )


@router.patch("/settings", response_model=NetworkSettingsResponse)
def update_security_settings(
    payload: NetworkSettingsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> NetworkSettingsResponse:
    if payload.allowed_subnets:
        parse_and_validate_subnets(payload.allowed_subnets)

    settings = get_or_create_network_settings(db)
    settings.network_name = payload.network_name
    settings.allowed_subnets = payload.allowed_subnets
    settings.require_authorized_network = payload.require_authorized_network
    settings.require_authorized_device = payload.require_authorized_device
    db.commit()
    db.refresh(settings)

    return NetworkSettingsResponse(
        network_name=settings.network_name,
        allowed_subnets=settings.allowed_subnets,
        require_authorized_network=settings.require_authorized_network,
        require_authorized_device=settings.require_authorized_device,
        client_ip=_client_ip(request),
        updated_at=settings.updated_at,
    )


@router.get("/devices", response_model=list[AuthorizedDeviceResponse])
def list_authorized_devices(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[AuthorizedDevice]:
    stmt = select(AuthorizedDevice).order_by(AuthorizedDevice.authorized_at.desc(), AuthorizedDevice.id.desc())
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/pairing-codes",
    response_model=PairingCodeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pairing_code(
    payload: PairingCodeCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> PairingCodeResponse:
    pairing = generate_pairing_code(db, payload.device_name, payload.expires_minutes, admin_user)
    return PairingCodeResponse(
        code=pairing.code,
        device_name=pairing.device_name,
        expires_at=pairing.expires_at,
    )


@router.delete("/devices/{device_id}", response_model=AuthorizedDeviceResponse)
def revoke_device(
    device_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> AuthorizedDevice:
    device = db.execute(
        select(AuthorizedDevice).where(AuthorizedDevice.id == device_id)
    ).scalar_one_or_none()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device #{device_id} not found.",
        )
    device.is_active = False
    db.commit()
    db.refresh(device)
    return device


@router.post("/pair", response_model=PairDeviceResponse, status_code=status.HTTP_201_CREATED)
def pair_smartphone(
    payload: PairDeviceRequest,
    db: Session = Depends(get_db),
) -> PairDeviceResponse:
    """Exchange a one-time pairing code for a permanent device token stored on the phone."""
    device, raw_token = redeem_pairing_code(db, payload.code)
    return PairDeviceResponse(
        device_id=device.id,
        device_name=device.device_name,
        device_token=raw_token,
        authorized_at=device.authorized_at,
    )


@router.get("/device-status", response_model=DeviceCheckResponse)
def check_device_status(
    request: Request,
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
    db: Session = Depends(get_db),
) -> DeviceCheckResponse:
    """Check whether this smartphone and IP are currently authorized for waiter login."""
    settings = get_or_create_network_settings(db)
    device = find_active_device(db, x_device_token)
    client_ip = _client_ip(request)
    network_ok = (
        True
        if not settings.require_authorized_network
        else is_ip_allowed(client_ip, settings.allowed_subnets)
    )
    return DeviceCheckResponse(
        authorized=device is not None,
        device_name=device.device_name if device else None,
        require_authorized_device=settings.require_authorized_device,
        require_authorized_network=settings.require_authorized_network,
        network_allowed=network_ok,
        network_name=settings.network_name,
        client_ip=client_ip,
    )
