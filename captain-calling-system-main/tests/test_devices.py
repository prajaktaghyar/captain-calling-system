"""Automated tests for ESP32 device integration (/api/devices/*)."""

from backend.config import get_settings
from backend.database import SessionLocal
from backend.models import RestaurantTable, Role, User
from backend.services.security import hash_password

TEST_DEVICE_KEY = "esp32-test-device-key-secret-123"


def _set_device_key(monkeypatch, value: str | None):
    # Use empty string rather than delenv so OS env overrides any real .env file on disk.
    monkeypatch.setenv("DEVICE_API_KEY", "" if value is None else value)
    get_settings.cache_clear()


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _seed_table_and_waiter():
    db = SessionLocal()
    try:
        waiter_role = db.query(Role).filter_by(name="waiter").one()
        waiter = User(
            username="waiter_esp",
            full_name="ESP Waiter",
            password_hash=hash_password("WaiterPass123!"),
            role_id=waiter_role.id,
            is_active=True,
            is_available=True,
        )
        table = RestaurantTable(table_number="T1", capacity=4, status="available")
        db.add_all([waiter, table])
        db.commit()
    finally:
        db.close()


def test_device_auth_errors(client, monkeypatch):
    _seed_table_and_waiter()

    # Unconfigured DEVICE_API_KEY -> 503
    _set_device_key(monkeypatch, None)
    unconf_res = client.post(
        "/api/devices/call",
        headers={"X-Device-Key": "anything"},
        json={"table_number": "T1", "request_type": "water"},
    )
    assert unconf_res.status_code == 503

    # Missing or wrong key -> 401
    _set_device_key(monkeypatch, TEST_DEVICE_KEY)
    assert (
        client.post(
            "/api/devices/call",
            json={"table_number": "T1", "request_type": "water"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/devices/call",
            headers={"X-Device-Key": "wrong-key"},
            json={"table_number": "T1", "request_type": "water"},
        ).status_code
        == 401
    )


def test_esp32_call_broadcast_duplicate_guard_and_status_lifecycle(client, monkeypatch):
    _seed_table_and_waiter()
    _set_device_key(monkeypatch, TEST_DEVICE_KEY)
    headers = {"X-Device-Key": TEST_DEVICE_KEY}

    # Initial status is idle
    idle_res = client.get("/api/devices/tables/T1/status", headers=headers)
    assert idle_res.status_code == 200
    assert idle_res.json()["latest_status"] == "idle"
    assert idle_res.json()["has_active_request"] is False

    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_token = _login(client, "waiter_esp", "WaiterPass123!")

    with (
        client.websocket_connect(f"/ws/events?token={admin_token}") as ws_admin,
        client.websocket_connect(f"/ws/events?token={waiter_token}") as ws_waiter,
    ):
        assert ws_admin.receive_json()["event"] == "connected"
        assert ws_waiter.receive_json()["event"] == "connected"

        # ESP32 presses "water" button (case-insensitive table number "t1")
        call_res = client.post(
            "/api/devices/call",
            headers=headers,
            json={"table_number": "t1", "request_type": "water"},
        )
        assert call_res.status_code == 201, call_res.text
        req_id = call_res.json()["id"]
        assert call_res.json()["table"]["table_number"] == "T1"
        assert call_res.json()["request_type"] == "water"
        assert call_res.json()["status"] == "pending"

        # Both Admin & Waiter receive instant real-time WebSocket notification
        admin_evt = ws_admin.receive_json()
        waiter_evt = ws_waiter.receive_json()
        assert admin_evt["event"] == "waiter_request_updated"
        assert admin_evt["action"] == "created"
        assert waiter_evt["event"] == "waiter_request_updated"
        assert waiter_evt["request"]["id"] == req_id

        # Duplicate button mash while pending -> 409 Conflict
        dup_res = client.post(
            "/api/devices/call",
            headers=headers,
            json={"table_number": "T1", "request_type": "water"},
        )
        assert dup_res.status_code == 409

        # Different button on same table ("bill") IS allowed
        bill_res = client.post(
            "/api/devices/call",
            headers=headers,
            json={"table_number": "T1", "request_type": "bill"},
        )
        assert bill_res.status_code == 201
        ws_admin.receive_json()
        ws_waiter.receive_json()

        # Unknown table -> 404; invalid request type -> 422
        assert (
            client.post(
                "/api/devices/call",
                headers=headers,
                json={"table_number": "T99", "request_type": "water"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/devices/call",
                headers=headers,
                json={"table_number": "T1", "request_type": "wifi_password"},
            ).status_code
            == 422
        )

        # Waiter accepts the water request -> ESP32 status endpoint reports "accepted"
        assert (
            client.patch(
                f"/api/waiter-requests/{req_id}/accept",
                headers={"Authorization": f"Bearer {waiter_token}"},
            ).status_code
            == 200
        )
        status_res = client.get("/api/devices/tables/T1/status", headers=headers)
        assert status_res.status_code == 200
        assert status_res.json()["latest_request_id"] == req_id
        assert status_res.json()["latest_status"] == "accepted"
        assert status_res.json()["has_active_request"] is True

        # Waiter completes it
        assert (
            client.patch(
                f"/api/waiter-requests/{req_id}/complete",
                headers={"Authorization": f"Bearer {waiter_token}"},
            ).status_code
            == 200
        )
        done_res = client.get("/api/devices/tables/T1/status", headers=headers)
        assert done_res.status_code == 200
        assert done_res.json()["latest_request_id"] == req_id
        assert done_res.json()["latest_status"] == "completed"
        assert done_res.json()["has_active_request"] is False


def test_plug_and_play_auto_discovery_and_admin_assignment(client, monkeypatch):
    _seed_table_and_waiter()
    _set_device_key(monkeypatch, TEST_DEVICE_KEY)
    device_headers = {"X-Device-Key": TEST_DEVICE_KEY}

    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_token = _login(client, "waiter_esp", "WaiterPass123!")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    waiter_headers = {"Authorization": f"Bearer {waiter_token}"}

    # 1. Non-admin cannot access table device management endpoints
    assert client.get("/api/devices/admin", headers=waiter_headers).status_code == 403

    # 2. Brand-new ESP32 sends heartbeat (lowercase MAC normalized to uppercase)
    hb = client.post(
        "/api/devices/heartbeat",
        headers=device_headers,
        json={"device_uid": "a4:cf:12:34:56:01", "firmware_version": "2.0"},
    )
    assert hb.status_code == 200, hb.text
    assert hb.json()["device_uid"] == "A4:CF:12:34:56:01"
    assert hb.json()["assigned"] is False
    assert hb.json()["latest_status"] == "unassigned"

    # 3. Pressing a button before assignment returns 409 and records last_button_type
    unassigned_call = client.post(
        "/api/devices/call",
        headers=device_headers,
        json={"device_uid": "A4:CF:12:34:56:01", "request_type": "bill"},
    )
    assert unassigned_call.status_code == 409
    assert "not assigned" in unassigned_call.json()["detail"].lower()

    # 4. Admin sees the auto-discovered device and assigns it to T1
    listed = client.get("/api/devices/admin", headers=admin_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    dev = listed.json()[0]
    assert dev["device_uid"] == "A4:CF:12:34:56:01"
    assert dev["is_online"] is True
    assert dev["last_button_type"] == "bill"
    assert dev["table_id"] is None

    db = SessionLocal()
    try:
        table_t1 = db.query(RestaurantTable).filter_by(table_number="T1").one()
        t1_id = table_t1.id
    finally:
        db.close()

    assigned = client.patch(
        f"/api/devices/admin/{dev['id']}",
        headers=admin_headers,
        json={"label": "Window Box", "table_id": t1_id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["table_number"] == "T1"
    assert assigned.json()["label"] == "Window Box"

    # 5. Same ESP32 presses water button -> creates real call for Table T1
    call_res = client.post(
        "/api/devices/call",
        headers=device_headers,
        json={"device_uid": "A4:CF:12:34:56:01", "request_type": "water"},
    )
    assert call_res.status_code == 201, call_res.text
    req_id = call_res.json()["id"]
    assert call_res.json()["table"]["table_number"] == "T1"
    assert call_res.json()["request_type"] == "water"

    # 6. Heartbeat now reports assigned table and live request status
    hb2 = client.post(
        "/api/devices/heartbeat",
        headers=device_headers,
        json={"device_uid": "A4:CF:12:34:56:01"},
    )
    assert hb2.status_code == 200
    assert hb2.json()["assigned"] is True
    assert hb2.json()["table_number"] == "T1"
    assert hb2.json()["latest_status"] == "pending"
    assert hb2.json()["has_active_request"] is True

    # Captain accepts -> heartbeat and by-uid status both report "accepted"
    assert client.patch(f"/api/waiter-requests/{req_id}/accept", headers=waiter_headers).status_code == 200
    hb3 = client.post(
        "/api/devices/heartbeat",
        headers=device_headers,
        json={"device_uid": "A4:CF:12:34:56:01"},
    )
    assert hb3.json()["latest_status"] == "accepted"
    by_uid = client.get("/api/devices/by-uid/a4:cf:12:34:56:01/status", headers=device_headers)
    assert by_uid.status_code == 200
    assert by_uid.json()["latest_status"] == "accepted"

    # 7. Admin manually adds a spare box and assigns it to T1 -> old box auto-unlinked
    spare = client.post(
        "/api/devices/admin",
        headers=admin_headers,
        json={"device_uid": "aa:bb:cc:dd:ee:02", "label": "Spare Box", "table_id": t1_id},
    )
    assert spare.status_code == 201, spare.text
    assert spare.json()["table_number"] == "T1"

    after = {d["device_uid"]: d for d in client.get("/api/devices/admin", headers=admin_headers).json()}
    assert after["A4:CF:12:34:56:01"]["table_id"] is None
    assert after["AA:BB:CC:DD:EE:02"]["table_number"] == "T1"

    # 8. Admin can unassign (table_id: null) and delete a device
    unassign = client.patch(
        f"/api/devices/admin/{spare.json()['id']}",
        headers=admin_headers,
        json={"table_id": None},
    )
    assert unassign.status_code == 200
    assert unassign.json()["table_id"] is None

    deleted = client.delete(f"/api/devices/admin/{dev['id']}", headers=admin_headers)
    assert deleted.status_code == 200
    remaining_uids = [d["device_uid"] for d in client.get("/api/devices/admin", headers=admin_headers).json()]
    assert remaining_uids == ["AA:BB:CC:DD:EE:02"]


def test_device_call_requires_uid_or_table_number(client, monkeypatch):
    _set_device_key(monkeypatch, TEST_DEVICE_KEY)
    res = client.post(
        "/api/devices/call",
        headers={"X-Device-Key": TEST_DEVICE_KEY},
        json={"request_type": "water"},
    )
    assert res.status_code == 422


def test_zone_targeted_websocket_notifications_only_reach_assigned_captain(client, monkeypatch):
    from backend.models import Zone

    _set_device_key(monkeypatch, TEST_DEVICE_KEY)
    device_headers = {"X-Device-Key": TEST_DEVICE_KEY}

    db = SessionLocal()
    try:
        cap_role = db.query(Role).filter_by(name="captain").one()
        cap1 = User(
            username="cap_zone1",
            full_name="Captain One",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        cap2 = User(
            username="cap_zone2",
            full_name="Captain Two",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        db.add_all([cap1, cap2])
        db.flush()

        zone1 = Zone(name="Zone 1", captain_id=cap1.id)
        zone2 = Zone(name="Zone 2", captain_id=cap2.id)
        zone3 = Zone(name="Zone 3", captain_id=None)
        db.add_all([zone1, zone2, zone3])
        db.flush()

        t1 = RestaurantTable(table_number="T1", capacity=4, zone_id=zone1.id)
        t2 = RestaurantTable(table_number="T2", capacity=4, zone_id=zone2.id)
        t3 = RestaurantTable(table_number="T3", capacity=4, zone_id=zone3.id)
        db.add_all([t1, t2, t3])
        db.commit()
        cap1_id, cap2_id = cap1.id, cap2.id
    finally:
        db.close()

    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap1_token = _login(client, "cap_zone1", "CapPass123!")
    cap2_token = _login(client, "cap_zone2", "CapPass123!")

    with (
        client.websocket_connect(f"/ws/events?token={admin_token}") as ws_admin,
        client.websocket_connect(f"/ws/events?token={cap1_token}") as ws_cap1,
        client.websocket_connect(f"/ws/events?token={cap2_token}") as ws_cap2,
    ):
        assert ws_admin.receive_json()["event"] == "connected"
        assert ws_cap1.receive_json()["event"] == "connected"
        assert ws_cap2.receive_json()["event"] == "connected"

        # 1. Table T1 (Zone 1 -> Captain 1) calls water.
        r1 = client.post(
            "/api/devices/call",
            headers=device_headers,
            json={"table_number": "T1", "request_type": "water"},
        )
        assert r1.status_code == 201
        r1_id = r1.json()["id"]
        assert r1.json()["assigned_waiter_id"] == cap1_id

        # Admin and Captain 1 receive it immediately.
        assert ws_admin.receive_json()["request"]["id"] == r1_id
        assert ws_cap1.receive_json()["request"]["id"] == r1_id

        # 2. Table T2 (Zone 2 -> Captain 2) calls bill.
        #    If Captain 2 had mistakenly received T1's event, its NEXT message would be r1_id, NOT r2_id!
        r2 = client.post(
            "/api/devices/call",
            headers=device_headers,
            json={"table_number": "T2", "request_type": "bill"},
        )
        assert r2.status_code == 201
        r2_id = r2.json()["id"]
        assert r2.json()["assigned_waiter_id"] == cap2_id

        assert ws_admin.receive_json()["request"]["id"] == r2_id
        cap2_evt = ws_cap2.receive_json()
        assert cap2_evt["request"]["id"] == r2_id  # Proves Captain 2 NEVER received T1!

        # 3. Table T3 (Zone 3 -> Unclaimed) calls menu -> BOTH captains receive it.
        r3 = client.post(
            "/api/devices/call",
            headers=device_headers,
            json={"table_number": "T3", "request_type": "menu"},
        )
        assert r3.status_code == 201
        r3_id = r3.json()["id"]
        assert r3.json()["assigned_waiter_id"] is None

        assert ws_admin.receive_json()["request"]["id"] == r3_id
        assert ws_cap1.receive_json()["request"]["id"] == r3_id  # Proves Captain 1 NEVER received T2!
        assert ws_cap2.receive_json()["request"]["id"] == r3_id

    # REST API scoping: Captain 1 sees ONLY T1 (assigned) + T3 (open), NOT T2.
    cap1_reqs = client.get(
        "/api/waiter-requests",
        headers={"Authorization": f"Bearer {cap1_token}"},
    ).json()
    assert {r["id"] for r in cap1_reqs} == {r1_id, r3_id}

    # Captain 2 sees ONLY T2 (assigned) + T3 (open), NOT T1.
    cap2_reqs = client.get(
        "/api/waiter-requests",
        headers={"Authorization": f"Bearer {cap2_token}"},
    ).json()
    assert {r["id"] for r in cap2_reqs} == {r2_id, r3_id}

    # Captain 2 cannot accept Captain 1's zone request -> 403.
    assert (
        client.patch(
            f"/api/waiter-requests/{r1_id}/accept",
            headers={"Authorization": f"Bearer {cap2_token}"},
        ).status_code
        == 403
    )
