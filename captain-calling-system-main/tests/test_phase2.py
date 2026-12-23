"""Automated tests for Waiter Requests, availability, admin stats, and frontend routes."""

from backend.database import SessionLocal
from backend.models import RestaurantTable, Role, User
from backend.services.security import hash_password


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_phase2_data():
    db = SessionLocal()
    try:
        waiter_role = db.query(Role).filter_by(name="waiter").one()

        waiter_a = User(
            username="waiter_a",
            full_name="Waiter Alpha",
            password_hash=hash_password("WaiterPass123!"),
            role_id=waiter_role.id,
            is_active=True,
            is_available=True,
        )
        waiter_b = User(
            username="waiter_b",
            full_name="Waiter Beta",
            password_hash=hash_password("WaiterPass123!"),
            role_id=waiter_role.id,
            is_active=True,
            is_available=True,
        )
        table1 = RestaurantTable(table_number="T1", capacity=4, status="available")
        table2 = RestaurantTable(table_number="T2", capacity=2, status="available")
        db.add_all([waiter_a, waiter_b, table1, table2])
        db.commit()
        return {
            "waiter_a_id": waiter_a.id,
            "waiter_b_id": waiter_b.id,
            "table1_id": table1.id,
            "table2_id": table2.id,
        }
    finally:
        db.close()


def test_frontend_pages_and_local_bootstrap_served(client):
    admin_page = client.get("/admin/")
    assert admin_page.status_code == 200
    assert "Zones &amp; Attending Captains" in admin_page.text

    for subpage in ("/admin/staff.html", "/admin/requests.html", "/admin/devices.html"):
        res = client.get(subpage)
        assert res.status_code == 200

    captain_page = client.get("/captain/")
    assert captain_page.status_code == 200
    assert "Captain Dashboard" in captain_page.text
    assert "First Come, First Served" in captain_page.text

    assert client.get("/pos/").status_code == 404
    assert client.get("/kitchen/").status_code == 404
    assert client.get("/api/menu").status_code == 404
    assert client.get("/api/orders").status_code == 404
    assert client.get("/api/admin/orders").status_code == 404

    css_res = client.get("/static/vendor/bootstrap.min.css")
    assert css_res.status_code == 200
    js_res = client.get("/static/vendor/bootstrap.bundle.min.js")
    assert js_res.status_code == 200


