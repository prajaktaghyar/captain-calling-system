"""Services for authorized network checks, one-time phone pairing, and work hours."""

from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import secrets
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import AuthorizedDevice, BreakSession, NetworkSetting, PairingCode, User, WorkSession


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. SQLite) to UTC for safe subtraction."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_device_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def parse_and_validate_subnets(raw_subnets: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Validate comma-separated IP addresses or CIDR subnets."""
    networks = []
    for entry in raw_subnets.split(","):
        cleaned = entry.strip()
        if not cleaned:
            continue
        try:
            networks.append(ipaddress.ip_network(cleaned, strict=False))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid IP address or subnet '{cleaned}'. Example: 10.86.105.0/24 or 192.168.1.0/24",
            ) from exc
    return networks


def get_or_create_network_settings(db: Session) -> NetworkSetting:
    settings = db.execute(select(NetworkSetting).where(NetworkSetting.id == 1)).scalar_one_or_none()
    if settings is None:
        settings = NetworkSetting(
            id=1,
            network_name="Restaurant Wi-Fi",
            allowed_subnets="",
            require_authorized_network=False,
            require_authorized_device=False,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def is_ip_allowed(client_ip: str | None, allowed_subnets: str) -> bool:
    """Check whether client_ip falls inside any configured allowed IP/CIDR subnet."""
    if not client_ip:
        return False
    # Always allow TestClient ("testclient") only when explicitly listed; real IPs checked strictly.
    if client_ip == "testclient":
        return "testclient" in [s.strip().lower() for s in allowed_subnets.split(",") if s.strip()]
    try:
        ip_obj = ipaddress.ip_address(client_ip)
    except ValueError:
        return False

    for entry in allowed_subnets.split(","):
        cleaned = entry.strip()
        if not cleaned:
            continue
        try:
            if ip_obj in ipaddress.ip_network(cleaned, strict=False):
                return True
        except ValueError:
            continue
    return False


def find_active_device(db: Session, raw_token: str | None) -> AuthorizedDevice | None:
    if not raw_token:
        return None
    token_hash = hash_device_token(raw_token.strip())
    return db.execute(
        select(AuthorizedDevice).where(
            AuthorizedDevice.token_hash == token_hash,
            AuthorizedDevice.is_active.is_(True),
        )
    ).scalar_one_or_none()


def enforce_waiter_access(
    db: Session,
    user: User,
    client_ip: str | None,
    raw_device_token: str | None,
) -> None:
    """Enforce authorized smartphone / network rules for captain & waiter logins."""
    if user.role.name not in {"captain", "waiter"}:
        return

    settings = get_or_create_network_settings(db)

    if settings.require_authorized_network:
        if not settings.allowed_subnets.strip():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authorized network check is enabled, but Admin has not configured allowed IP subnets yet.",
            )
        if not is_ip_allowed(client_ip, settings.allowed_subnets):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Please connect to '{settings.network_name}' to log in (your IP: {client_ip or 'unknown'}).",
            )

    device = find_active_device(db, raw_device_token)
    if settings.require_authorized_device and device is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This smartphone is not authorized yet. Ask Admin for a one-time pairing code.",
        )

    if device is not None:
        device.last_seen_at = datetime.now(timezone.utc)
        db.flush()


def generate_pairing_code(
    db: Session,
    device_name: str,
    expires_minutes: int,
    admin_user: User,
) -> PairingCode:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    part1 = "".join(secrets.choice(alphabet) for _ in range(4))
    part2 = "".join(secrets.choice(alphabet) for _ in range(4))
    code = f"{part1}-{part2}"

    pairing = PairingCode(
        code=code,
        device_name=device_name,
        created_by_id=admin_user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=expires_minutes),
    )
    db.add(pairing)
    db.commit()
    db.refresh(pairing)
    return pairing


def redeem_pairing_code(db: Session, code: str) -> tuple[AuthorizedDevice, str]:
    now = datetime.now(timezone.utc)
    pairing = db.execute(
        select(PairingCode).where(PairingCode.code == code.strip().upper())
    ).scalar_one_or_none()
    if pairing is None or pairing.used_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or already used pairing code.",
        )
    if _ensure_utc(pairing.expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pairing code has expired. Ask Admin to generate a new one.",
        )

    raw_token = secrets.token_urlsafe(32)
    device = AuthorizedDevice(
        device_name=pairing.device_name,
        token_hash=hash_device_token(raw_token),
        is_active=True,
        authorized_by_id=pairing.created_by_id,
        authorized_at=now,
        last_seen_at=now,
    )
    pairing.used_at = now
    db.add(device)
    db.commit()
    db.refresh(device)
    return device, raw_token


