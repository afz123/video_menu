"""Персонал: сотрудники, график и табель, начисления и выплаты."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access, add_transaction
from app.core.licensing import ModuleAccess
from app.models.admin_user import AdminUser
from app.models.operations import FinanceAccount, FinanceCategory, FinanceTransaction, PayrollEntry, StaffMember, WorkShift
from app.services.operations import team
from app.services.operations.common import iso, lock_operations, money, owned, restaurant_now, system_category

router = APIRouter(prefix="/team", tags=["Back-office: персонал"])
manage = access(ModuleAccess.STAFF, "manage_payroll")
anyone = access(ModuleAccess.STAFF)   # своя смена: любой вошедший сотрудник видит только себя
Clock = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_PERIOD_DAYS = 370
FORGOTTEN_SHIFT_DAYS = 2
SCHEDULE_AHEAD_DAYS = 14


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    position: Optional[str] = Field(None, max_length=64)
    phone: Optional[str] = Field(None, max_length=32)
    login: Optional[str] = Field(None, max_length=64)
    pay_type: Literal["HOUR", "SHIFT", "MONTH"] = "SHIFT"
    rate: Decimal = Field(Decimal(0), ge=0, le=Decimal("999999999"))
    sales_percent: Decimal = Field(Decimal(0), ge=0, le=100)
    is_active: bool = True


class ShiftIn(BaseModel):
    member_id: int
    work_date: date
    plan_start: Optional[str] = Clock
    plan_end: Optional[str] = Clock
    fact_start: Optional[str] = Clock
    fact_end: Optional[str] = Clock


class ClockIn(BaseModel):
    member_id: int
    action: Literal["in", "out"]


class EntryIn(BaseModel):
    member_id: int
    kind: Literal["BONUS", "FINE", "PAYMENT", "TIPS"]
    amount: Decimal = Field(gt=0, le=Decimal("999999999"))
    entry_date: date
    comment: Optional[str] = Field(None, max_length=160)
    account_id: Optional[int] = None


def member_json(m: StaffMember) -> dict:
    return {k: getattr(m, k) for k in ("id", *MemberIn.model_fields)}


def shift_json(s: WorkShift) -> dict:
    return {"id": s.id, "late_minutes": team.late_minutes(s), "minutes": team.shift_minutes(s.fact_start, s.fact_end),
            **{k: getattr(s, k) for k in ShiftIn.model_fields}}


def check_period(date_from: date, date_to: date) -> None:
    if not 0 <= (date_to - date_from).days <= MAX_PERIOD_DAYS:
        raise HTTPException(status_code=400, detail="Проверьте период: конец раньше начала или длиннее года")


@router.get("/members")
async def members(ctx: Context = Depends(manage)):
    rows = (await ctx.db.execute(select(StaffMember).where(StaffMember.restaurant_id == ctx.rid)
                                 .order_by(StaffMember.is_active.desc(), StaffMember.name))).scalars().all()
    logins = (await ctx.db.execute(select(AdminUser.username).where(AdminUser.restaurant_id == ctx.rid)
                                   .order_by(AdminUser.username))).scalars().all()
    accounts = (await ctx.db.execute(select(FinanceAccount).where(
        FinanceAccount.restaurant_id == ctx.rid, FinanceAccount.is_active.is_(True)).order_by(FinanceAccount.id))).scalars().all()
    return {"members": [member_json(m) for m in rows], "logins": logins, "currency": ctx.restaurant.currency,
            "accounts": [{"id": a.id, "name": a.name} for a in accounts]}


async def save_member(ctx: Context, row: StaffMember, data: MemberIn) -> dict:
    login = (data.login or "").strip() or None
    if login:
        taken = (await ctx.db.execute(select(StaffMember.id).where(
            StaffMember.restaurant_id == ctx.rid, StaffMember.login == login, StaffMember.id != (row.id or 0)))).first()
        if taken:
            raise HTTPException(status_code=409, detail="Этот логин уже привязан к другому сотруднику")
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    row.name, row.login = data.name.strip(), login
    await ctx.db.commit()
    return member_json(row)


@router.post("/members")
async def create_member(data: MemberIn, ctx: Context = Depends(manage)):
    await lock_operations(ctx.db, ctx.rid)
    row = StaffMember(restaurant_id=ctx.rid)
    ctx.db.add(row)
    with ctx.db.no_autoflush:
        return await save_member(ctx, row, data)


@router.put("/members/{member_id}")
async def update_member(member_id: int, data: MemberIn, ctx: Context = Depends(manage)):
    await lock_operations(ctx.db, ctx.rid)
    return await save_member(ctx, await owned(ctx.db, StaffMember, member_id, ctx.rid, "Сотрудник"), data)


@router.get("/shifts")
async def shifts(date_from: date, date_to: date, ctx: Context = Depends(manage)):
    check_period(date_from, date_to)
    rows = (await ctx.db.execute(select(WorkShift).where(
        WorkShift.restaurant_id == ctx.rid, WorkShift.work_date >= date_from, WorkShift.work_date <= date_to)
        .order_by(WorkShift.work_date))).scalars().all()
    return [shift_json(s) for s in rows]


async def shift_of(ctx: Context, member_id: int, day: date) -> Optional[WorkShift]:
    return (await ctx.db.execute(select(WorkShift).where(
        WorkShift.member_id == member_id, WorkShift.work_date == day))).scalar_one_or_none()


@router.put("/shifts")
async def save_shift(data: ShiftIn, ctx: Context = Depends(manage)):
    """Смена сотрудника за день. Все четыре времени пустые — смена удаляется."""
    if bool(data.plan_start) != bool(data.plan_end):
        raise HTTPException(status_code=400, detail="Укажите и начало, и конец смены по графику")
    if data.fact_end and not data.fact_start:
        raise HTTPException(status_code=400, detail="Укажите время прихода")
    await lock_operations(ctx.db, ctx.rid)
    await owned(ctx.db, StaffMember, data.member_id, ctx.rid, "Сотрудник")
    row = await shift_of(ctx, data.member_id, data.work_date)
    times = data.model_dump(exclude={"member_id", "work_date"})
    if not any(times.values()):
        if row:
            await ctx.db.delete(row)
            await ctx.db.commit()
        return None
    if row is None:
        row = WorkShift(restaurant_id=ctx.rid, member_id=data.member_id, work_date=data.work_date)
        ctx.db.add(row)
    for key, value in times.items():
        setattr(row, key, value)
    await ctx.db.commit()
    return shift_json(row)


@router.post("/shifts/clock")
async def clock(data: ClockIn, ctx: Context = Depends(manage)):
    await lock_operations(ctx.db, ctx.rid)
    await owned(ctx.db, StaffMember, data.member_id, ctx.rid, "Сотрудник")
    return await mark_time(ctx, data.member_id, data.action)


async def working_day(ctx: Context) -> tuple[date, str]:
    """Учётный день и время: приход в час ночи относится к вчерашней смене."""
    now = await restaurant_now(ctx.db, ctx.rid)
    return (now - timedelta(hours=ctx.settings.day_start_hour)).date(), now.strftime("%H:%M")


async def opened_shift(ctx: Context, member_id: int, today: date) -> Optional[WorkShift]:
    return (await ctx.db.execute(select(WorkShift).where(
        WorkShift.member_id == member_id, WorkShift.fact_start.isnot(None), WorkShift.fact_end.is_(None),
        WorkShift.work_date > today - timedelta(days=FORGOTTEN_SHIFT_DAYS))
        .order_by(WorkShift.work_date.desc()))).scalars().first()


async def mark_time(ctx: Context, member_id: int, action: str) -> dict:
    """Отметка прихода и ухода текущим временем ресторана. Уход закрывает и смену, начатую вчера."""
    today, time = await working_day(ctx)
    opened = await opened_shift(ctx, member_id, today)
    if action == "out":
        if opened is None:
            raise HTTPException(status_code=409, detail="Сотрудник не отмечен на смене")
        opened.fact_end = time
        row = opened
    else:
        if opened is not None:
            raise HTTPException(status_code=409, detail=f"Смена за {opened.work_date:%d.%m} ещё не закрыта")
        row = await shift_of(ctx, member_id, today)
        if row is not None and row.fact_end:
            raise HTTPException(status_code=409, detail="Смена за сегодня уже закрыта. Время можно исправить в табеле")
        if row is None:
            row = WorkShift(restaurant_id=ctx.rid, member_id=member_id, work_date=today)
            ctx.db.add(row)
        row.fact_start = time
    await ctx.db.commit()
    return shift_json(row)


async def myself(ctx: Context) -> StaffMember:
    row = (await ctx.db.execute(select(StaffMember).where(
        StaffMember.restaurant_id == ctx.rid, StaffMember.login == ctx.user, StaffMember.is_active.is_(True)))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Ваш логин не привязан к сотруднику. Попросите управляющего указать его в разделе «График и зарплата».")
    return row


def self_clock_allowed(ctx: Context) -> bool:
    return (ctx.restaurant.ui_config.get("admin_tabs") or {}).get("allow_self_clock") is not False


@router.get("/me")
async def my_work(date_from: date, date_to: date, ctx: Context = Depends(anyone)):
    """Свои смены, начисления и чаевые. Чужих данных здесь нет."""
    check_period(date_from, date_to)
    member = await myself(ctx)
    today, _ = await working_day(ctx)
    opened = await opened_shift(ctx, member.id, today)
    done = await shift_of(ctx, member.id, today)

    async def between(start: date, end: date) -> list[dict]:
        return [shift_json(s) for s in (await ctx.db.execute(select(WorkShift).where(
            WorkShift.member_id == member.id, WorkShift.work_date >= start, WorkShift.work_date <= end)
            .order_by(WorkShift.work_date))).scalars().all()]
    entries = (await ctx.db.execute(select(PayrollEntry).where(
        PayrollEntry.member_id == member.id, PayrollEntry.entry_date >= date_from, PayrollEntry.entry_date <= date_to)
        .order_by(PayrollEntry.id.desc()))).scalars().all()
    pay = next((r for r in await team.payroll(ctx.db, ctx.rid, ctx.settings, date_from, date_to) if r["member_id"] == member.id), None)
    return {"name": member.name, "position": member.position, "currency": ctx.restaurant.currency, "today": today,
            "working_since": opened.fact_start if opened else None, "can_clock": self_clock_allowed(ctx),
            "finished_today": bool(done and done.fact_end),
            "upcoming": await between(today, today + timedelta(days=SCHEDULE_AHEAD_DAYS)),
            "shifts": await between(date_from, date_to), "pay": pay,
            "entries": [{"id": e.id, "kind": e.kind, "amount": e.amount, "entry_date": e.entry_date, "comment": e.comment}
                        for e in entries]}


class MyClock(BaseModel):
    action: Literal["in", "out"]


@router.post("/me/clock")
async def my_clock(data: MyClock, ctx: Context = Depends(anyone)):
    if not self_clock_allowed(ctx):
        raise HTTPException(status_code=403, detail="Приход и уход отмечает управляющий")
    await lock_operations(ctx.db, ctx.rid)
    return await mark_time(ctx, (await myself(ctx)).id, data.action)


@router.get("/payroll")
async def payroll(date_from: date, date_to: date, ctx: Context = Depends(manage)):
    check_period(date_from, date_to)
    entries = (await ctx.db.execute(
        select(PayrollEntry, StaffMember.name).join(StaffMember, StaffMember.id == PayrollEntry.member_id)
        .where(PayrollEntry.restaurant_id == ctx.rid, PayrollEntry.entry_date >= date_from,
               PayrollEntry.entry_date <= date_to).order_by(PayrollEntry.id.desc()))).all()
    return {"currency": ctx.restaurant.currency,
            "rows": await team.payroll(ctx.db, ctx.rid, ctx.settings, date_from, date_to),
            "entries": [{"id": e.id, "member": name, "kind": e.kind, "amount": e.amount, "entry_date": e.entry_date,
                         "comment": e.comment, "created_by": e.created_by, "created_at": iso(e.created_at)}
                        for e, name in entries]}


@router.post("/entries")
async def create_entry(data: EntryIn, ctx: Context = Depends(manage)):
    """Премия и штраф меняют начисление, выплата сразу проходит по финансам."""
    await lock_operations(ctx.db, ctx.rid)
    member = await owned(ctx.db, StaffMember, data.member_id, ctx.rid, "Сотрудник")
    row = PayrollEntry(restaurant_id=ctx.rid, member_id=member.id, kind=data.kind, amount=money(data.amount),
                       entry_date=data.entry_date, comment=data.comment, created_by=ctx.user)
    if data.kind in ("PAYMENT", "TIPS"):
        account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
        if data.kind == "TIPS":
            category = await system_category(ctx.db, ctx.rid, "tips")
        else:
            category = (await ctx.db.execute(select(FinanceCategory).where(
                FinanceCategory.restaurant_id == ctx.rid, FinanceCategory.kind == "payroll")
                .order_by(FinanceCategory.is_active.desc(), FinanceCategory.id))).scalars().first()
            if category is None:
                category = FinanceCategory(restaurant_id=ctx.rid, name="Зарплата", kind="payroll")
                ctx.db.add(category)
                await ctx.db.flush()
        title = "Чаевые" if data.kind == "TIPS" else "Зарплата"
        tx = await add_transaction(ctx, account, category, -row.amount, comment=f"{title}: {member.name}"[:256])
        await ctx.db.flush()
        row.transaction_id = tx.id
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.delete("/entries/{entry_id}")
async def delete_entry(entry_id: int, ctx: Context = Depends(manage)):
    """Ошибочная запись убирается, а деньги возвращаются на счёт встречной операцией."""
    await lock_operations(ctx.db, ctx.rid)
    row = await owned(ctx.db, PayrollEntry, entry_id, ctx.rid, "Начисление")
    if row.transaction_id:
        tx = await ctx.db.get(FinanceTransaction, row.transaction_id)
        await add_transaction(ctx, await ctx.db.get(FinanceAccount, tx.account_id),
                              await ctx.db.get(FinanceCategory, tx.category_id), -tx.amount,
                              comment=f"Отмена: {tx.comment}"[:256])
    await ctx.db.delete(row)
    await ctx.db.commit()
    return {"status": "ok"}
