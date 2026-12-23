"""Entry point for the Restaurant Management System FastAPI backend."""

import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.config import get_settings
from backend.database import Base, SessionLocal, engine
# Importing models registers all table definitions with Base.metadata.
from backend import models  # noqa: F401
from backend.routes import admin, auth, devices, health, security_access, tables, waiter_requests, ws, zones
from backend.services.monitor_service import run_floor_monitor_loop
from backend.services.waiter_request_service import purge_old_waiter_requests

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

logger = logging.getLogger(__name__)
settings = get_settings()


def _ensure_new_columns() -> None:
    """Safely add new columns to pre-existing tables without requiring manual SQL."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "users" in table_names:
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        if "history_retention_days" not in user_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE users ADD COLUMN history_retention_days INTEGER NOT NULL DEFAULT 15"
                    )
                )
            logger.info("Added users.history_retention_days column (default 15).")

    if "network_settings" in table_names:
        net_cols = {col["name"] for col in inspector.get_columns("network_settings")}
        if "request_retention_days" not in net_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE network_settings ADD COLUMN request_retention_days INTEGER NOT NULL DEFAULT 15"
                    )
                )
            logger.info("Added network_settings.request_retention_days column (default 15).")
        if "stats_reset_at" not in net_cols:
            col_type = "TIMESTAMPTZ" if engine.dialect.name == "postgresql" else "DATETIME"
            with engine.begin() as conn:
                conn.execute(
                    text(f"ALTER TABLE network_settings ADD COLUMN stats_reset_at {col_type}")
                )
            logger.info("Added network_settings.stats_reset_at column.")
        if "restaurant_name" not in net_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE network_settings ADD COLUMN restaurant_name VARCHAR(120) NOT NULL DEFAULT 'Waiter Calling System'"
                    )
                )
            logger.info("Added network_settings.restaurant_name column.")
        if "auto_release_zone_on_logout" not in net_cols:
            default_bool = "TRUE" if engine.dialect.name == "postgresql" else "1"
            with engine.begin() as conn:
                conn.execute(
                    text(
                        f"ALTER TABLE network_settings ADD COLUMN auto_release_zone_on_logout BOOLEAN NOT NULL DEFAULT {default_bool}"
                    )
                )
            logger.info("Added network_settings.auto_release_zone_on_logout column.")
        if "escalation_seconds" not in net_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE network_settings ADD COLUMN escalation_seconds INTEGER NOT NULL DEFAULT 60"
                    )
                )
            logger.info("Added network_settings.escalation_seconds column.")
        if "auto_release_break_minutes" not in net_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE network_settings ADD COLUMN auto_release_break_minutes INTEGER NOT NULL DEFAULT 15"
                    )
                )
            logger.info("Added network_settings.auto_release_break_minutes column.")

    if "waiter_requests" in table_names:
        req_cols = {col["name"] for col in inspector.get_columns("waiter_requests")}
        col_type = "TIMESTAMPTZ" if engine.dialect.name == "postgresql" else "DATETIME"
        if "escalated_at" not in req_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(f"ALTER TABLE waiter_requests ADD COLUMN escalated_at {col_type}")
                )
            logger.info("Added waiter_requests.escalated_at column.")
        if "accepted_at" not in req_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(f"ALTER TABLE waiter_requests ADD COLUMN accepted_at {col_type}")
                )
            logger.info("Added waiter_requests.accepted_at column.")

    if "restaurant_tables" in table_names:
        table_cols = {col["name"] for col in inspector.get_columns("restaurant_tables")}
        if "zone_id" not in table_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE restaurant_tables ADD COLUMN zone_id INTEGER REFERENCES zones(id)")
                )
            logger.info("Added restaurant_tables.zone_id column.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run startup and shutdown tasks cleanly."""
    monitor_task: asyncio.Task | None = None
    try:
        Base.metadata.create_all(bind=engine)
        _ensure_new_columns()
        db = SessionLocal()
        try:
            purged = purge_old_waiter_requests(db)
            if purged > 0:
                logger.info("Auto-deleted %d expired waiter request(s) on startup.", purged)
        finally:
            db.close()
        logger.info("Database tables verified/created successfully.")
        monitor_task = asyncio.create_task(run_floor_monitor_loop(interval_seconds=5))
    except SQLAlchemyError as exc:
        logger.error("Could not initialize database tables on startup: %s", exc)
    yield
    if monitor_task is not None:
        monitor_task.cancel()
        try:
            await monitor_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Local-network Waiter Calling System API (Admin Dashboard, Waiter Dashboard & ESP32 devices over WebSockets).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    """Catch unexpected database errors and return a clean JSON error response."""
    logger.exception("Unhandled database error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "A database error occurred. Check the server logs for details."},
    )


@app.get("/", include_in_schema=False)
def home_portal():
    """Serve the simple offline launch portal linking the Admin and Waiter dashboards."""
    portal_file = FRONTEND_DIR / "index.html"
    if portal_file.exists():
        return FileResponse(str(portal_file))
    return api_info()


@app.get("/api/info", tags=["Root"])
def api_info() -> dict:
    """Return system version and links to API docs and web dashboards."""
    return {
        "message": f"Welcome to the {settings.app_name} API",
        "phase": 5,
        "docs": "/docs",
        "health": "/api/health",
        "admin_dashboard": "/admin/",
        "captain_dashboard": "/captain/",
        "websocket": "/ws/events",
    }


@app.get("/waiter", include_in_schema=False)
@app.get("/waiter/", include_in_schema=False)
def redirect_waiter_to_captain():
    """Keep old /waiter/ bookmarks working by redirecting to /captain/."""
    return RedirectResponse(url="/captain/", status_code=307)


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(tables.router)
app.include_router(zones.router)
app.include_router(waiter_requests.router)
app.include_router(devices.router)
app.include_router(admin.router)
app.include_router(security_access.router)
app.include_router(ws.router)

# Serve offline Bootstrap assets and frontend portals from FastAPI.
if (FRONTEND_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")
if (FRONTEND_DIR / "admin").exists():
    app.mount("/admin", StaticFiles(directory=str(FRONTEND_DIR / "admin"), html=True), name="admin")
if (FRONTEND_DIR / "captain").exists():
    app.mount("/captain", StaticFiles(directory=str(FRONTEND_DIR / "captain"), html=True), name="captain")
