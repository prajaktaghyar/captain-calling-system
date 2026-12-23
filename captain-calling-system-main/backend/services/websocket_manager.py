"""In-memory WebSocket connection manager for real-time restaurant notifications.

Keeps track of all connected browser tabs (Admin and Waiter dashboards)
so the backend can push waiter calls and availability updates immediately.
"""

import logging
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket clients and broadcasts JSON events."""

    def __init__(self) -> None:
        self._connections: list[tuple[WebSocket, str, int | None]] = []

    async def connect(
        self,
        websocket: WebSocket,
        role_name: str,
        user_id: int | None = None,
    ) -> None:
        await websocket.accept()
        self._connections.append((websocket, role_name, user_id))
        logger.info(
            "WebSocket connected (role=%s, user_id=%s, total=%d)",
            role_name,
            user_id,
            len(self._connections),
        )

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections = [
            (conn, role, uid) for conn, role, uid in self._connections if conn is not websocket
        ]
        logger.info("WebSocket disconnected (total=%d)", len(self._connections))

    async def broadcast(
        self,
        message: dict,
        roles: set[str] | None = None,
        user_ids: set[int] | None = None,
    ) -> None:
        """Send a JSON message to connected clients.

        - If `user_ids` is provided (with optional `roles`), a client receives the
          message if its role is in `roles` OR its user_id is in `user_ids`.
          (Example: `roles={"admin"}, user_ids={5}` notifies Admin + Captain #5 only.)
        - If only `roles` is provided, every client in those roles receives it.
        - If neither is provided, every connected client receives it.
        """
        stale_connections: list[WebSocket] = []

        for websocket, role_name, conn_user_id in list(self._connections):
            if user_ids is not None:
                role_match = roles is not None and role_name in roles
                user_match = conn_user_id is not None and conn_user_id in user_ids
                if not (role_match or user_match):
                    continue
            elif roles is not None and role_name not in roles:
                continue

            try:
                await websocket.send_json(message)
            except Exception:
                stale_connections.append(websocket)

        for websocket in stale_connections:
            self.disconnect(websocket)

    @property
    def active_count(self) -> int:
        return len(self._connections)


# Single shared manager instance used by routes.
ws_manager = ConnectionManager()
