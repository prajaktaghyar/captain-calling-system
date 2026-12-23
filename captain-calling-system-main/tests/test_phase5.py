"""End-to-end real-time workflow tests for Admin, Waiter, and ESP32 WebSocket flow."""

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.config import get_settings
from backend.database import SessionLocal
from backend.models import RestaurantTable

TEST_DEVICE_KEY = "e2e-esp32-device-key-9876"


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_websocket_rejects_missing_and_invalid_token(client):
    with pytest.raises(WebSocketDisconnect) as exc_missing:
        with client.websocket_connect("/ws/events"):
            pass
    assert exc_missing.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as exc_invalid:
        with client.websocket_connect("/ws/events?token=invalid-token"):
            pass
    assert exc_invalid.value.code == 1008


def test_complete_waiter_calling_realtime_workflow(client, monkeypatch):
    monkeypatch.setenv("DEVICE_API_KEY", TEST_DEVICE_KEY)
    get_settings.cache_clear()

    db = SessionLocal()
    try:
        table = RestaurantTable(table_number="T1", capacity=4, status="available")
        db.add(table)
        db.commit()
    finally:
        db.close()

    # 1. Admin logs in and creates a waiter account
    admin_token = _login(client, "admin_test", "AdminPass123!")
    waiter_res = client.post(
        "/api/auth/users",
        headers=_headers(admin_token),
        json={
            "username": "w_e2e",
            "full_name": "E2E Waiter",
            "email": "waiter@restaurant.local",
            "password": "WaiterPassword123!",
            "role_name": "waiter",
        },
    )
    assert waiter_res.status_code == 201
    waiter_token = _login(client, "w_e2e", "WaiterPassword123!")

    # 2. Admin & Waiter connect to /ws/events simultaneously
    with (
        client.websocket_connect(f"/ws/events?token={admin_token}") as ws_admin,
        client.websocket_connect(f"/ws/events?token={waiter_token}") as ws_waiter,
    ):
        assert ws_admin.receive_json()["event"] == "connected"
        assert ws_waiter.receive_json()["event"] == "connected"

        ws_waiter.send_text("ping")
        assert ws_waiter.receive_json() == {"event": "pong"}

        # 3. Waiter marks self busy -> Admin receives availability_updated
        assert (
            client.patch(
                "/api/auth/me/availability",
                headers=_headers(waiter_token),
                json={"is_available": False},
            ).status_code
            == 200
        )
        assert ws_admin.receive_json()["event"] == "availability_updated"

        # 4. ESP32 button pressed for Table T1 -> Admin & Waiter notified instantly
        esp_headers = {"X-Device-Key": TEST_DEVICE_KEY}
        call_res = client.post(
            "/api/devices/call",
            headers=esp_headers,
            json={"table_number": "T1", "request_type": "call_waiter"},
        )
        assert call_res.status_code == 201
        req_id = call_res.json()["id"]

        assert ws_admin.receive_json()["action"] == "created"
        waiter_evt = ws_waiter.receive_json()
        assert waiter_evt["event"] == "waiter_request_updated"
        assert waiter_evt["action"] == "created"

        # 5. Waiter accepts -> ESP32 status becomes "accepted"
        assert (
            client.patch(f"/api/waiter-requests/{req_id}/accept", headers=_headers(waiter_token)).status_code
            == 200
        )
        assert ws_admin.receive_json()["action"] == "accepted"
        assert ws_waiter.receive_json()["action"] == "accepted"
        assert client.get("/api/devices/tables/T1/status", headers=esp_headers).json()["latest_status"] == "accepted"

        # 6. Waiter completes -> ESP32 status becomes "completed"
        assert (
            client.patch(f"/api/waiter-requests/{req_id}/complete", headers=_headers(waiter_token)).status_code
            == 200
        )
        assert ws_admin.receive_json()["action"] == "completed"
        assert ws_waiter.receive_json()["action"] == "completed"
        assert client.get("/api/devices/tables/T1/status", headers=esp_headers).json()["latest_status"] == "completed"

    # 7. Final Admin stats check
    stats = client.get("/api/admin/stats", headers=_headers(admin_token)).json()
    assert stats["total_requests"] == 1
    assert stats["pending_requests"] == 0
    assert stats["accepted_requests"] == 0
    assert stats["completed_requests"] == 1
    assert stats["available_waiters"] == 0
    assert stats["total_tables"] == 1
