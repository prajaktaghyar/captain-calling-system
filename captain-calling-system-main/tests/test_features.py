"""Automated tests for retention, work hours, authorized network, pairing, and PWA files."""

from datetime import datetime, timedelta, timezone
from backend.database import SessionLocal
from backend.models import RestaurantTable, Role, User, WaiterRequest
from backend.services.security import hash_password


def _login(client, username: str, password: str, headers: dict | None = None):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers=headers or {},
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_waiter_and_table():
    db = SessionLocal()
    try:
        waiter_role = db.query(Role).filter_by(name="waiter").one()
        waiter = User(
            username="w_feat",
            full_name="Alice Feature",
            password_hash=hash_password("WaiterPass123!"),
            role_id=waiter_role.id,
            is_active=True,
            is_available=True,
        )
        table = RestaurantTable(table_number="T1", capacity=4, status="available")
        db.add_all([waiter, table])
        db.commit()
        return waiter.id, table.id
    finally:
        db.close()


def test_waiter_pwa_assets_served(client):
    manifest_res = client.get("/captain/manifest.json")
    assert manifest_res.status_code == 200
    assert "Captain" in manifest_res.json()["short_name"]

    sw_res = client.get("/captain/sw.js")
    assert sw_res.status_code == 200
    assert "notificationclick" in sw_res.text


def test_history_retention_default_and_custom_days(client):
    waiter_id, table_id = _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    # Keep global auto-delete at 30 days so this test specifically checks per-waiter hide window.
    client.patch("/api/admin/retention", headers=_auth(admin_token), json={"request_retention_days": 30})

    # Create one 20-day-old completed request and one 3-day-old completed request
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        old_req = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=waiter_id,
            request_type="water",
            status="completed",
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=20),
        )
        recent_req = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=waiter_id,
            request_type="bill",
            status="completed",
            created_at=now - timedelta(days=3),
            updated_at=now - timedelta(days=3),
        )
        db.add_all([old_req, recent_req])
        db.commit()
        old_id, recent_id = old_req.id, recent_req.id
    finally:
        db.close()

    login_data = _login(client, "w_feat", "WaiterPass123!").json()
    token = login_data["access_token"]
    assert login_data["user"]["history_retention_days"] == 15

    # Default 15 days -> hides 20-day-old request, shows 3-day-old request
    list_default = client.get("/api/waiter-requests", headers=_auth(token)).json()
    assert {r["id"] for r in list_default} == {recent_id}

    # Invalid retention (0 or 400) -> 422
    assert client.patch("/api/auth/me/retention", headers=_auth(token), json={"history_retention_days": 0}).status_code == 422
    assert client.patch("/api/auth/me/retention", headers=_auth(token), json={"history_retention_days": 400}).status_code == 422

    # Change retention to 30 days -> both show up
    upd30 = client.patch("/api/auth/me/retention", headers=_auth(token), json={"history_retention_days": 30})
    assert upd30.status_code == 200
    assert upd30.json()["history_retention_days"] == 30
    list_30 = client.get("/api/waiter-requests", headers=_auth(token)).json()
    assert {r["id"] for r in list_30} == {old_id, recent_id}

    # Change retention to 1 day -> neither shows up
    client.patch("/api/auth/me/retention", headers=_auth(token), json={"history_retention_days": 1})
    list_1 = client.get("/api/waiter-requests", headers=_auth(token)).json()
    assert list_1 == []


def test_working_hours_login_logout_and_admin_summary(client):
    _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]

    # Active shift exists after login
    hours_active = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert hours_active["active_login_at"] is not None
    assert len(hours_active["recent_sessions"]) == 1
    assert hours_active["recent_sessions"][0]["is_active"] is True

    # Admin sees waiter on shift
    admin_hours = client.get("/api/admin/work-hours", headers=_auth(admin_token)).json()
    waiter_row = next(row for row in admin_hours if row["username"] == "w_feat")
    assert waiter_row["is_on_shift"] is True

    # Logout closes active session
    logout_res = client.post("/api/auth/logout", headers=_auth(waiter_token))
    assert logout_res.status_code == 200
    assert logout_res.json()["status"] == "logged_out"

    hours_after = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert hours_after["active_login_at"] is None
    assert hours_after["recent_sessions"][0]["is_active"] is False
    assert hours_after["recent_sessions"][0]["logout_at"] is not None


