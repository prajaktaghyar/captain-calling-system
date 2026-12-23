"""Automated API tests for Phase 1 (health, login, JWT auth, RBAC, validation)."""


def _login(client, username: str, password: str):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_root_and_health_check(client):
    portal_res = client.get("/")
    assert portal_res.status_code == 200
    assert "Admin Dashboard" in portal_res.text
    assert "Captain Dashboard" in portal_res.text
    assert "POS System" not in portal_res.text
    assert "Kitchen Display" not in portal_res.text

    info_res = client.get("/api/info")
    assert info_res.status_code == 200
    assert info_res.json()["phase"] == 5
    assert info_res.json()["admin_dashboard"] == "/admin/"
    assert info_res.json()["captain_dashboard"] == "/captain/"
    assert "pos_system" not in info_res.json()
    assert "kitchen_display" not in info_res.json()
    assert info_res.json()["websocket"] == "/ws/events"

    # Old /waiter/ bookmark redirects cleanly to /captain/
    redir = client.get("/waiter/", follow_redirects=False)
    assert redir.status_code == 307
    assert redir.headers["location"] == "/captain/"

    health_res = client.get("/api/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok", "database": "connected"}


def test_admin_login_success_and_me(client):
    login_res = _login(client, "admin_test", "AdminPass123!")
    assert login_res.status_code == 200
    data = login_res.json()
    assert data["token_type"] == "bearer"
    assert data["user"]["username"] == "admin_test"
    assert data["user"]["role"]["name"] == "admin"
    assert "password_hash" not in data["user"]

    me_res = client.get("/api/auth/me", headers=_auth_header(data["access_token"]))
    assert me_res.status_code == 200
    assert me_res.json()["username"] == "admin_test"


def test_oauth2_form_token_endpoint(client):
    res = client.post(
        "/api/auth/token",
        data={"username": "admin_test", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    assert "access_token" in res.json()


def test_login_wrong_password_fails(client):
    res = _login(client, "admin_test", "WrongPassword")
    assert res.status_code == 401
    assert "Incorrect username or password" in res.json()["detail"]


def test_protected_endpoint_requires_token(client):
    res = client.get("/api/auth/me")
    assert res.status_code == 401


def test_invalid_token_rejected(client):
    res = client.get("/api/auth/me", headers=_auth_header("not-a-valid-token"))
    assert res.status_code == 401


def test_admin_can_create_waiter_and_waiter_is_blocked_from_admin_routes(client):
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]

    create_res = client.post(
        "/api/auth/users",
        headers=_auth_header(admin_token),
        json={
            "username": "waiter1",
            "full_name": "Alice Waiter",
            "email": "alice@test.local",
            "password": "WaiterPassword123!",
            "role_name": "waiter",
        },
    )
    assert create_res.status_code == 201
    assert create_res.json()["role"]["name"] == "waiter"
    assert "password_hash" not in create_res.json()

    # Admin can list users
    list_res = client.get("/api/auth/users", headers=_auth_header(admin_token))
    assert list_res.status_code == 200
    assert len(list_res.json()) == 2

    # Waiter can log in and view /me and /roles
    waiter_token = _login(client, "waiter1", "WaiterPassword123!").json()["access_token"]
    assert client.get("/api/auth/me", headers=_auth_header(waiter_token)).status_code == 200
    assert client.get("/api/auth/roles", headers=_auth_header(waiter_token)).status_code == 200

    # Waiter is forbidden from admin-only endpoints (RBAC)
    assert client.get("/api/auth/users", headers=_auth_header(waiter_token)).status_code == 403
    denied_create = client.post(
        "/api/auth/users",
        headers=_auth_header(waiter_token),
        json={
            "username": "pos1",
            "full_name": "Bob POS",
            "password": "PosPassword123!",
            "role_name": "pos",
        },
    )
    assert denied_create.status_code == 403


def test_duplicate_username_and_validation_errors(client):
    admin_token = _login(client, "admin_test", "AdminPass123!").json()["access_token"]

    # Duplicate username -> 409 Conflict
    dup_res = client.post(
        "/api/auth/users",
        headers=_auth_header(admin_token),
        json={
            "username": "admin_test",
            "full_name": "Duplicate Admin",
            "password": "ValidPassword123!",
            "role_name": "waiter",
        },
    )
    assert dup_res.status_code == 409

    # Short password -> 422 Validation Error
    short_pw_res = client.post(
        "/api/auth/users",
        headers=_auth_header(admin_token),
        json={
            "username": "waiter2",
            "full_name": "Short Password",
            "password": "123",
            "role_name": "waiter",
        },
    )
    assert short_pw_res.status_code == 422

    # Unknown role -> 400 Bad Request
    bad_role_res = client.post(
        "/api/auth/users",
        headers=_auth_header(admin_token),
        json={
            "username": "waiter3",
            "full_name": "Bad Role",
            "password": "ValidPassword123!",
            "role_name": "manager_unknown",
        },
    )
    assert bad_role_res.status_code == 400

    # Invalid email format -> 422 Validation Error
    bad_email_res = client.post(
        "/api/auth/users",
        headers=_auth_header(admin_token),
        json={
            "username": "waiter4",
            "full_name": "Bad Email",
            "email": "not-an-email",
            "password": "ValidPassword123!",
            "role_name": "waiter",
        },
    )
    assert bad_email_res.status_code == 422
