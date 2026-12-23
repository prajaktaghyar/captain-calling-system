"""Import all models here so SQLAlchemy's Base.metadata discovers every table."""

from backend.models.role import Role
from backend.models.user import User
from backend.models.restaurant_table import RestaurantTable
from backend.models.zone import Zone
from backend.models.waiter_request import WaiterRequest
from backend.models.work_session import BreakSession, WorkSession
from backend.models.security_access import AuthorizedDevice, NetworkSetting, PairingCode
from backend.models.esp32_device import TableDevice

__all__ = [
    "Role",
    "User",
    "RestaurantTable",
    "Zone",
    "WaiterRequest",
    "WorkSession",
    "BreakSession",
    "NetworkSetting",
    "AuthorizedDevice",
    "PairingCode",
    "TableDevice",
]