def test_waiter_availability_and_waiters_list(client):
    _seed_phase2_data()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_token = _login(client, "waiter_a", "WaiterPass123!")

    # Initially 2 waiters available
    waiters_res = client.get("/api/auth/waiters", headers=_headers(admin_token))
    assert waiters_res.status_code == 200
    assert len(waiters_res.json()) == 2
    assert all(w["is_available"] is True for w in waiters_res.json())

    # Waiter sets self to busy
    patch_res = client.patch(
        "/api/auth/me/availability",
        headers=_headers(waiter_token),
        json={"is_available": False},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_available"] is False

    # Admin stats reflects 1 available waiter
    stats_res = client.get("/api/admin/stats", headers=_headers(admin_token))
    assert stats_res.status_code == 200
    assert stats_res.json()["available_waiters"] == 1


def test_waiter_request_full_lifecycle_and_rbac(client):
    ids = _seed_phase2_data()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_a_token = _login(client, "waiter_a", "WaiterPass123!")
    waiter_b_token = _login(client, "waiter_b", "WaiterPass123!")

    # Tables endpoint works
    tables_res = client.get("/api/tables", headers=_headers(admin_token))
    assert tables_res.status_code == 200
    assert [t["table_number"] for t in tables_res.json()] == ["T1", "T2"]

    # Create invalid request type -> 422
    bad_type = client.post(
        "/api/waiter-requests",
        headers=_headers(admin_token),
        json={"table_id": ids["table1_id"], "request_type": "invalid_type"},
    )
    assert bad_type.status_code == 422

    # Assign to admin (not a waiter/captain) -> 400
    admin_id = client.get("/api/auth/me", headers=_headers(admin_token)).json()["id"]
    bad_assign = client.post(
        "/api/waiter-requests",
        headers=_headers(admin_token),
        json={
            "table_id": ids["table1_id"],
            "request_type": "water",
            "assigned_waiter_id": admin_id,
        },
    )
    assert bad_assign.status_code == 400

    # Create assigned request for waiter A
    r1 = client.post(
        "/api/waiter-requests",
        headers=_headers(admin_token),
        json={
            "table_id": ids["table1_id"],
            "request_type": "water",
            "assigned_waiter_id": ids["waiter_a_id"],
            "notes": "Cold water please",
        },
    )
    assert r1.status_code == 201
    r1_id = r1.json()["id"]

    # Create unassigned open request for Table 2
    r2 = client.post(
        "/api/waiter-requests",
        headers=_headers(admin_token),
        json={"table_id": ids["table2_id"], "request_type": "bill"},
    )
    assert r2.status_code == 201
    r2_id = r2.json()["id"]

    # Waiter A sees both (assigned + unassigned pending)
    a_list = client.get("/api/waiter-requests", headers=_headers(waiter_a_token)).json()
    assert {r["id"] for r in a_list} == {r1_id, r2_id}

    # Waiter B sees only the unassigned request (NOT waiter A's)
    b_list = client.get("/api/waiter-requests", headers=_headers(waiter_b_token)).json()
    assert {r["id"] for r in b_list} == {r2_id}

    # Waiter B cannot accept waiter A's request -> 403
    forbidden_accept = client.patch(
        f"/api/waiter-requests/{r1_id}/accept",
        headers=_headers(waiter_b_token),
    )
    assert forbidden_accept.status_code == 403

    # Cannot complete a pending request before accepting -> 400
    bad_complete = client.patch(
        f"/api/waiter-requests/{r1_id}/complete",
        headers=_headers(waiter_a_token),
    )
    assert bad_complete.status_code == 400

    # Waiter A accepts and completes r1
    acc = client.patch(f"/api/waiter-requests/{r1_id}/accept", headers=_headers(waiter_a_token))
    assert acc.status_code == 200
    assert acc.json()["status"] == "accepted"

    # Admin stats reflects 1 pending and 1 accepted request
    stats_after_accept = client.get("/api/admin/stats", headers=_headers(admin_token)).json()
    assert stats_after_accept["pending_requests"] == 1
    assert stats_after_accept["accepted_requests"] == 1

    comp = client.patch(f"/api/waiter-requests/{r1_id}/complete", headers=_headers(waiter_a_token))
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"

    # Waiter B accepts unassigned r2 -> gets assigned to waiter B
    acc_b = client.patch(f"/api/waiter-requests/{r2_id}/accept", headers=_headers(waiter_b_token))
    assert acc_b.status_code == 200
    assert acc_b.json()["assigned_waiter_id"] == ids["waiter_b_id"]

    # Waiter cannot cancel or call admin-only assign -> 403
    assert (
        client.patch(f"/api/waiter-requests/{r2_id}/cancel", headers=_headers(waiter_b_token)).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/waiter-requests/{r2_id}/assign",
            headers=_headers(waiter_b_token),
            json={"waiter_id": ids["waiter_a_id"]},
        ).status_code
        == 403
    )

    # Admin can cancel r2
    cancel_res = client.patch(f"/api/waiter-requests/{r2_id}/cancel", headers=_headers(admin_token))
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"


def test_admin_stats(client):
    ids = _seed_phase2_data()
    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_token = _login(client, "waiter_a", "WaiterPass123!")

    # Waiter is blocked from admin stats
    assert client.get("/api/admin/stats", headers=_headers(waiter_token)).status_code == 403

    # Create 1 pending request
    client.post(
        "/api/waiter-requests",
        headers=_headers(admin_token),
        json={"table_id": ids["table1_id"], "request_type": "menu"},
    )

    stats = client.get("/api/admin/stats", headers=_headers(admin_token)).json()
    assert stats["total_requests"] == 1
    assert stats["pending_requests"] == 1
    assert stats["accepted_requests"] == 0
    assert stats["completed_requests"] == 0
    assert stats["cancelled_requests"] == 0
    assert stats["total_staff"] == 3
    assert stats["available_waiters"] == 2
    assert stats["total_tables"] == 2
