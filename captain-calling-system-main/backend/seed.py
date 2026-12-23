"""Idempotent database seed script for the Waiter Calling System.

Run from the project root with:
    python -m backend.seed

It safely creates:
- All database tables (if they do not exist yet)
- Default staff roles: admin, waiter, captain
- Initial admin account (using INITIAL_ADMIN_* values from your .env file)
- Sample restaurant tables (T1-T5)
"""

import sys
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import Base, SessionLocal, engine
from backend.models import RestaurantTable, Role, User, Zone
from backend.services.security import hash_password

DEFAULT_ROLES = [
    ("admin", "Full system access: staff management, tables, and waiter calls."),
    ("waiter", "Handles assigned customer table requests and availability."),
    ("captain", "Supervises dining floor, tables, and waiter coordination."),
]

SAMPLE_ZONES = ["Zone 1", "Zone 2"]

SAMPLE_TABLES = [
    ("T1", 4, "Zone 1"),
    ("T2", 4, "Zone 1"),
    ("T3", 2, "Zone 1"),
    ("T4", 6, "Zone 2"),
    ("T5", 4, "Zone 2"),
]


def seed_roles(db: Session) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    for name, description in DEFAULT_ROLES:
        role = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
        if role is None:
            role = Role(name=name, description=description)
            db.add(role)
            db.flush()
            print(f"Created role: {name}")
        roles[name] = role
    return roles


def seed_admin_user(db: Session, admin_role: Role) -> None:
    settings = get_settings()
    existing_admin = db.execute(
        select(User).where(User.username == settings.initial_admin_username)
    ).scalar_one_or_none()
    if existing_admin is not None:
        print(f"Admin user '{settings.initial_admin_username}' already exists. Skipping.")
        return

    password = settings.initial_admin_password
    if not password or password.strip() == "" or password == "CHANGE_ME_BEFORE_SEEDING":
        print(
            "ERROR: Set INITIAL_ADMIN_PASSWORD in your .env file to a real password "
            "(at least 8 characters) before running seed.py.",
            file=sys.stderr,
        )
        sys.exit(1)

    if len(password) < 8:
        print(
            "ERROR: INITIAL_ADMIN_PASSWORD must be at least 8 characters long.",
            file=sys.stderr,
        )
        sys.exit(1)

    admin_user = User(
        username=settings.initial_admin_username.strip(),
        full_name=settings.initial_admin_full_name.strip(),
        email=settings.initial_admin_email,
        password_hash=hash_password(password),
        role_id=admin_role.id,
        is_active=True,
        is_available=True,
    )
    db.add(admin_user)
    print(f"Created admin user: {admin_user.username}")


def seed_zones(db: Session) -> dict[str, Zone]:
    zones: dict[str, Zone] = {}
    for zone_name in SAMPLE_ZONES:
        zone = db.execute(select(Zone).where(Zone.name == zone_name)).scalar_one_or_none()
        if zone is None:
            zone = Zone(name=zone_name, is_active=True)
            db.add(zone)
            db.flush()
            print(f"Created zone: {zone_name}")
        zones[zone_name] = zone
    return zones


def seed_tables(db: Session, zones: dict[str, Zone]) -> None:
    for table_number, capacity, zone_name in SAMPLE_TABLES:
        exists = db.execute(
            select(RestaurantTable).where(RestaurantTable.table_number == table_number)
        ).scalar_one_or_none()
        if exists is None:
            db.add(
                RestaurantTable(
                    table_number=table_number,
                    capacity=capacity,
                    zone_id=zones[zone_name].id,
                    status="available",
                )
            )
            print(f"Created table: {table_number} ({zone_name})")


def run_seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        roles = seed_roles(db)
        seed_admin_user(db, roles["admin"])
        zones = seed_zones(db)
        seed_tables(db, zones)
        db.commit()
        print("Seeding completed successfully.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
