"""Сводка показателей, подсказки и параметры учёта."""
from datetime import date
from decimal import Decimal
from typing import List
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.services.operations.analytics import dashboard
from app.services.operations.common import lock_operations
from app.services.operations.stock import refresh_stop_list

router = APIRouter(prefix="/analytics", tags=["Back-office: аналитика"])
view = access(ModuleAccess.ANALYTICS, "view_analytics")
manage = access(ModuleAccess.ANALYTICS, "manage_settings")  # у управляющего есть всегда
MAX_PERIOD_DAYS = 370


class Station(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)


class SettingsIn(BaseModel):
    timezone: str = Field(max_length=64)
    day_start_hour: int = Field(ge=0, le=12)
    auto_stop_list: bool
    target_food_cost_percent: Decimal = Field(gt=0, le=100)
    price_growth_alert_percent: Decimal = Field(gt=0, le=100)
    cancel_alert_percent: Decimal = Field(gt=0, le=100)
    default_cook_minutes: int = Field(ge=1, le=600)
    purchase_cover_days: int = Field(ge=1, le=90)
    expiry_alert_days: int = Field(3, ge=0, le=60)
    kitchen_stations: List[Station] = Field(min_length=1)


@router.get("/dashboard")
async def get_dashboard(date_from: date, date_to: date, ctx: Context = Depends(view)):
    if (date_to - date_from).days > MAX_PERIOD_DAYS:
        raise HTTPException(status_code=400, detail="Период не длиннее года")
    result = await dashboard(ctx.db, ctx.restaurant, ctx.settings, date_from, date_to)
    result["stations"] = ctx.settings.kitchen_stations or []
    return result


@router.get("/settings")
async def get_settings(ctx: Context = Depends(view)):
    return {k: getattr(ctx.settings, k) for k in SettingsIn.model_fields}


@router.put("/settings")
async def save_settings(data: SettingsIn, ctx: Context = Depends(manage)):
    try:
        ZoneInfo(data.timezone)
    except Exception:
        raise HTTPException(status_code=400, detail="Неизвестный часовой пояс, пример: Asia/Dushanbe")
    await lock_operations(ctx.db, ctx.rid)
    for key, value in data.model_dump().items():
        setattr(ctx.settings, key, value)
    await refresh_stop_list(ctx.db, ctx.rid)
    await ctx.db.commit()
    return {"status": "saved"}
