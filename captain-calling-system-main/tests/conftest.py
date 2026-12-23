"""Pytest fixtures using an isolated temporary SQLite database.

This lets us test all FastAPI routes, SQLAlchemy models, password hashing,
and role-based access control without modifying your live PostgreSQL database.
"""

import os
from pathlib import Path
import pytest

# Set test environment variables BEFORE importing backend modules.
TEST_DB_PATH = Path(__file__).parent / "test_restaurant.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["SECRET_KEY"] = "test-only-secret-key-at-least-32-chars-long"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"

from fastapi.testclient import TestClient  # noqa: E402
from backend.database import Base, SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import Role, User  # noqa: E402
from backend.services.security import hash_password  # noqa: E402


@pytest.fixture(autouse=True)
def reset_database():
    """Rebuild a clean database and seed roles + one admin before each test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        roles = {
            "admin": Role(name="admin", description="Admin role"),
            "waiter": Role(name="waiter", description="Waiter role"),
            "captain": Role(name="captain", description="Captain role"),
        }
        db.add_all(roles.values())
        db.flush()

        admin = User(
            username="admin_test",
            full_name="Test Admin",
            email="admin@test.local",
            password_hash=hash_password("AdminPass123!"),
            role_id=roles["admin"].id,
            is_active=True,
            is_available=True,
        )
        db.add(admin)
        db.commit()
    finally:
        db.close()

    yield

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
