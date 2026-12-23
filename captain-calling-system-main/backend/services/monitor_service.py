"""Background monitor for unanswered call escalation and long-break zone auto-release."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from backend.database import SessionLocal
from backend.models import BreakSession, User, WaiterRequest, Zone
from backend.schemas.waiter_request import WaiterRequestResponse
from backend.services.access_service import get_or_create_network_settings
from backend.services.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

FLOOR_WS_ROLES = {"admin", "captain", "waiter"}


def evaluate_floor_rules(db: Session) -> list[dict]:
    """Run one check of escalation & long-break auto-release rules.

    Returns a list of WebSocket event dicts ready to broadcast.
    """
    settings = get_or_create_network_settings(db)
    now = datetime.now(timezone.utc)
    events: list[dict] = []
    changed = False

    # 1. Escalate unanswered pending calls older than escalation_seconds (0 = disabled).
    escalation_seconds = settings.escalation_seconds or 0
    if escalation_seconds > 0:
        esc_cutoff = now - timedelta(seconds=escalation_seconds)
        overdue_stmt = (
            select(WaiterRequest)
            .options(
                joinedload(WaiterRequest.table),
                joinedload(WaiterRequest.assigned_waiter),
            )
            .where(
                WaiterRequest.status == "pending",
                WaiterRequest.escalated_at.is_(None),
                WaiterRequest.created_at <= esc_cutoff,
            )
        )
        overdue_requests = list(db.execute(overdue_stmt).scalars().all())
        for req in overdue_requests:
            req.escalated_at = now
            # Detach so the overdue call becomes open to ALL online captains to rescue.
            req.assigned_waiter_id = None
            changed = True
            db.flush()
            events.append(
                {
                    "event": "waiter_request_escalated",
                    "request": WaiterRequestResponse.model_validate(req).model_dump(mode="json"),
                }
            )

    # 2. Auto-release zones held by captains on break longer than auto_release_break_minutes (0 = disabled).
    break_limit_min = settings.auto_release_break_minutes or 0
    if break_limit_min > 0:
        brk_cutoff = now - timedelta(minutes=break_limit_min)
        long_breaks = db.execute(
            select(BreakSession).where(
                BreakSession.ended_at.is_(None),
                BreakSession.started_at <= brk_cutoff,
            )
        ).scalars().all()

        for brk in long_breaks:
            zone_result = db.execute(
                update(Zone)
                .where(Zone.captain_id == brk.user_id)
                .values(captain_id=None, claimed_at=None)
            )
            released = int(zone_result.rowcount or 0)
            if released > 0:
                changed = True
                captain = db.execute(select(User).where(User.id == brk.user_id)).scalar_one_or_none()
                events.append(
                    {
                        "event": "zone_updated",
                        "action": "auto_released_break",
                        "captain_name": captain.full_name if captain else "Captain",
                        "released_count": released,
                    }
                )

    if changed:
        db.commit()

    return events


async def run_floor_monitor_loop(interval_seconds: int = 5) -> None:
    """Periodically evaluate floor rules and broadcast real-time alerts."""
    logger.info("Floor monitor started (interval=%ds).", interval_seconds)
    try:
        while True:
            await asyncio.sleep(interval_seconds)
            db = SessionLocal()
            try:
                events = evaluate_floor_rules(db)
            except Exception:
                db.rollback()
                logger.exception("Error inside floor monitor check.")
                events = []
            finally:
                db.close()

            for event in events:
                await ws_manager.broadcast(event, roles=FLOOR_WS_ROLES)
    except asyncio.CancelledError:
        logger.info("Floor monitor stopped.")
        raise
