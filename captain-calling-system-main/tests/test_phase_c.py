"""Automated tests for Phase C: Average Response Time & CSV Exports."""

from datetime import datetime, timedelta, timezone
from backend.database import SessionLocal
from backend.models import RestaurantTable, Role, User, WaiterRequest
from backend.services.security import hash_password


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_captain_and_table():
    db = SessionLocal()
    try:
        cap_role = db.query(Role).filter_by(name="captain").one()
        cap = User(
            username="cap_c",
            full_name="Captain Gamma",
            password_hash=hash_password("CapPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        table = RestaurantTable(table_number="T1", capacity=4, status="available")
        db.add_all([cap, table])
        db.commit()
        return cap.id, table.id
    finally:
        db.close()


def test_average_response_time_tracking(client):
    cap_id, table_id = _seed_captain_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap_token = _login(client, "cap_c", "CapPass123!")

    # Create a call and accept it via API so accepted_at is recorded
    req_res = client.post(
        "/api/waiter-requests",
        headers=_auth(admin_token),
        json={"table_id": table_id, "request_type": "water", "assigned_waiter_id": cap_id},
    )
    req_id = req_res.json()["id"]
    acc = client.patch(f"/api/waiter-requests/{req_id}/accept", headers=_auth(cap_token))
    assert acc.status_code == 200
    assert acc.json()["accepted_at"] is not None

    # Set exact timestamps on two calls (20s and 40s -> avg 30.0s)
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        r1 = db.query(WaiterRequest).filter_by(id=req_id).one()
        r1.created_at = now - timedelta(seconds=20)
        r1.accepted_at = now

        r2 = WaiterRequest(
            table_id=table_id,
            assigned_waiter_id=cap_id,
            request_type="bill",
            status="completed",
            created_at=now - timedelta(seconds=40),
            accepted_at=now,
            updated_at=now,
        )
        db.add(r2)
        db.commit()
    finally:
        db.close()

    rows = client.get("/api/admin/work-hours", headers=_auth(admin_token)).json()
    cap_row = next(r for r in rows if r["username"] == "cap_c")
    assert cap_row["accepted_count"] == 2
    assert cap_row["avg_response_seconds"] == 30.0


def test_csv_exports_rbac_and_formula_safety(client):
    cap_id, table_id = _seed_captain_and_table()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    cap_token = _login(client, "cap_c", "CapPass123!")

    # Captain blocked from CSV exports -> 403
    assert client.get("/api/admin/export/attendance.csv", headers=_auth(cap_token)).status_code == 403
    assert client.get("/api/admin/export/requests.csv", headers=_auth(cap_token)).status_code == 403

    # Seed a request with a formula-like note to verify CSV escaping
    client.post(
        "/api/waiter-requests",
        headers=_auth(admin_token),
        json={"table_id": table_id, "request_type": "bill", "assigned_waiter_id": cap_id, "notes": "=SUM(1,2)"},
    )

    att = client.get("/api/admin/export/attendance.csv", headers=_auth(admin_token))
    assert att.status_code == 200
    assert "text/csv" in att.headers["content-type"]
    assert "attendance.csv" in att.headers["content-disposition"]
    assert "username,full_name,role,login_at,logout_at,duration_minutes,status" in att.text
    assert "cap_c" in att.text

    reqs = client.get("/api/admin/export/requests.csv", headers=_auth(admin_token))
    assert reqs.status_code == 200
    assert "text/csv" in reqs.headers["content-type"]
    assert "table_requests.csv" in reqs.headers["content-disposition"]
    assert "'=SUM(1,2)" in reqs.text
    assert "Captain Gamma" in reqs.text
