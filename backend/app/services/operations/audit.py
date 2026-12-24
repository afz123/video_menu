"""Журнал действий: кто сделал скидку, отменил заказ, изменил цену или права. Записи не правят и не удаляют."""
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import AuditLog

ACTIONS = {
    "discount": "Скидка", "cancel_item": "Отмена позиции", "cancel_order": "Отмена заказа", "refund": "Возврат",
    "waiter": "Смена официанта", "shift": "Кассовая смена", "cash_move": "Наличные", "price": "Меню и цены",
    "stop_list": "Стоп-лист", "finance": "Финансы", "staff": "Сотрудники", "settings": "Настройки", "bonus": "Бонусы",
    "export": "Выгрузка отчётов",
}


def user_name(admin: Any) -> str:
    return str(getattr(admin, "username", None) or getattr(admin, "role", None) or "")[:64]


def record(db: AsyncSession, restaurant_id: Optional[int], user: str, action: str, text: str,
           amount: Any = None, reason: Optional[str] = None) -> None:
    """Пишется в ту же транзакцию, что и само действие."""
    if restaurant_id is not None:
        db.add(AuditLog(restaurant_id=restaurant_id, user=user[:64], action=action, text=text[:500],
                        amount=amount, reason=reason[:255] if reason else None))
