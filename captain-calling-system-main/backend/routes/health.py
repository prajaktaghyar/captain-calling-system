"""Health check endpoint to verify the API and PostgreSQL connection."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.services.access_service import get_or_create_network_settings

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/public/branding")
def get_public_branding(db: Session = Depends(get_db)) -> dict:
    """Return the restaurant name for login pages and the main portal."""
    settings = get_or_create_network_settings(db)
    return {"restaurant_name": settings.restaurant_name or "Waiter Calling System"}


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    """Confirm the server is running and can execute a simple query on the database."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed. Check that PostgreSQL is running and DATABASE_URL is correct.",
        ) from exc

    return {"status": "ok", "database": "connected"}
