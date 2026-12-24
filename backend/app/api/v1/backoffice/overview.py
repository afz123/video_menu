"""Обзор всех модулей ресторана и сравнение филиалов."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.core.security import AdminSession, get_current_admin
from app.models.restaurant import Restaurant
from app.services.operations import overview as svc
from app.services.operations.common import get_settings

router = APIRouter(prefix="/overview", tags=["Back-office: обзор"])
# Обзор входит в ядро: отчёты неподключённых модулей сервер не строит
view = access(ModuleAccess.MENU, "view_analytics")
MAX_PERIOD_DAYS = 92


def check_period(date_from: date, date_to: date) -> None:
    if not 0 <= (date_to - date_from).days < MAX_PERIOD_DAYS:
        raise HTTPException(status_code=400, detail="Период обзора — до трёх месяцев. Год целиком есть в аналитике")


@router.get("")
async def get_overview(date_from: date, date_to: date, ctx: Context = Depends(view)):
    check_period(date_from, date_to)
    return await svc.overview(ctx.db, ctx.restaurant, ctx.settings, date_from, date_to)


@router.get("/branches")
async def branches(date_from: date, date_to: date, ctx: Context = Depends(view),
                   admin: AdminSession = Depends(get_current_admin)):
    """Только владелец сети: управляющий филиала чужие цифры не видит."""
    if admin.role != "superadmin":
        raise HTTPException(status_code=403, detail="Сравнение филиалов доступно владельцу сети")
    check_period(date_from, date_to)
    rows = (await ctx.db.execute(select(Restaurant).order_by(Restaurant.id))).scalars().all()
    settings = {r.id: await get_settings(ctx.db, r.id) for r in rows}
    result = await svc.compare(ctx.db, rows, settings, date_from, date_to)
    await ctx.db.commit()
    return result
