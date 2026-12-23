"""Automated tests for Phase A: Settings page, Restaurant Name, Auto-Release Zone on Logout, Reset Password."""

from backend.database import SessionLocal
from backend.models import Role, User, Zone
from backend.services.security import hash_password


def _login(client, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_captain_and_zone():
    db = SessionLocal()
    try:
        cap_role = db.query(Role).filter_by(name="captain").one()
        cap = User(
            username="cap_a",
            full_name="Captain Alpha",
            password_hash=hash_password("OldPass123!"),
            role_id=cap_role.id,
            is_active=True,
            is_available=True,
        )
        zone = Zone(name="Zone 1", is_active=True)
        db.add_all([cap, zone])
        db.commit()
        return cap.id, zone.id
    finally:
        db.close()


def test_settings_page_and_branding(client):
    _seed_captain_and_zone()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    cap_token = _login(client, "cap_a", "OldPass123!").json()["access_token"]

    assert client.get("/admin/settings.html").status_code == 200

    # Public branding works without login
    default_brand = client.get("/api/public/branding")
    assert default_brand.status_code == 200
    assert default_brand.json()["restaurant_name"] == "Waiter Calling System"

    # Captain blocked from admin settings -> 403
    assert client.get("/api/admin/settings", headers=_auth(cap_token)).status_code == 403
    assert (
        client.patch(
            "/api/admin/settings",
            headers=_auth(cap_token),
            json={"restaurant_name": "Hacked", "auto_release_zone_on_logout": False},
        ).status_code
        == 403
    )

    # Admin updates restaurant name
    upd = client.patch(
        "/api/admin/settings",
        headers=_auth(admin_token),
        json={"restaurant_name": "Spice Garden", "auto_release_zone_on_logout": True},
    )
    assert upd.status_code == 200
    assert upd.json()["restaurant_name"] == "Spice Garden"
    assert client.get("/api/public/branding").json()["restaurant_name"] == "Spice Garden"


def test_auto_release_zone_on_logout_toggle(client):
    cap_id, zone_id = _seed_captain_and_zone()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    cap_token = _login(client, "cap_a", "OldPass123!").json()["access_token"]

    # Default is auto_release_zone_on_logout = True
    assert client.post(f"/api/zones/{zone_id}/claim", headers=_auth(cap_token)).status_code == 200
    logout_1 = client.post("/api/auth/logout", headers=_auth(cap_token))
    assert logout_1.status_code == 200
    assert logout_1.json()["released_zones"] == 1
    assert client.get("/api/zones", headers=_auth(admin_token)).json()[0]["captain_id"] is None

    # Turn OFF auto-release -> logout keeps zone claimed
    client.patch(
        "/api/admin/settings",
        headers=_auth(admin_token),
        json={"restaurant_name": "Waiter Calling System", "auto_release_zone_on_logout": False},
    )
    cap_token_2 = _login(client, "cap_a", "OldPass123!").json()["access_token"]
    assert client.post(f"/api/zones/{zone_id}/claim", headers=_auth(cap_token_2)).status_code == 200
    logout_2 = client.post("/api/auth/logout", headers=_auth(cap_token_2))
    assert logout_2.status_code == 200
    assert logout_2.json()["released_zones"] == 0
    assert client.get("/api/zones", headers=_auth(admin_token)).json()[0]["captain_id"] == cap_id


def test_admin_reset_staff_password(client):
    cap_id, _ = _seed_captain_and_zone()
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]
    cap_token = _login(client, "cap_a", "OldPass123!").json()["access_token"]

    # Captain blocked -> 403
    assert (
        client.post(
            f"/api/auth/users/{cap_id}/reset-password",
            headers=_auth(cap_token),
            json={"admin_password": "OldPass123!", "new_password": "NewPassword123!"},
        ).status_code
        == 403
    )

    # Wrong admin password -> 401
    assert (
        client.post(
            f"/api/auth/users/{cap_id}/reset-password",
            headers=_auth(admin_token),
            json={"admin_password": "WrongAdminPassword", "new_password": "NewPassword123!"},
        ).status_code
        == 401
    )

    # Too short new password -> 422
    assert (
        client.post(
            f"/api/auth/users/{cap_id}/reset-password",
            headers=_auth(admin_token),
            json={"admin_password": "AdminPass123!", "new_password": "123"},
        ).status_code
        == 422
    )

    # Correct admin password resets captain password
    ok = client.post(
        f"/api/auth/users/{cap_id}/reset-password",
        headers=_auth(admin_token),
        json={"admin_password": "AdminPass123!", "new_password": "BrandNewPassword9!"},
    )
    assert ok.status_code == 200
    assert _login(client, "cap_a", "OldPass123!").status_code == 401
    assert _login(client, "cap_a", "BrandNewPassword9!").status_code == 200
