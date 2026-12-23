"""Authenticated WebSocket endpoint for real-time updates."""

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from backend.database import SessionLocal
from backend.models import User
from backend.services.security import decode_access_token
from backend.services.websocket_manager import ws_manager

router = APIRouter(tags=["WebSockets"])


def _authenticate_ws_token(token: str) -> User | None:
    """Validate the JWT token from the WebSocket query string."""
    payload = decode_access_token(token)
    if payload is None:
        return None

    user_id_str = payload.get("sub")
    if not user_id_str or not str(user_id_str).isdigit():
        return None

    db = SessionLocal()
    try:
        stmt = (
            select(User)
            .options(joinedload(User.role))
            .where(User.id == int(user_id_str))
        )
        user = db.execute(stmt).scalar_one_or_none()
        if user is None or not user.is_active:
            return None
        return user
    finally:
        db.close()


@router.websocket("/ws/events")
async def websocket_events(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    """Real-time event channel (requires ?token=<JWT>)."""
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing token")
        return

    user = _authenticate_ws_token(token)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token")
        return

    await ws_manager.connect(websocket, user.role.name, user.id)
    try:
        await websocket.send_json(
            {
                "event": "connected",
                "user": user.username,
                "role": user.role.name,
            }
        )
        # Keep the connection open and answer optional ping messages.
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await websocket.send_json({"event": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
