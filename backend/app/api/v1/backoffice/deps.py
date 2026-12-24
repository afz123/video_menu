"""Единая точка доступа: ресторан из URL → доступ арендатора → лицензия → право сотрудника."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.licensing import require_module
from app.core.security import AdminSession, check_permission, check_restaurant_access, get_current_admin
from app.models.operations import BackofficeSettings
from app.models.restaurant import Restaurant
from app.services.operations.common import get_settings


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
    """Достаточно любого из перечисленных прав."""
    async def dependency(slug: str, admin: AdminSession = Depends(get_current_admin),
                         db: AsyncSession = Depends(get_db)) -> Context:
        from app.api.v1.restaurants import find_restaurant_by_slug
        restaurant = await find_restaurant_by_slug(slug, db)
        if not restaurant:
            raise HTTPException(status_code=404, detail="Ресторан не найден")
        check_restaurant_access(admin, restaurant.id)
        require_module(restaurant, module)
        granted = admin.permissions or []
        check_permission(admin, next((p for p in permissions if p in granted), permissions[0]))
        cfg = await get_settings(db, restaurant.id)
        await db.commit()  # справочники по умолчанию сохраняются, блокировка их создания снимается
        return Context(db=db, restaurant=restaurant, settings=cfg, user=(admin.username or admin.role)[:64])
    return dependency