def start_work_session(db: Session, user: User) -> WorkSession:
    """Open a new work session on login (closing any stale unclosed session)."""
    now = datetime.now(timezone.utc)
    open_sessions = db.execute(
        select(WorkSession).where(
            WorkSession.user_id == user.id,
            WorkSession.logout_at.is_(None),
        )
    ).scalars().all()
    for prev in open_sessions:
        prev.logout_at = now
        prev.duration_seconds = max(0, int((now - _ensure_utc(prev.login_at)).total_seconds()))

    session = WorkSession(user_id=user.id, login_at=now)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def start_break_session(db: Session, user: User) -> BreakSession:
    """Start a break/offline session if one is not already open."""
    existing = db.execute(
        select(BreakSession).where(
            BreakSession.user_id == user.id,
            BreakSession.ended_at.is_(None),
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    brk = BreakSession(user_id=user.id, started_at=datetime.now(timezone.utc))
    db.add(brk)
    db.commit()
    db.refresh(brk)
    return brk


def close_break_sessions(db: Session, user: User) -> int:
    """Close any open break/offline session(s) and return total duration closed."""
    now = datetime.now(timezone.utc)
    open_breaks = db.execute(
        select(BreakSession).where(
            BreakSession.user_id == user.id,
            BreakSession.ended_at.is_(None),
        )
    ).scalars().all()
    closed_seconds = 0
    for brk in open_breaks:
        brk.ended_at = now
        duration = max(0, int((now - _ensure_utc(brk.started_at)).total_seconds()))
        brk.duration_seconds = duration
        closed_seconds += duration
    db.commit()
    return closed_seconds


def close_work_sessions(db: Session, user: User) -> int:
    """Close open work session(s) (and any open break) on logout."""
    close_break_sessions(db, user)
    now = datetime.now(timezone.utc)
    open_sessions = db.execute(
        select(WorkSession).where(
            WorkSession.user_id == user.id,
            WorkSession.logout_at.is_(None),
        )
    ).scalars().all()
    closed_seconds = 0
    for session in open_sessions:
        session.logout_at = now
        duration = max(0, int((now - _ensure_utc(session.login_at)).total_seconds()))
        session.duration_seconds = duration
        closed_seconds += duration
    db.commit()
    return closed_seconds


def get_work_hours_summary(db: Session, user: User) -> dict:
    """Compute active shift duration, today's total working hours, and break totals."""
    now = datetime.now(timezone.utc)
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    sessions = list(
        db.execute(
            select(WorkSession)
            .where(WorkSession.user_id == user.id)
            .order_by(WorkSession.login_at.desc(), WorkSession.id.desc())
            .limit(15)
        )
        .scalars()
        .all()
    )

    active_session = None
    active_elapsed = 0
    today_total = 0
    serialized_recent = []

    for s in sessions:
        login_utc = _ensure_utc(s.login_at)
        if s.logout_at is None:
            elapsed = max(0, int((now - login_utc).total_seconds()))
            if active_session is None:
                active_session = s
                active_elapsed = elapsed
            if login_utc >= start_of_today:
                today_total += elapsed
            serialized_recent.append(
                {
                    "id": s.id,
                    "login_at": s.login_at,
                    "logout_at": None,
                    "duration_seconds": elapsed,
                    "is_active": True,
                }
            )
        else:
            duration = s.duration_seconds if s.duration_seconds is not None else max(
                0, int((_ensure_utc(s.logout_at) - login_utc).total_seconds())
            )
            if login_utc >= start_of_today:
                today_total += duration
            serialized_recent.append(
                {
                    "id": s.id,
                    "login_at": s.login_at,
                    "logout_at": s.logout_at,
                    "duration_seconds": duration,
                    "is_active": False,
                }
            )

    breaks = list(
        db.execute(
            select(BreakSession)
            .where(BreakSession.user_id == user.id)
            .order_by(BreakSession.started_at.desc(), BreakSession.id.desc())
            .limit(30)
        )
        .scalars()
        .all()
    )

    active_break = None
    active_break_elapsed = 0
    today_break_total = 0
    break_count_today = 0
    serialized_breaks = []

    for b in breaks:
        started_utc = _ensure_utc(b.started_at)
        if b.ended_at is None:
            elapsed = max(0, int((now - started_utc).total_seconds()))
            if active_break is None:
                active_break = b
                active_break_elapsed = elapsed
            if started_utc >= start_of_today:
                today_break_total += elapsed
                break_count_today += 1
            serialized_breaks.append(
                {
                    "id": b.id,
                    "started_at": b.started_at,
                    "ended_at": None,
                    "duration_seconds": elapsed,
                    "is_active": True,
                }
            )
        else:
            duration = b.duration_seconds if b.duration_seconds is not None else max(
                0, int((_ensure_utc(b.ended_at) - started_utc).total_seconds())
            )
            if started_utc >= start_of_today:
                today_break_total += duration
                break_count_today += 1
            serialized_breaks.append(
                {
                    "id": b.id,
                    "started_at": b.started_at,
                    "ended_at": b.ended_at,
                    "duration_seconds": duration,
                    "is_active": False,
                }
            )

    return {
        "active_login_at": active_session.login_at if active_session else None,
        "active_elapsed_seconds": active_elapsed,
        "today_total_seconds": today_total,
        "today_break_seconds": today_break_total,
        "today_active_seconds": max(0, today_total - today_break_total),
        "active_break_started_at": active_break.started_at if active_break else None,
        "active_break_elapsed_seconds": active_break_elapsed,
        "break_count_today": break_count_today,
        "recent_sessions": serialized_recent[:10],
        "recent_breaks": serialized_breaks[:10],
    }
