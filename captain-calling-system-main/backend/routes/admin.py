"""Admin Dashboard routes for waiter-calling statistics."""

import csv
from datetime import datetime, timezone
import io
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import RestaurantTable, Role, User, WaiterRequest, WorkSession
from backend.schemas.admin import (
    AdminStatsResponse,
    AppSettingsResponse,
    AppSettingsUpdate,
    RequestRetentionResponse,
    RequestRetentionUpdate,
)
from backend.services.access_service import (
    _ensure_utc,
    get_or_create_network_settings,
    get_work_hours_summary,
)
from backend.services.auth_service import require_roles
from backend.services.waiter_request_service import purge_old_waiter_requests
from backend.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/stats", response_model=AdminStatsResponse)
def get_admin_stats(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> AdminStatsResponse:
    """Return summary counts for waiter requests (since the last daily reset), staff, and tables."""
    purge_old_waiter_requests(db)
    settings = get_or_create_network_settings(db)

    req_stmt = select(WaiterRequest.status, func.count(WaiterRequest.id))
    if settings.stats_reset_at is not None:
        req_stmt = req_stmt.where(WaiterRequest.created_at >= settings.stats_reset_at)
    status_rows = db.execute(req_stmt.group_by(WaiterRequest.status)).all()
    counts = {status_name: count for status_name, count in status_rows}
    total_requests = sum(counts.values())

    total_staff = db.execute(
        select(func.count(User.id)).where(User.is_active.is_(True))
    ).scalar_one()

    available_waiters = db.execute(
        select(func.count(User.id))
        .join(Role, User.role_id == Role.id)
        .where(
            User.is_active.is_(True),
            User.is_available.is_(True),
            Role.name.in_(["waiter", "captain"]),
        )
    ).scalar_one()

    total_tables = db.execute(
        select(func.count(RestaurantTable.id)).where(RestaurantTable.is_active.is_(True))
    ).scalar_one()

    return AdminStatsResponse(
        total_requests=total_requests,
        pending_requests=counts.get("pending", 0),
        accepted_requests=counts.get("accepted", 0),
        completed_requests=counts.get("completed", 0),
        cancelled_requests=counts.get("cancelled", 0),
        total_staff=total_staff,
        available_waiters=available_waiters,
        total_tables=total_tables,
        stats_reset_at=settings.stats_reset_at,
    )


@router.post("/stats/reset")
async def reset_daily_call_stats(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict:
    """Reset the daily dashboard call counters to 0 without deleting historical requests."""
    settings = get_or_create_network_settings(db)
    now = datetime.now(timezone.utc)
    settings.stats_reset_at = now
    db.commit()
    db.refresh(settings)
    await ws_manager.broadcast(
        {"event": "waiter_request_updated", "action": "stats_reset"},
        roles={"admin", "captain", "waiter"},
    )
    return {"status": "reset", "stats_reset_at": settings.stats_reset_at}


def _safe_csv_cell(value) -> str:
    """Prevent CSV formula injection when opened in Excel."""
    if value is None:
        return ""
    text_val = str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@"):
        return f"'{text_val}"
    return text_val


def _response_times_by_user(db: Session) -> dict[int, tuple[float | None, int]]:
    """Return {user_id: (avg_response_seconds, accepted_count)} for answered requests."""
    rows = db.execute(
        select(
            WaiterRequest.assigned_waiter_id,
            WaiterRequest.created_at,
            WaiterRequest.accepted_at,
        ).where(
            WaiterRequest.assigned_waiter_id.is_not(None),
            WaiterRequest.accepted_at.is_not(None),
        )
    ).all()

    buckets: dict[int, list[float]] = {}
    for uid, created_at, accepted_at in rows:
        delta = max(0.0, (_ensure_utc(accepted_at) - _ensure_utc(created_at)).total_seconds())
        buckets.setdefault(uid, []).append(delta)

    return {
        uid: (round(sum(vals) / len(vals), 1), len(vals))
        for uid, vals in buckets.items()
    }


@router.get("/work-hours")
def list_staff_work_hours(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[dict]:
    """Return today's working hours, break time, and average response time for all staff."""
    users = list(db.execute(select(User).order_by(User.id)).scalars().all())
    resp_map = _response_times_by_user(db)
    result = []
    for u in users:
        summary = get_work_hours_summary(db, u)
        avg_resp, accepted_count = resp_map.get(u.id, (None, 0))
        result.append(
            {
                "user_id": u.id,
                "username": u.username,
                "full_name": u.full_name,
                "active_login_at": summary["active_login_at"],
                "active_elapsed_seconds": summary["active_elapsed_seconds"],
                "today_total_seconds": summary["today_total_seconds"],
                "today_break_seconds": summary["today_break_seconds"],
                "today_active_seconds": summary["today_active_seconds"],
                "is_on_shift": summary["active_login_at"] is not None,
                "is_on_break": summary["active_break_started_at"] is not None,
                "active_break_started_at": summary["active_break_started_at"],
                "break_count_today": summary["break_count_today"],
                "avg_response_seconds": avg_resp,
                "accepted_count": accepted_count,
            }
        )
    return result


@router.get("/retention", response_model=RequestRetentionResponse)
def get_request_retention(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> RequestRetentionResponse:
    """Return the global auto-delete retention period (in days) for waiter requests."""
    settings = get_or_create_network_settings(db)
    return RequestRetentionResponse(
        request_retention_days=settings.request_retention_days or 15,
        deleted_count=0,
    )


@router.patch("/retention", response_model=RequestRetentionResponse)
def update_request_retention(
    payload: RequestRetentionUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> RequestRetentionResponse:
    """Update the global auto-delete retention period and immediately purge expired requests."""
    settings = get_or_create_network_settings(db)
    settings.request_retention_days = payload.request_retention_days
    db.commit()
    db.refresh(settings)

    deleted_count = purge_old_waiter_requests(db)
    return RequestRetentionResponse(
        request_retention_days=settings.request_retention_days,
        deleted_count=deleted_count,
    )


@router.get("/settings", response_model=AppSettingsResponse)
def get_app_settings(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> AppSettingsResponse:
    """Return general restaurant settings (Admin only)."""
    settings = get_or_create_network_settings(db)
    return AppSettingsResponse(
        restaurant_name=settings.restaurant_name or "Waiter Calling System",
        auto_release_zone_on_logout=bool(settings.auto_release_zone_on_logout),
        escalation_seconds=settings.escalation_seconds if settings.escalation_seconds is not None else 60,
        auto_release_break_minutes=settings.auto_release_break_minutes if settings.auto_release_break_minutes is not None else 15,
    )


@router.patch("/settings", response_model=AppSettingsResponse)
def update_app_settings(
    payload: AppSettingsUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> AppSettingsResponse:
    """Update general restaurant settings (Admin only)."""
    settings = get_or_create_network_settings(db)
    settings.restaurant_name = payload.restaurant_name
    settings.auto_release_zone_on_logout = payload.auto_release_zone_on_logout
    settings.escalation_seconds = payload.escalation_seconds
    settings.auto_release_break_minutes = payload.auto_release_break_minutes
    db.commit()
    db.refresh(settings)
    return AppSettingsResponse(
        restaurant_name=settings.restaurant_name,
        auto_release_zone_on_logout=bool(settings.auto_release_zone_on_logout),
        escalation_seconds=settings.escalation_seconds,
        auto_release_break_minutes=settings.auto_release_break_minutes,
    )


@router.get("/export/attendance.csv")
def export_attendance_csv(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> StreamingResponse:
    """Download staff attendance (login/logout sessions) as a CSV file."""
    stmt = (
        select(WorkSession)
        .options(joinedload(WorkSession.user).joinedload(User.role))
        .order_by(WorkSession.login_at.desc(), WorkSession.id.desc())
    )
    sessions = list(db.execute(stmt).scalars().all())

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["username", "full_name", "role", "login_at", "logout_at", "duration_minutes", "status"])

    now = datetime.now(timezone.utc)
    for s in sessions:
        login_iso = _ensure_utc(s.login_at).isoformat()
        if s.logout_at is None:
            logout_iso = ""
            duration_sec = max(0, int((now - _ensure_utc(s.login_at)).total_seconds()))
            status_label = "active"
        else:
            logout_iso = _ensure_utc(s.logout_at).isoformat()
            duration_sec = s.duration_seconds if s.duration_seconds is not None else max(
                0, int((_ensure_utc(s.logout_at) - _ensure_utc(s.login_at)).total_seconds())
            )
            status_label = "completed"

        writer.writerow([
            _safe_csv_cell(s.user.username if s.user else ""),
            _safe_csv_cell(s.user.full_name if s.user else ""),
            _safe_csv_cell(s.user.role.name if (s.user and s.user.role) else ""),
            login_iso,
            logout_iso,
            round(duration_sec / 60.0, 2),
            status_label,
        ])

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="attendance.csv"'},
    )


@router.get("/export/requests.csv")
def export_requests_csv(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> StreamingResponse:
    """Download waiter/table call history as a CSV file."""
    purge_old_waiter_requests(db)
    stmt = (
        select(WaiterRequest)
        .options(joinedload(WaiterRequest.table), joinedload(WaiterRequest.assigned_waiter))
        .order_by(WaiterRequest.created_at.desc(), WaiterRequest.id.desc())
    )
    requests = list(db.execute(stmt).scalars().all())

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id",
        "table_number",
        "request_type",
        "status",
        "assigned_captain",
        "created_at",
        "accepted_at",
        "response_seconds",
        "escalated_at",
        "updated_at",
        "notes",
    ])

    for r in requests:
        resp_sec = ""
        if r.accepted_at is not None:
            resp_sec = str(round(max(0.0, (_ensure_utc(r.accepted_at) - _ensure_utc(r.created_at)).total_seconds()), 1))

        writer.writerow([
            r.id,
            _safe_csv_cell(r.table.table_number if r.table else ""),
            _safe_csv_cell(r.request_type),
            _safe_csv_cell(r.status),
            _safe_csv_cell(r.assigned_waiter.full_name if r.assigned_waiter else ""),
            _ensure_utc(r.created_at).isoformat(),
            _ensure_utc(r.accepted_at).isoformat() if r.accepted_at else "",
            resp_sec,
            _ensure_utc(r.escalated_at).isoformat() if r.escalated_at else "",
            _ensure_utc(r.updated_at).isoformat(),
            _safe_csv_cell(r.notes or ""),
        ])

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="table_requests.csv"'},
    )