def test_authorized_network_and_one_time_smartphone_pairing(client, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app

    _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]

    # Invalid CIDR subnet rejected -> 400
    bad_net = client.patch(
        "/api/security/settings",
        headers=_auth(admin_token),
        json={
            "network_name": "Shop Wi-Fi",
            "allowed_subnets": "not-a-subnet",
            "require_authorized_network": True,
            "require_authorized_device": False,
        },
    )
    assert bad_net.status_code == 400

    # Enable network check with a subnet that does NOT match waiter IP -> blocked (403)
    save_1 = client.patch(
        "/api/security/settings",
        headers=_auth(admin_token),
        json={
            "network_name": "Shop Wi-Fi",
            "allowed_subnets": "192.168.50.0/24",
            "require_authorized_network": True,
            "require_authorized_device": False,
        },
    )
    assert save_1.status_code == 200
    blocked_net = _login(client, "w_feat", "WaiterPass123!")
    assert blocked_net.status_code == 403
    assert "Shop Wi-Fi" in blocked_net.json()["detail"]

    # Admin login is NOT blocked by waiter network rule
    assert _login(client, "admin_test", "AdminPass123!").status_code == 200

    # Turn on one-time device pairing and allow real Wi-Fi subnet 10.86.105.0/24
    save_2 = client.patch(
        "/api/security/settings",
        headers=_auth(admin_token),
        json={
            "network_name": "Shop Wi-Fi",
            "allowed_subnets": "10.86.105.0/24",
            "require_authorized_network": True,
            "require_authorized_device": True,
        },
    )
    assert save_2.status_code == 200

    # Phone on authorized Wi-Fi IP 10.86.105.50
    phone_client = TestClient(app, client=("10.86.105.50", 54321))

    # Without device token -> blocked (403)
    assert _login(phone_client, "w_feat", "WaiterPass123!").status_code == 403

    # Admin generates a one-time pairing code
    code_res = client.post(
        "/api/security/pairing-codes",
        headers=_auth(admin_token),
        json={"device_name": "Alice Phone", "expires_minutes": 15},
    )
    assert code_res.status_code == 201
    code = code_res.json()["code"]

    # Smartphone redeems the code once
    pair_res = phone_client.post("/api/security/pair", json={"code": code})
    assert pair_res.status_code == 201
    device_id = pair_res.json()["device_id"]
    device_token = pair_res.json()["device_token"]

    # Reusing the same one-time code fails -> 400
    assert phone_client.post("/api/security/pair", json={"code": code}).status_code == 400

    # Smartphone status check reports authorized & network allowed
    chk = phone_client.get("/api/security/device-status", headers={"X-Device-Token": device_token}).json()
    assert chk["authorized"] is True
    assert chk["device_name"] == "Alice Phone"
    assert chk["network_allowed"] is True
    assert chk["client_ip"] == "10.86.105.50"

    # Waiter on authorized Wi-Fi with authorized phone can log in
    ok_login = _login(phone_client, "w_feat", "WaiterPass123!", headers={"X-Device-Token": device_token})
    assert ok_login.status_code == 200

    # Same authorized phone on a DIFFERENT IP (outside subnet) is blocked -> 403
    outside_client = TestClient(app, client=("203.0.113.10", 54321))
    assert _login(outside_client, "w_feat", "WaiterPass123!", headers={"X-Device-Token": device_token}).status_code == 403

    # Admin revokes the smartphone -> login blocked again (403)
    revoke_res = client.delete(f"/api/security/devices/{device_id}", headers=_auth(admin_token))
    assert revoke_res.status_code == 200
    assert revoke_res.json()["is_active"] is False
    assert _login(phone_client, "w_feat", "WaiterPass123!", headers={"X-Device-Token": device_token}).status_code == 403


