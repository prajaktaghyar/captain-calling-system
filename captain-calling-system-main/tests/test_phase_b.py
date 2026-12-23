"""Automated tests for Phase B: Unanswered Call Escalation & Auto-Release Zone on Long Break."""

from datetime import datetime, timedelta, timezone
from backend.database import SessionLocal
from backend.models import BreakSession, RestaurantTable, Role, User, WaiterRequest, Zone
from backend.services.monitor_service import evaluate_floor_rules
from backend.services.security import hash_password


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_floor():
    db = SessionLocal()
    try:
        cap_role = db.query(Role).filter_by(name="captain").one()
        cap = User(
            username="cap_b",
            full_name="Captain Beta",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        zone = Zone(name="Zone 1", is_active=True)
        table = RestaurantTable(table_number="T1", capacity=4, status="available")
        db.add_all([cap, zone, table])
        db.flush()
        table.zone_id = zone.id
        db.commit()
        return cap.id, zone.id, table.id
    finally:
        db.close()


def test_unanswered_call_escalation_and_deduplication(client):
    cap_id, _, table_id = _seed_floor()
    admin_token = _login(client, "admin_test", "AdminPass123!")

    # Configure escalation = 30 seconds
    upd = client.patch(
        "/api/admin/settings",
        headers=_auth(admin_token),
        json={
            "restaurant_name": "Waiter Calling System",
            "auto_release_zone_on_logout": True,
            "escalation_seconds": 30,
            "auto_release_break_minutes": 15,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["escalation_seconds"] == 30

    # Create one overdue (45s old) assigned pending request and one fresh (5s old) pending request
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        overdue = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=cap_id,
            request_type="bill",
            status="pending",
            created_at=now - timedelta(seconds=45),
            updated_at=now - timedelta(seconds=45),
        )
        fresh = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=cap_id,
            request_type="water",
            status="pending",
            created_at=now - timedelta(seconds=5),
            updated_at=now - timedelta(seconds=5),
        )
        db.add_all([overdue, fresh])
        db.commit()
        overdue_id, fresh_id = overdue.id, fresh.id

        events = evaluate_floor_rules(db)
        assert len(events) == 1
        assert events[0]["event"] == "waiter_request_escalated"
        assert events[0]["request"]["id"] == overdue_id
        assert events[0]["request"]["assigned_waiter_id"] is None
        assert events[0]["request"]["escalated_at"] is not None

        # Running again does NOT escalate the same request twice
        assert evaluate_floor_rules(db) == []

        # Fresh request remains untouched
        fresh_row = db.query(WaiterRequest).filter_by(id=fresh_id).one()
        assert fresh_row.escalated_at is None
        assert fresh_row.assigned_waiter_id == cap_id
    finally:
        db.close()


def test_auto_release_zone_on_long_break(client):
    cap_id, zone_id, _ = _seed_floor()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap_token = _login(client, "cap_b", "CapPass123!")

    # Set break limit to 10 minutes
    client.patch(
        "/api/admin/settings",
        headers=_auth(admin_token),
        json={
            "restaurant_name": "Waiter Calling System",
            "auto_release_zone_on_logout": True,
            "escalation_seconds": 0,
            "auto_release_break_minutes": 10,
        },
    )

    # Captain claims Zone 1 and goes offline
    assert client.post(f"/api/zones/{zone_id}/claim", headers=_auth(cap_token)).status_code == 200
    assert (
        client.patch(
            "/api/auth/me/availability",
            headers=_auth(cap_token),
            json={"is_available": False},
        ).status_code
        == 200
    )

    # Short break (3 minutes) -> zone stays claimed
    db = SessionLocal()
    try:
        brk = db.query(BreakSession).filter_by(user_id=cap_id, ended_at=None).one()
        brk.started_at = datetime.now(timezone.utc) - timedelta(minutes=3)
        db.commit()

        assert evaluate_floor_rules(db) == []
        assert db.query(Zone).filter_by(id=zone_id).one().captain_id == cap_id

        # Long break (12 minutes) -> zone automatically released!
        brk.started_at = datetime.now(timezone.utc) - timedelta(minutes=12)
        db.commit()

        events = evaluate_floor_rules(db)
        assert len(events) == 1
        assert events[0]["event"] == "zone_updated"
        assert events[0]["action"] == "auto_released_break"
        assert events[0]["captain_name"] == "Captain Beta"
        assert db.query(Zone).filter_by(id=zone_id).one().captain_id is None
    finally:
        db.close()


def test_settings_validation_rejects_negative_timers(client):
    admin_token = _login(client, "admin_test", "AdminPass123!")
    assert (
        client.patch(
            "/api/admin/settings",
            headers=_auth(admin_token),
            json={
                "restaurant_name": "Shop",
                "auto_release_zone_on_logout": True,
                "escalation_seconds": -5,
                "auto_release_break_minutes": 15,
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/admin/settings",
            headers=_auth(admin_token),
            json={
                "restaurant_name": "Shop",
                "auto_release_zone_on_logout": True,
                "escalation_seconds": 60,
                "auto_release_break_minutes": -1,
            },
        ).status_code
        == 422
    )
