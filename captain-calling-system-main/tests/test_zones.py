"""Automated tests for Zones, Tables CRUD, atomic FCFS claiming, and ESP32 zone routing."""

from backend.config import get_settings
from backend.database import SessionLocal
from backend.models import Role, User
from backend.services.security import hash_password

TEST_DEVICE_KEY = "zones-esp32-key-1234"


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_captains():
    db = SessionLocal()
    try:
        cap_role = db.query(Role).filter_by(name="captain").one()
        c1 = User(
            username="cap1",
            full_name="Captain One",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        c2 = User(
            username="cap2",
            full_name="Captain Two",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        db.add_all([c1, c2])
        db.commit()
        return c1.id, c2.id
    finally:
        db.close()


def test_admin_zone_and_table_crud(client):
    _seed_captains()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap_token = _login(client, "cap1", "CapPass123!")

    # Captain cannot create zones or tables -> 403
    assert client.post("/api/zones", headers=_auth(cap_token), json={"name": "Zone X"}).status_code == 403
    assert client.post("/api/tables", headers=_auth(cap_token), json={"table_number": "T9"}).status_code == 403

    # Admin creates Zone 1 & Zone 2
    z1 = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 1"})
    z2 = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 2"})
    assert z1.status_code == 201 and z2.status_code == 201
    z1_id, z2_id = z1.json()["id"], z2.json()["id"]

    # Duplicate zone name -> 409
    assert client.post("/api/zones", headers=_auth(admin_token), json={"name": "zone 1"}).status_code == 409

    # Admin renames Zone 2 -> Patio
    ren = client.patch(f"/api/zones/{z2_id}", headers=_auth(admin_token), json={"name": "Patio"})
    assert ren.status_code == 200
    assert ren.json()["name"] == "Patio"

    # Admin adds Table T10 in Zone 1, then moves it to Patio
    t = client.post(
        "/api/tables",
        headers=_auth(admin_token),
        json={"table_number": "t10", "capacity": 6, "zone_id": z1_id},
    )
    assert t.status_code == 201
    assert t.json()["table_number"] == "T10"
    t_id = t.json()["id"]

    moved = client.patch(f"/api/tables/{t_id}", headers=_auth(admin_token), json={"zone_id": z2_id})
    assert moved.status_code == 200
    assert moved.json()["zone_id"] == z2_id

    # Admin deletes Patio -> T10 is detached (zone_id=None), not lost
    assert client.delete(f"/api/zones/{z2_id}", headers=_auth(admin_token)).status_code == 200
    tables = client.get("/api/tables", headers=_auth(admin_token)).json()
    assert tables[0]["table_number"] == "T10"
    assert tables[0]["zone_id"] is None


def test_fcfs_zone_claiming_and_esp32_auto_routing(client, monkeypatch):
    monkeypatch.setenv("DEVICE_API_KEY", TEST_DEVICE_KEY)
    get_settings.cache_clear()

    cap1_id, cap2_id = _seed_captains()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap1_token = _login(client, "cap1", "CapPass123!")
    cap2_token = _login(client, "cap2", "CapPass123!")

    z1_id = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 1"}).json()["id"]
    z2_id = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 2"}).json()["id"]
    client.post("/api/tables", headers=_auth(admin_token), json={"table_number": "T1", "zone_id": z1_id})
    client.post("/api/tables", headers=_auth(admin_token), json={"table_number": "T2", "zone_id": z2_id})

    with (
        client.websocket_connect(f"/ws/events?token={admin_token}") as ws_admin,
        client.websocket_connect(f"/ws/events?token={cap2_token}") as ws_cap2,
    ):
        assert ws_admin.receive_json()["event"] == "connected"
        assert ws_cap2.receive_json()["event"] == "connected"

        # Captain 1 claims Zone 2 first (FCFS)
        c1_claim = client.post(f"/api/zones/{z2_id}/claim", headers=_auth(cap1_token))
        assert c1_claim.status_code == 200
        assert c1_claim.json()["captain_id"] == cap1_id
        assert ws_admin.receive_json()["event"] == "zone_updated"
        assert ws_cap2.receive_json()["event"] == "zone_updated"

        # Captain 2 CANNOT claim Zone 2 -> 409 Conflict
        c2_blocked = client.post(f"/api/zones/{z2_id}/claim", headers=_auth(cap2_token))
        assert c2_blocked.status_code == 409
        assert "Captain One" in c2_blocked.json()["detail"]

        # Captain 2 CAN claim free Zone 1
        c2_ok = client.post(f"/api/zones/{z1_id}/claim", headers=_auth(cap2_token))
        assert c2_ok.status_code == 200
        assert c2_ok.json()["captain_id"] == cap2_id
        ws_admin.receive_json()
        ws_cap2.receive_json()

        # Captain 2 cannot release Captain 1's zone -> 403
        assert client.post(f"/api/zones/{z2_id}/release", headers=_auth(cap2_token)).status_code == 403

        # ESP32 call from Table T2 (Zone 2) auto-assigns to Captain 1!
        esp_call = client.post(
            "/api/devices/call",
            headers={"X-Device-Key": TEST_DEVICE_KEY},
            json={"table_number": "T2", "request_type": "bill"},
        )
        assert esp_call.status_code == 201
        assert esp_call.json()["assigned_waiter_id"] == cap1_id

        # Captain 1 releases Zone 2 -> Captain 2 can now claim it
        assert client.post(f"/api/zones/{z2_id}/release", headers=_auth(cap1_token)).status_code == 200
        assert client.post(f"/api/zones/{z2_id}/claim", headers=_auth(cap2_token)).status_code == 200

        # Admin deleting Captain 2 releases all of Captain 2's zones automatically
        del_res = client.post(
            f"/api/auth/users/{cap2_id}/delete",
            headers=_auth(admin_token),
            json={"admin_password": "AdminPass123!"},
        )
        assert del_res.status_code == 200
        zones_after = client.get("/api/zones", headers=_auth(admin_token)).json()
        assert all(z["captain_id"] is None for z in zones_after)


def test_bulk_create_tables_and_bulk_assign_zone(client):
    _seed_captains()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap_token = _login(client, "cap1", "CapPass123!")

    # Captain blocked -> 403
    assert client.post("/api/tables/bulk", headers=_auth(cap_token), json={"count": 3}).status_code == 403

    # Create 5 tables at once -> T1..T5
    res = client.post("/api/tables/bulk", headers=_auth(admin_token), json={"count": 5, "capacity": 4})
    assert res.status_code == 201
    created = res.json()
    assert [t["table_number"] for t in created] == ["T1", "T2", "T3", "T4", "T5"]

    # Create 2 more -> continues cleanly as T6, T7
    res2 = client.post("/api/tables/bulk", headers=_auth(admin_token), json={"count": 2, "capacity": 6})
    assert res2.status_code == 201
    assert [t["table_number"] for t in res2.json()] == ["T6", "T7"]

    # Create Zone 1 and Zone 2
    z1_id = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 1"}).json()["id"]
    z2_id = client.post("/api/zones", headers=_auth(admin_token), json={"name": "Zone 2"}).json()["id"]

    # Bulk assign T1, T2, T3 to Zone 1 and T4, T5 to Zone 2
    assign_1 = client.post(
        "/api/tables/bulk-assign",
        headers=_auth(admin_token),
        json={"table_ids": [created[0]["id"], created[1]["id"], created[2]["id"]], "zone_id": z1_id},
    )
    assert assign_1.status_code == 200
    assert all(t["zone_id"] == z1_id for t in assign_1.json())

    assign_2 = client.post(
        "/api/tables/bulk-assign",
        headers=_auth(admin_token),
        json={"table_ids": [created[3]["id"], created[4]["id"]], "zone_id": z2_id},
    )
    assert assign_2.status_code == 200
    assert all(t["zone_id"] == z2_id for t in assign_2.json())

    zones = {z["id"]: z for z in client.get("/api/zones", headers=_auth(admin_token)).json()}
    assert [t["table_number"] for t in zones[z1_id]["tables"]] == ["T1", "T2", "T3"]
    assert [t["table_number"] for t in zones[z2_id]["tables"]] == ["T4", "T5"]
