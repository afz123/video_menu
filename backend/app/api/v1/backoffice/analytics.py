"""Сводка показателей, подсказки и параметры учёта."""
from datetime import date
from decimal import Decimal
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.core.security import AdminSession, check_permission, get_current_admin
from app.models.operations import SavedReport, Warehouse
from app.services.operations import audit, report_builder
from app.services.operations.analytics import dashboard
from app.services.operations.common import lock_operations, owned
from app.services.operations.export import build
from app.services.operations.insight import deep_report
from app.services.operations.stock import refresh_stop_list

router = APIRouter(prefix="/analytics", tags=["Back-office: аналитика"])
view = access(ModuleAccess.ANALYTICS, "view_analytics")
manage = access(ModuleAccess.ANALYTICS, "manage_settings")  # у управляющего есть всегда
MAX_PERIOD_DAYS = 370
MAX_SAVED_REPORTS = 50
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def check_period(date_from: date, date_to: date) -> None:
    if (date_to - date_from).days > MAX_PERIOD_DAYS:
        raise HTTPException(status_code=400, detail="Период не длиннее года")


class Station(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    warehouse_id: Optional[int] = None      # с какого склада списывать блюда цеха, пусто — с основного


class SettingsIn(BaseModel):
    timezone: str = Field(max_length=64)
    day_start_hour: int = Field(ge=0, le=12)
    auto_stop_list: bool
    target_food_cost_percent: Decimal = Field(gt=0, le=100)
    target_labour_percent: Decimal = Field(Decimal(30), gt=0, le=100)
    price_growth_alert_percent: Decimal = Field(gt=0, le=100)
    cancel_alert_percent: Decimal = Field(gt=0, le=100)
    default_cook_minutes: int = Field(ge=1, le=600)
    purchase_cover_days: int = Field(ge=1, le=90)
    expiry_alert_days: int = Field(3, ge=0, le=60)
    kitchen_stations: List[Station] = Field(min_length=1)


@router.get("/dashboard")
async def get_dashboard(date_from: date, date_to: date, ctx: Context = Depends(view)):
    check_period(date_from, date_to)
    result = await dashboard(ctx.db, ctx.restaurant, ctx.settings, date_from, date_to)
    result["stations"] = ctx.settings.kitchen_stations or []
    return result


@router.get("/deep")
async def get_deep_report(date_from: date, date_to: date, ctx: Context = Depends(view)):
    check_period(date_from, date_to)
    return await deep_report(ctx.db, ctx.restaurant, ctx.settings, date_from, date_to)


@router.get("/export")
async def export_all(date_from: date, date_to: date, ctx: Context = Depends(view), admin: AdminSession = Depends(get_current_admin)):
    """Все отчёты периода одним файлом Excel. Деньги и зарплату получает тот, кому они открыты и на экране."""
    check_period(date_from, date_to)

    def allowed(permission: str) -> bool:
        try:
            check_permission(admin, permission)
        except HTTPException:
            return False
        return True

    content = await build(ctx.db, ctx.restaurant, ctx.settings, date_from, date_to, allowed("manage_finance"), allowed("manage_payroll"))
    audit.record(ctx.db, ctx.rid, ctx.user, "export", f"Скачал отчёты за {date_from:%d.%m.%Y} — {date_to:%d.%m.%Y}")
    await ctx.db.commit()
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="report-{date_from}-{date_to}.xlsx"'})


class ReportQuery(BaseModel):
    dimensions: List[str] = Field(min_length=1, max_length=2)
    metrics: List[str] = Field(min_length=1, max_length=len(report_builder.METRICS))


class ReportRun(ReportQuery):
    date_from: date
    date_to: date


class ReportSave(ReportQuery):
    name: str = Field(min_length=1, max_length=80)


def check_report(data: ReportQuery) -> None:
    reason = report_builder.problem(data.dimensions, data.metrics)
    if reason:
        raise HTTPException(status_code=400, detail=reason)


@router.get("/reports")
async def list_reports(ctx: Context = Depends(view)):
    """Из чего собирают отчёт и что уже сохранено."""
    rows = (await ctx.db.execute(select(SavedReport).where(SavedReport.restaurant_id == ctx.rid).order_by(SavedReport.name))).scalars().all()
    return {**report_builder.fields(), "saved": [
        {"id": r.id, "name": r.name, "dimensions": r.dimensions, "metrics": r.metrics} for r in rows]}


@router.post("/reports/run")
async def run_report(data: ReportRun, ctx: Context = Depends(view)):
    check_period(data.date_from, data.date_to)
    check_report(data)
    return await report_builder.build(ctx.db, ctx.restaurant, ctx.settings, data.date_from, data.date_to, data.dimensions, data.metrics)


@router.post("/reports")
async def save_report(data: ReportSave, ctx: Context = Depends(view)):
    """Отчёт с тем же названием заменяется."""
    check_report(data)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Назовите отчёт")
    await lock_operations(ctx.db, ctx.rid)
    rows = {r.name: r for r in (await ctx.db.execute(select(SavedReport).where(SavedReport.restaurant_id == ctx.rid))).scalars().all()}
    row = rows.get(name)
    if row is None:
        if len(rows) >= MAX_SAVED_REPORTS:
            raise HTTPException(status_code=409, detail=f"Сохранено {MAX_SAVED_REPORTS} отчётов. Удалите ненужный")
        row = SavedReport(restaurant_id=ctx.rid, name=name)
        ctx.db.add(row)
    row.dimensions, row.metrics, row.created_by = data.dimensions, data.metrics, ctx.user
    await ctx.db.commit()
    return {"id": row.id, "name": row.name}


@router.delete("/reports/{report_id}")
async def delete_report(report_id: int, ctx: Context = Depends(view)):
    await ctx.db.delete(await owned(ctx.db, SavedReport, report_id, ctx.rid, "Отчёт"))
    await ctx.db.commit()
    return {"status": "deleted"}


@router.get("/settings")
async def get_settings(ctx: Context = Depends(view)):
    return {k: getattr(ctx.settings, k) for k in SettingsIn.model_fields}


@router.put("/settings")
async def save_settings(data: SettingsIn, ctx: Context = Depends(manage)):
    try:
        ZoneInfo(data.timezone)
    except Exception:
        raise HTTPException(status_code=400, detail="Неизвестный часовой пояс, пример: Asia/Dushanbe")
    known = set((await ctx.db.execute(select(Warehouse.id).where(Warehouse.restaurant_id == ctx.rid))).scalars().all())
    if any(s.warehouse_id is not None and s.warehouse_id not in known for s in data.kitchen_stations):
        raise HTTPException(status_code=404, detail="Склад цеха не найден")
    await lock_operations(ctx.db, ctx.rid)
    for key, value in data.model_dump().items():
        setattr(ctx.settings, key, value)
    await refresh_stop_list(ctx.db, ctx.rid)
    await ctx.db.commit()
    return {"status": "saved"}
