"""Настройка отчётов и срочных оповещений в Telegram."""
import re
from datetime import datetime, timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import MODULE_TITLES, ModuleAccess
from app.services.operations import reports as svc
from app.services.operations.common import business_date, iso, restaurant_now

router = APIRouter(prefix="/reports", tags=["Back-office: отчёты в Telegram"])
manage = access(ModuleAccess.MENU, "manage_settings")   # у управляющего есть всегда


class ReportsIn(BaseModel):
    is_enabled: bool
    chat_id: Optional[str] = Field(None, max_length=64)
    kitchen_chat_id: Optional[str] = Field(None, max_length=64)
    send_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekly: bool
    monthly: bool
    alerts_enabled: bool
    skip_modules: List[str] = []


class SendNow(BaseModel):
    target: Literal["owner", "kitchen"]


async def current(ctx: Context) -> dict:
    row = await svc.report_settings(ctx.db, ctx.rid)
    return {**{k: getattr(row, k) for k in ReportsIn.model_fields}, "has_bot": bool(ctx.restaurant.telegram_bot_token),
            "last_sent_at": iso(row.last_sent_at), "last_error": row.last_error}


@router.get("/settings")
async def get_reports(ctx: Context = Depends(manage)):
    result = await current(ctx)
    await ctx.db.commit()
    return result


@router.put("/settings")
async def save_reports(data: ReportsIn, ctx: Context = Depends(manage)):
    row = await svc.report_settings(ctx.db, ctx.rid)
    for key in ("chat_id", "kitchen_chat_id"):
        value = (getattr(data, key) or "").strip()
        if value and not re.fullmatch(r"-?\d{3,20}|@[A-Za-z]\w{3,}", value):
            raise HTTPException(status_code=400, detail="Номер чата — это число. Напишите боту /start, он его пришлёт")
        setattr(row, key, value or None)
    if data.is_enabled and not (row.chat_id or row.kitchen_chat_id):
        raise HTTPException(status_code=400, detail="Укажите чат, куда отправлять отчёты")
    if set(data.skip_modules) - set(MODULE_TITLES):
        raise HTTPException(status_code=400, detail="Неизвестный модуль")
    if data.is_enabled and (not row.is_enabled or data.send_time != row.send_time):
        # Время сегодня уже прошло — начнём с завтрашнего утра, а не пришлём отчёт немедленно
        local = await restaurant_now(ctx.db, ctx.rid)
        today = business_date(ctx.settings, datetime.utcnow())
        row.last_daily = today if local.strftime("%H:%M") >= data.send_time else today - timedelta(days=1)
    for key in ("is_enabled", "send_time", "weekly", "monthly", "alerts_enabled"):
        setattr(row, key, getattr(data, key))
    row.skip_modules, row.last_error = sorted(set(data.skip_modules)), None
    await ctx.db.commit()
    return await current(ctx)


@router.post("/send")
async def send_now(data: SendNow, ctx: Context = Depends(manage)):
    """Пробная отправка: владельцу — вчерашний день, кухне — сводка на сегодня."""
    row = await svc.report_settings(ctx.db, ctx.rid)
    if data.target == "owner":
        day = business_date(ctx.settings, datetime.utcnow()) - timedelta(days=1)
        chat, messages = row.chat_id, await svc.period_digest(ctx.db, ctx.restaurant, ctx.settings, day, day, row.skip_modules or [])
    else:
        chat, messages = row.kitchen_chat_id, await svc.kitchen_digest(ctx.db, ctx.restaurant, ctx.settings)
    error = await svc.deliver(ctx.restaurant, chat, messages)
    row.last_error, row.last_sent_at = error, row.last_sent_at if error else datetime.utcnow()
    await ctx.db.commit()
    if error:
        raise HTTPException(status_code=502 if chat and ctx.restaurant.telegram_bot_token else 400, detail=error)
    return {"status": "ok"}


@router.get("/preview")
async def preview(target: Literal["owner", "kitchen"] = "owner", ctx: Context = Depends(manage)):
    """Тот же текст, что уйдёт в Telegram: видно до отправки."""
    row = await svc.report_settings(ctx.db, ctx.rid)
    day = business_date(ctx.settings, datetime.utcnow()) - timedelta(days=1)
    messages = await svc.kitchen_digest(ctx.db, ctx.restaurant, ctx.settings) if target == "kitchen" else \
        await svc.period_digest(ctx.db, ctx.restaurant, ctx.settings, day, day, row.skip_modules or [])
    await ctx.db.commit()
    return {"messages": messages}