def test_admin_can_edit_staff_name_and_role(client):
    waiter_id, _ = _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]
    admin_id = client.get("/api/auth/me", headers=_auth(admin_token)).json()["id"]

    # Waiter cannot edit staff -> 403
    assert (
        client.patch(
            f"/api/auth/users/{waiter_id}",
            headers=_auth(waiter_token),
            json={"full_name": "Hacked", "role_name": "admin"},
        ).status_code
        == 403
    )

    # Admin updates waiter name and role to captain
    upd = client.patch(
        f"/api/auth/users/{waiter_id}",
        headers=_auth(admin_token),
        json={"full_name": "Alice Captain", "role_name": "captain"},
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Alice Captain"
    assert upd.json()["role"]["name"] == "captain"

    # Unknown role -> 400; missing user -> 404
    assert (
        client.patch(
            f"/api/auth/users/{waiter_id}",
            headers=_auth(admin_token),
            json={"full_name": "Alice", "role_name": "invalid_role"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            "/api/auth/users/9999",
            headers=_auth(admin_token),
            json={"full_name": "Nobody", "role_name": "waiter"},
        ).status_code
        == 404
    )

    # Admin cannot remove own admin role -> 400
    assert (
        client.patch(
            f"/api/auth/users/{admin_id}",
            headers=_auth(admin_token),
            json={"full_name": "Test Admin", "role_name": "waiter"},
        ).status_code
        == 400
    )


def test_waiter_offline_break_tracking_and_admin_view(client):
    _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]

    # Initially online, 0 breaks
    init_hours = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert init_hours["active_break_started_at"] is None
    assert init_hours["break_count_today"] == 0

    # Waiter goes offline (starts break)
    off_res = client.patch(
        "/api/auth/me/availability",
        headers=_auth(waiter_token),
        json={"is_available": False},
    )
    assert off_res.status_code == 200
    assert off_res.json()["is_available"] is False

    # Waiter & Admin both see active break
    w_during = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert w_during["active_break_started_at"] is not None
    assert w_during["break_count_today"] == 1

    admin_rows = client.get("/api/admin/work-hours", headers=_auth(admin_token)).json()
    w_row = next(r for r in admin_rows if r["username"] == "w_feat")
    assert w_row["is_on_shift"] is True
    assert w_row["is_on_break"] is True
    assert w_row["break_count_today"] == 1

    # Waiter comes back online (ends break)
    on_res = client.patch(
        "/api/auth/me/availability",
        headers=_auth(waiter_token),
        json={"is_available": True},
    )
    assert on_res.status_code == 200
    w_after = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert w_after["active_break_started_at"] is None
    assert w_after["break_count_today"] == 1
    assert len(w_after["recent_breaks"]) == 1
    assert w_after["recent_breaks"][0]["is_active"] is False

    # Waiter goes offline again, then logs out -> closes break & shift cleanly
    client.patch("/api/auth/me/availability", headers=_auth(waiter_token), json={"is_available": False})
    client.post("/api/auth/logout", headers=_auth(waiter_token))

    w_logged_out = client.get("/api/auth/me/work-hours", headers=_auth(waiter_token)).json()
    assert w_logged_out["active_login_at"] is None
    assert w_logged_out["active_break_started_at"] is None
    assert w_logged_out["break_count_today"] == 2


def test_admin_delete_staff_requires_correct_password(client):
    waiter_id, table_id = _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]
    admin_id = client.get("/api/auth/me", headers=_auth(admin_token)).json()["id"]

    # Give waiter a request and break so we verify FK cleanup on deletion
    client.post(
        "/api/waiter-requests",
        headers=_auth(admin_token),
        json={"table_id": table_id, "request_type": "water", "assigned_waiter_id": waiter_id},
    )
    client.patch("/api/auth/me/availability", headers=_auth(waiter_token), json={"is_available": False})

    # Waiter cannot call delete endpoint -> 403
    assert (
        client.post(
            f"/api/auth/users/{waiter_id}/delete",
            headers=_auth(waiter_token),
            json={"admin_password": "WaiterPass123!"},
        ).status_code
        == 403
    )

    # Wrong admin password -> 401 and waiter still exists
    bad_pw = client.post(
        f"/api/auth/users/{waiter_id}/delete",
        headers=_auth(admin_token),
        json={"admin_password": "WrongPassword!"},
    )
    assert bad_pw.status_code == 401
    assert len(client.get("/api/auth/users", headers=_auth(admin_token)).json()) == 2

    # Admin cannot delete own account even with right password -> 400
    self_del = client.post(
        f"/api/auth/users/{admin_id}/delete",
        headers=_auth(admin_token),
        json={"admin_password": "AdminPass123!"},
    )
    assert self_del.status_code == 400

    # Correct admin password deletes waiter and preserves waiter request (detached)
    ok_del = client.post(
        f"/api/auth/users/{waiter_id}/delete",
        headers=_auth(admin_token),
        json={"admin_password": "AdminPass123!"},
    )
    assert ok_del.status_code == 200
    assert ok_del.json()["username"] == "w_feat"
    assert len(client.get("/api/auth/users", headers=_auth(admin_token)).json()) == 1
    reqs = client.get("/api/waiter-requests", headers=_auth(admin_token)).json()
    assert len(reqs) == 1
    assert reqs[0]["assigned_waiter_id"] is None


def test_admin_ui_removed_sections(client):
    staff_html = client.get("/admin/staff.html").text
    req_html = client.get("/admin/requests.html").text
    dev_html = client.get("/admin/devices.html").text
    assert "add-staff-collapse" in staff_html
    assert "delete-staff-modal" in staff_html
    assert "Create Customer Request" not in req_html
    assert "admin-retention-form" in req_html
    assert "Allowed IP Subnets" not in dev_html
    assert "pairing-code-form" in dev_html


