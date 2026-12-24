"""Единая точка доступа: ресторан из URL → доступ арендатора → лицензия → право сотрудника."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.licensing import require_module
from app.core.security import AdminSession, check_permission, check_restaurant_access, get_current_admin
from app.models.operations import BackofficeSettings, FinanceAccount, FinanceCategory, FinanceTransaction
from app.models.restaurant import Restaurant
from app.services.operations.common import get_settings, money
from app.services.operations.orders import cash_drawer, open_shift


@dataclass
class Context:
    db: AsyncSession
    restaurant: Restaurant
    settings: BackofficeSettings
    user: str

    @property
    def rid(self) -> int:
        return self.restaurant.id


def access(module: str, *permissions: str):
    """Достаточно любого из перечисленных прав. Без прав — любой вошедший сотрудник заведения."""
    async def dependency(slug: str, admin: AdminSession = Depends(get_current_admin),
                         db: AsyncSession = Depends(get_db)) -> Context:
        from app.api.v1.restaurants import find_restaurant_by_slug
        restaurant = await find_restaurant_by_slug(slug, db)
        if not restaurant:
            raise HTTPException(status_code=404, detail="Ресторан не найден")
        check_restaurant_access(admin, restaurant.id)
        require_module(restaurant, module)
        granted = admin.permissions or []
        if permissions:
            check_permission(admin, next((p for p in permissions if p in granted), permissions[0]))
        cfg = await get_settings(db, restaurant.id)
        await db.commit()  # справочники по умолчанию сохраняются, блокировка их создания снимается
        return Context(db=db, restaurant=restaurant, settings=cfg, user=(admin.username or admin.role)[:64])
    return dependency


async def add_transaction(ctx: Context, account: FinanceAccount, category: FinanceCategory, amount: Decimal,
                          occurred_at: Optional[datetime] = None, **extra) -> FinanceTransaction:
    """Наличные из ящика при открытой смене обязаны попасть в её расчёт, иначе касса не сойдётся."""
    drawer, shift = await cash_drawer(ctx.db, ctx.rid), await open_shift(ctx.db, ctx.rid)
    row = FinanceTransaction(
        restaurant_id=ctx.rid, account_id=account.id, category_id=category.id, amount=money(amount),
        occurred_at=occurred_at or datetime.utcnow(), created_by=ctx.user,
        shift_id=shift.id if shift and account.id == drawer.id else None, **extra)
    ctx.db.add(row)
    return row
