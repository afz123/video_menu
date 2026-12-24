"""Табель и зарплата. Время смен — местное время ресторана, «ЧЧ:ММ»."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import BackofficeSettings, PayrollEntry, SalesOrder, StaffMember, WorkShift
from app.services.operations.common import ZERO, money, period_bounds


def shift_minutes(start: Optional[str], end: Optional[str]) -> Optional[int]:
    """Длительность смены. Конец раньше начала — смена закончилась после полуночи."""
    if not start or not end:
        return None
    begin, finish = (int(t[:2]) * 60 + int(t[3:]) for t in (start, end))
    return (finish - begin) % (24 * 60)


def late_minutes(shift: WorkShift) -> int:
    """Опоздание к началу смены. Разница больше 12 часов — это приход раньше полуночи, а не опоздание."""
    if not shift.plan_start or not shift.fact_start:
        return 0
    delta = shift_minutes(shift.plan_start, shift.fact_start)
    return delta if delta <= 12 * 60 else 0


def month_share(rate: Decimal, start: date, end: date) -> Decimal:
    """Оклад за часть месяца: по календарным дням каждого месяца периода."""
    total, day = ZERO, start
    while day <= end:
        days = monthrange(day.year, day.month)[1]
        last = min(end, day.replace(day=days))
        total += rate * ((last - day).days + 1) / days
        day = last + timedelta(days=1)
    return total


async def payroll(db: AsyncSession, rid: int, cfg: BackofficeSettings, date_from: date, date_to: date) -> list[dict]:
    """
    Начислено = ставка × часы, смены или доля оклада + процент с продаж + премии − штрафы.
    Чаевые считаются отдельно: это деньги гостей, а не зарплата.
    """
    start, end = period_bounds(cfg, date_from, date_to)
    members = (await db.execute(select(StaffMember).where(StaffMember.restaurant_id == rid)
                                .order_by(StaffMember.name))).scalars().all()
    shifts = defaultdict(list)
    for s in (await db.execute(select(WorkShift).where(
            WorkShift.restaurant_id == rid, WorkShift.work_date >= date_from,
            WorkShift.work_date <= date_to))).scalars().all():
        shifts[s.member_id].append(s)
    entries: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for e in (await db.execute(select(PayrollEntry).where(
            PayrollEntry.restaurant_id == rid, PayrollEntry.entry_date >= date_from,
            PayrollEntry.entry_date <= date_to))).scalars().all():
        entries[e.member_id][e.kind] += e.amount
    sales: dict[str, list] = defaultdict(lambda: [ZERO, ZERO, 0])
    for waiter, total, tip in (await db.execute(
            select(SalesOrder.waiter, SalesOrder.total, SalesOrder.tip_amount).where(
                SalesOrder.restaurant_id == rid, SalesOrder.status == "CLOSED",
                SalesOrder.closed_at >= start, SalesOrder.closed_at < end))).all():
        row = sales[waiter or ""]
        row[0] += total - tip; row[1] += tip; row[2] += 1

    out = []
    for m in members:
        own = shifts[m.id]
        worked = [minutes for s in own if (minutes := shift_minutes(s.fact_start, s.fact_end)) is not None]
        planned = [minutes for s in own if (minutes := shift_minutes(s.plan_start, s.plan_end)) is not None]
        sold, tips, checks = sales[m.login] if m.login else (ZERO, ZERO, 0)
        if m.pay_type == "HOUR":
            base = m.rate * sum(worked) / 60
        elif m.pay_type == "SHIFT":
            base = m.rate * len(worked)
        else:
            base = month_share(m.rate, date_from, date_to) if m.is_active else ZERO
        paid = entries[m.id]
        base, percent = money(base), money(sold * m.sales_percent / 100)
        accrued = base + percent + paid["BONUS"] - paid["FINE"]
        row = {"member_id": m.id, "name": m.name, "position": m.position, "is_active": m.is_active,
               "shifts": len(worked), "hours": round(sum(worked) / 60, 1), "plan_hours": round(sum(planned) / 60, 1),
               "late": sum(1 for s in own if late_minutes(s) > 0), "missed": sum(
                   1 for s in own if s.plan_start and not s.fact_start), "sales": sold, "checks": checks,
               "base": base, "percent": percent, "bonus": paid["BONUS"], "fine": paid["FINE"], "accrued": accrued,
               "paid": paid["PAYMENT"], "due": accrued - paid["PAYMENT"],
               "tips": tips, "tips_paid": paid["TIPS"], "tips_due": tips - paid["TIPS"]}
        if m.is_active or any(row[k] for k in ("shifts", "accrued", "paid", "tips")):
            out.append(row)
    return out
