from app.models.base import Base
from app.models.restaurant import Restaurant
from app.models.category import Category
from app.models.dish import Dish
from app.models.media import MediaAsset
from app.models.service_request import ServiceRequest
from app.models.reservation import TableZone, DiningTable, TableReservation
from app.models.admin_user import AdminUser
from app.models import operations  # noqa: F401 — регистрирует таблицы учёта в Base.metadata

__all__ = [
    "Base",
    "Restaurant",
    "Category",
    "Dish",
    "MediaAsset",
    "ServiceRequest",
    "TableZone",
    "DiningTable",
    "TableReservation",
    "AdminUser",
]