def test_global_request_auto_delete_default_and_custom_days(client):
    waiter_id, table_id = _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]

    # Waiter cannot access global admin retention -> 403
    assert client.get("/api/admin/retention", headers=_auth(waiter_token)).status_code == 403
    assert (
        client.patch(
            "/api/admin/retention",
            headers=_auth(waiter_token),
            json={"request_retention_days": 7},
        ).status_code
        == 403
    )

    # Default global auto-delete is 15 days
    init_ret = client.get("/api/admin/retention", headers=_auth(admin_token))
    assert init_ret.status_code == 200
    assert init_ret.json()["request_retention_days"] == 15

    # Invalid values rejected -> 422
    assert (
        client.patch(
            "/api/admin/retention",
            headers=_auth(admin_token),
            json={"request_retention_days": 0},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/admin/retention",
            headers=_auth(admin_token),
            json={"request_retention_days": 366},
        ).status_code
        == 422
    )

    # Seed: 20-day-old completed, 20-day-old cancelled, 20-day-old pending (active!), 5-day-old completed
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        old_done = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=waiter_id,
            request_type="water",
            status="completed",
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=20),
        )
        old_cancel = WaiterRequest(
            table_id=table_id,
            request_type="bill",
            status="cancelled",
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=20),
        )
        old_pending = WaiterRequest(
            table_id=table_id,
            request_type="menu",
            status="pending",
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=20),
        )
        recent_done = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=waiter_id,
            request_type="call_waiter",
            status="completed",
            created_at=now - timedelta(days=5),
            updated_at=now - timedelta(days=5),
        )
        db.add_all([old_done, old_cancel, old_pending, recent_done])
        db.commit()
        keep_pending_id = old_pending.id
        keep_recent_id = recent_done.id
    finally:
        db.close()

    # Fetching admin stats triggers auto-delete at default 15 days
    stats = client.get("/api/admin/stats", headers=_auth(admin_token)).json()
    assert stats["total_requests"] == 2
    remaining = client.get("/api/waiter-requests", headers=_auth(admin_token)).json()
    assert {r["id"] for r in remaining} == {keep_pending_id, keep_recent_id}

    # Lower custom retention to 3 days -> immediately purges the 5-day-old completed request, keeps active pending
    upd = client.patch(
        "/api/admin/retention",
        headers=_auth(admin_token),
        json={"request_retention_days": 3},
    )
    assert upd.status_code == 200
    assert upd.json()["request_retention_days"] == 3
    assert upd.json()["deleted_count"] == 1

    remaining_after = client.get("/api/waiter-requests", headers=_auth(admin_token)).json()
    assert [r["id"] for r in remaining_after] == [keep_pending_id]


def test_admin_reset_daily_call_stats(client):
    waiter_id, table_id = _seed_waiter_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    waiter_token = _login(client, "w_feat", "WaiterPass123!").json()["access_token"]

    # Create 1 call before reset
    client.post(
        "/api/waiter-requests",
        headers=_auth(admin_token),
        json={"table_id": table_id, "request_type": "water", "assigned_waiter_id": waiter_id},
    )
    before = client.get("/api/admin/stats", headers=_auth(admin_token)).json()
    assert before["total_requests"] == 1
    assert before["pending_requests"] == 1
    assert before["stats_reset_at"] is None

    # Non-admin blocked -> 403
    assert client.post("/api/admin/stats/reset", headers=_auth(waiter_token)).status_code == 403

    # Admin resets daily counters -> counts become 0, history row preserved
    reset_res = client.post("/api/admin/stats/reset", headers=_auth(admin_token))
    assert reset_res.status_code == 200
    assert reset_res.json()["status"] == "reset"

    after = client.get("/api/admin/stats", headers=_auth(admin_token)).json()
    assert after["total_requests"] == 0
    assert after["pending_requests"] == 0
    assert after["accepted_requests"] == 0
    assert after["completed_requests"] == 0
    assert after["stats_reset_at"] is not None
    # Past call still safely exists in Waiter Requests history
    assert len(client.get("/api/waiter-requests", headers=_auth(admin_token)).json()) == 1

    # New call after reset increments counter cleanly to 1
    client.post(
        "/api/waiter-requests",
        headers=_auth(admin_token),
        json={"table_id": table_id, "request_type": "bill"},
    )
    after_new = client.get("/api/admin/stats", headers=_auth(admin_token)).json()
    assert after_new["total_requests"] == 1
    assert after_new["pending_requests"] == 1
