"""План на месяц, платёжный календарь и прогноз денег на счетах."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Iterator, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import (
    BackofficeSettings, FinanceBudget, FinanceCategory, FinanceTransaction, PlannedPayment, StockDocument, Supplier,
)
from app.services.operations import analytics
from app.services.operations.common import ZERO, business_date, money, period_bounds

SALES_WINDOW_DAYS = 28          # четыре полные недели: каждый день недели встречается поровну
BUDGET_KINDS = ("opex", "tax", "other_income", "bank_fee")
INCOME_LINES = ("revenue", "other_income")


# ---------------------------------------------------------------- План и факт

def month_end(month: date) -> date:
    return month.replace(day=monthrange(month.year, month.month)[1])


def previous_month(month: date) -> date:
    return (month - timedelta(days=1)).replace(day=1)


async def month_facts(db: AsyncSession, rid: int, cfg: BackofficeSettings, month: date) -> dict[str, Decimal]:
    pnl = await analytics.profit_and_loss(db, rid, *period_bounds(cfg, month, month_end(month)))
    out = {"revenue": pnl["revenue"], "cogs": pnl["cogs"], "losses": pnl["losses"], "payroll": pnl["payroll"]}
    for line in pnl["lines"]:
        if line["kind"] in BUDGET_KINDS:
            out[f"cat:{line['category_id']}"] = line["amount"] if line["kind"] == "other_income" else -line["amount"]
    out["profit"] = pnl["net_profit"]
    return out


async def month_plan(db: AsyncSession, rid: int, month: date) -> dict[str, Decimal]:
    return dict((await db.execute(select(FinanceBudget.line, FinanceBudget.amount).where(
        FinanceBudget.restaurant_id == rid, FinanceBudget.month == month))).all())


def _tone(kind: str, steady: bool, plan: Decimal, fact: Decimal, elapsed: Decimal) -> Optional[str]:
    """Доход отстаёт от календаря или расход его обгоняет. Аренду платят раз в месяц, с календарём её не сверяем."""
    if not plan or not elapsed:
        return None
    share = fact / plan
    if kind in INCOME_LINES:
        return "warning" if share < elapsed - Decimal("0.05") else "good"
    if share > 1:
        return "critical"
    return "warning" if not steady and share > elapsed + Decimal("0.05") else "good"


async def budget(db: AsyncSession, rid: int, cfg: BackofficeSettings, month: date) -> dict:
    """Статьи месяца: план, факт и доля прошедших дней, чтобы видеть отставание до конца месяца."""
    before = previous_month(month)
    plan, fact = await month_plan(db, rid, month), await month_facts(db, rid, cfg, month)
    old_plan, old_fact = await month_plan(db, rid, before), await month_facts(db, rid, cfg, before)
    categories = (await db.execute(select(FinanceCategory).where(
        FinanceCategory.restaurant_id == rid, FinanceCategory.kind.in_(BUDGET_KINDS)).order_by(FinanceCategory.id))).scalars().all()
    today, days = business_date(cfg, datetime.utcnow()), monthrange(month.year, month.month)[1]
    elapsed = Decimal(min(days, max(0, (today - month).days + 1))) / days

    heads = [("revenue", "Выручка без чаевых", "revenue", False), ("cogs", "Себестоимость блюд", "cogs", False),
             ("losses", "Потери сырья", "losses", False), ("payroll", "Зарплата", "payroll", False)]
    heads += [(f"cat:{c.id}", c.name, c.kind, not (c.is_variable or c.kind == "bank_fee")) for c in categories
              if c.is_active or f"cat:{c.id}" in plan or f"cat:{c.id}" in fact]
    lines = [{"line": line, "name": name, "kind": kind, "plan": plan.get(line), "fact": fact.get(line, ZERO),
              "percent": analytics.percent(fact.get(line, ZERO), plan.get(line) or ZERO),
              "tone": _tone(kind, steady, plan.get(line) or ZERO, fact.get(line, ZERO), elapsed),
              "previous_plan": old_plan.get(line), "previous_fact": old_fact.get(line, ZERO)}
             for line, name, kind, steady in heads]
    known = {x["line"]: x["kind"] for x in lines}
    planned_profit = sum((a if known.get(line) in INCOME_LINES else -a for line, a in plan.items() if line in known), ZERO)
    return {"month": month.isoformat(), "elapsed_percent": round(float(elapsed * 100), 1), "lines": lines,
            "has_plan": bool(plan), "profit_plan": planned_profit if plan else None, "profit_fact": fact["profit"]}


# ---------------------------------------------------------------- Календарь платежей

def next_due(row: PlannedPayment, current: date) -> Optional[date]:
    if row.repeat == "WEEK":
        return current + timedelta(days=7)
    if row.repeat == "MONTH":
        following = month_end(current) + timedelta(days=1)
        return following.replace(day=min(row.day_of_month or current.day, month_end(following).day))
    return None


def occurrences(row: PlannedPayment, until: date) -> Iterator[date]:
    day: Optional[date] = row.due_date
    while day is not None and day <= until:
        yield day
        day = next_due(row, day)


async def supplier_dues(db: AsyncSession, rid: int, cfg: BackofficeSettings) -> list[dict]:
    """Что и когда платить поставщикам. Оплаты и возвраты закрывают сначала старые накладные."""
    suppliers = {s.id: s for s in (await db.execute(select(Supplier).where(Supplier.restaurant_id == rid))).scalars().all()}
    credit: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for supplier_id, amount in (await db.execute(select(FinanceTransaction.supplier_id, FinanceTransaction.amount).where(
            FinanceTransaction.restaurant_id == rid, FinanceTransaction.supplier_id.isnot(None)))).all():
        credit[supplier_id] -= amount
    docs = (await db.execute(
        select(StockDocument.id, StockDocument.supplier_id, StockDocument.doc_type, StockDocument.total,
               StockDocument.posted_at, StockDocument.external_number)
        .where(StockDocument.restaurant_id == rid, StockDocument.status == "POSTED", StockDocument.supplier_id.isnot(None),
               StockDocument.doc_type.in_(["RECEIPT", "SUPPLIER_RETURN"]))
        .order_by(StockDocument.posted_at, StockDocument.id))).all()
    for d in docs:
        if d.doc_type == "SUPPLIER_RETURN":
            credit[d.supplier_id] += d.total
    out = []
    for d in docs:
        if d.doc_type != "RECEIPT":
            continue
        covered = min(max(credit[d.supplier_id], ZERO), d.total)
        credit[d.supplier_id] -= covered
        if d.total > covered:
            supplier = suppliers[d.supplier_id]
            out.append({"supplier_id": d.supplier_id, "title": f"{supplier.name}, накладная {d.external_number or f'№{d.id}'}",
                        "amount": d.total - covered,
                        "due": business_date(cfg, d.posted_at) + timedelta(days=supplier.payment_terms_days)})
    return out


async def expected_sales(db: AsyncSession, rid: int, cfg: BackofficeSettings, today: date) -> dict[int, Decimal]:
    """
    Сколько денег обычно оставляет каждый день недели: средняя выручка за четыре недели за вычетом сырья
    и других расходов, которые растут вместе с продажами. Дни до первой продажи в среднее не входят.
    """
    first = today - timedelta(days=SALES_WINDOW_DAYS)
    start, end = period_bounds(cfg, first, today - timedelta(days=1))
    orders = await analytics._closed_orders(db, rid, start, end)
    if not orders:
        return {}
    pnl = await analytics.profit_and_loss(db, rid, start, end)
    keep = 1 - pnl["variable_costs"] / pnl["revenue"] if pnl["revenue"] else ZERO
    earned: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for o in orders:
        earned[business_date(cfg, o.closed_at).weekday()] += analytics.revenue_of(o)
    opened = min(business_date(cfg, o.closed_at) for o in orders)
    count: dict[int, int] = defaultdict(int)
    for i in range((today - opened).days):
        count[(opened + timedelta(days=i)).weekday()] += 1
    return {w: money(total / count[w] * keep) for w, total in earned.items()}


async def forecast(db: AsyncSession, rid: int, cfg: BackofficeSettings, days: int) -> dict:
    """
    Остаток денег на каждый день вперёд в двух вариантах: только по известным платежам и с обычными продажами.
    Просроченное ложится на сегодня. Продажи считаются с завтрашнего дня.
    """
    today = business_date(cfg, datetime.utcnow())
    until = today + timedelta(days=days - 1)
    planned = (await db.execute(select(PlannedPayment).where(
        PlannedPayment.restaurant_id == rid, PlannedPayment.status == "OPEN").order_by(PlannedPayment.due_date))).scalars().all()
    events: dict[date, list] = defaultdict(list)
    for row in planned:
        for day in occurrences(row, until):
            events[max(day, today)].append({
                "kind": "planned", "id": row.id, "title": row.title, "due": day.isoformat(), "is_next": day == row.due_date,
                "amount": row.amount if row.is_income else -row.amount, "overdue": day < today})
    for due in await supplier_dues(db, rid, cfg):
        if due["due"] <= until:
            events[max(due["due"], today)].append({
                "kind": "supplier", "id": due["supplier_id"], "title": due["title"], "due": due["due"].isoformat(),
                "is_next": True, "amount": -due["amount"], "overdue": due["due"] < today})
    sales = await expected_sales(db, rid, cfg, today)
    start = sum((a["balance"] for a in await analytics.account_balances(db, rid) if a["is_active"]), ZERO)
    known = likely = start
    out = []
    for i in range(days):
        day = today + timedelta(days=i)
        moved = sum((e["amount"] for e in events[day]), ZERO)
        income = sales.get(day.weekday(), ZERO) if i else ZERO
        known, likely = known + moved, likely + moved + income
        out.append({"date": day.isoformat(), "events": events[day], "moved": moved, "sales": income,
                    "balance_known": known, "balance_likely": likely})

    def gap(key: str) -> Optional[dict]:
        short = next((d for d in out if d[key] < 0), None)
        return short and {"date": short["date"], "amount": -min(d[key] for d in out)}

    flat = [e for d in out for e in d["events"]]
    return {"start": start, "days": out, "gap_known": gap("balance_known"), "gap_likely": gap("balance_likely"),
            "has_sales": bool(sales), "to_pay": -sum((e["amount"] for e in flat if e["amount"] < 0), ZERO),
            "to_receive": sum((e["amount"] for e in flat if e["amount"] > 0), ZERO),
            "overdue": -sum((e["amount"] for e in flat if e["overdue"] and e["amount"] < 0), ZERO)}
