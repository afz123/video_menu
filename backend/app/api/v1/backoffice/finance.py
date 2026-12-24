"""Счета, статьи, операции, расчёты с поставщиками, P&L и движение денег."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.v1.backoffice.deps import Context, access, add_transaction
from app.core.licensing import ModuleAccess
from app.models.operations import (
    CashShift, FinanceAccount, FinanceBudget, FinanceCategory, FinanceTransaction, PaymentMethod, PayrollEntry, PlannedPayment, Supplier,
)
from app.services.operations import analytics, audit, planning
from app.services.operations.common import (
    ZERO, business_date, iso, lock_operations, money, noon, owned, period_bounds, system_category,
)

router = APIRouter(prefix="/finance", tags=["Back-office: финансы"])
finance = access(ModuleAccess.FINANCE, "manage_finance")
Amount = Field(gt=0, le=Decimal("99999999999"))


class TransactionIn(BaseModel):
    account_id: int
    category_id: int
    amount: Decimal = Amount
    direction: Literal["in", "out"]
    occurred_on: Optional[date] = None
    comment: Optional[str] = Field(None, max_length=256)


class SupplierPayment(BaseModel):
    supplier_id: int
    account_id: int
    amount: Decimal = Amount
    comment: Optional[str] = Field(None, max_length=256)


class Transfer(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: Decimal = Amount
    comment: Optional[str] = Field(None, max_length=256)


class Reversal(BaseModel):
    reason: str = Field(min_length=2, max_length=160)


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    kind: Literal["cash", "bank"] = "bank"
    opening_balance: Decimal = ZERO


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    kind: Literal["opex", "payroll", "tax", "other_income", "capex", "owner"]
    is_variable: bool = False


class CategoryEdit(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    is_variable: bool = False
    is_active: bool = True


class BudgetLine(BaseModel):
    line: str = Field(pattern=r"^(revenue|cogs|losses|payroll|cat:\d{1,9})$")
    amount: Optional[Decimal] = Field(None, ge=0, le=Decimal("99999999999"))      # пусто — плана по статье нет


class BudgetIn(BaseModel):
    month: date
    lines: List[BudgetLine] = Field(min_length=1, max_length=300)


class PlannedIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    category_id: int
    amount: Decimal = Amount
    direction: Literal["in", "out"] = "out"
    due_date: date
    repeat: Literal["NONE", "WEEK", "MONTH"] = "NONE"


class PlannedPay(BaseModel):
    account_id: int
    due_date: date                    # какой срок оплачивают: второе нажатие не проведёт платёж ещё раз
    amount: Optional[Decimal] = Field(None, gt=0, le=Decimal("99999999999"))


class MethodIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    account_id: int
    is_active: bool = True
    fee_percent: Decimal = Field(ZERO, ge=0, lt=100)      # комиссия банка


@router.get("/overview")
async def overview(date_from: date, date_to: date, ctx: Context = Depends(finance)):
    start, end = period_bounds(ctx.settings, date_from, date_to)
    categories = (await ctx.db.execute(select(FinanceCategory).where(
        FinanceCategory.restaurant_id == ctx.rid, FinanceCategory.is_active.is_(True)).order_by(FinanceCategory.id))).scalars().all()
    methods = (await ctx.db.execute(select(PaymentMethod).where(PaymentMethod.restaurant_id == ctx.rid)
                                    .order_by(PaymentMethod.id))).scalars().all()
    suppliers = await analytics.supplier_balances(ctx.db, ctx.rid)
    return {"currency": ctx.restaurant.currency, "accounts": await analytics.account_balances(ctx.db, ctx.rid),
            "pnl": await analytics.profit_and_loss(ctx.db, ctx.rid, start, end),
            "cash_flow": await analytics.cash_flow(ctx.db, ctx.rid, start, end),
            "categories": [{"id": c.id, "name": c.name, "kind": c.kind, "is_system": c.is_system,
                            "is_variable": c.is_variable} for c in categories],
            "payment_methods": [{"id": m.id, "name": m.name, "is_cash": m.is_cash, "account_id": m.account_id,
                                 "is_active": m.is_active, "fee_percent": m.fee_percent} for m in methods],
            "suppliers": [{"id": i, **s} for i, s in suppliers.items() if s["received"] or s["paid"]]}


@router.get("/transactions")
async def list_transactions(date_from: date, date_to: date, account_id: Optional[int] = None, category_id: Optional[int] = None,
                            limit: int = Query(200, ge=1, le=500), offset: int = Query(0, ge=0), ctx: Context = Depends(finance)):
    """Операции страницами. Итоги — по всему отбору, а не по странице."""
    start, end = period_bounds(ctx.settings, date_from, date_to)
    tx = FinanceTransaction
    where = [tx.restaurant_id == ctx.rid, tx.occurred_at >= start, tx.occurred_at < end]
    if account_id is not None:
        where.append(tx.account_id == account_id)
    if category_id is not None:
        where.append(tx.category_id == category_id)
    total, came, gone = (await ctx.db.execute(select(
        func.count(tx.id), func.sum(tx.amount).filter(tx.amount > 0), func.sum(tx.amount).filter(tx.amount < 0)).where(*where))).one()
    rows = (await ctx.db.execute(select(tx).where(*where).order_by(tx.occurred_at.desc(), tx.id.desc())
                                 .limit(limit).offset(offset))).scalars().all()
    reversed_ids = set((await ctx.db.execute(select(FinanceTransaction.reverses_id).where(
        FinanceTransaction.restaurant_id == ctx.rid, FinanceTransaction.reverses_id.in_([t.id for t in rows])))).scalars().all())
    return {"total": total, "income": money(came or 0), "expense": -money(gone or 0), "items": [{"reverses_id": t.reverses_id, "is_reversed": t.id in reversed_ids,
             "can_reverse": t.id not in reversed_ids and t.reverses_id is None and t.order_id is None
             and t.category.kind != "cash_diff",
             "id": t.id, "account": t.account.name, "category": t.category.name, "kind": t.category.kind,
             "amount": t.amount, "occurred_at": iso(t.occurred_at), "comment": t.comment, "order_id": t.order_id,
             "supplier_id": t.supplier_id, "created_by": t.created_by} for t in rows]}


@router.post("/transactions")
async def create_transaction(data: TransactionIn, ctx: Context = Depends(finance)):
    await lock_operations(ctx.db, ctx.rid)
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    category = await owned(ctx.db, FinanceCategory, data.category_id, ctx.rid, "Статья")
    if category.is_system:
        raise HTTPException(status_code=400, detail="Системную статью нельзя выбрать вручную")
    moment = None
    today = business_date(ctx.settings, datetime.utcnow())
    if data.occurred_on and data.occurred_on != today:
        if data.occurred_on > today:
            raise HTTPException(status_code=400, detail="Дата операции в будущем")
        moment = noon(ctx.settings, data.occurred_on)
    row = await add_transaction(ctx, account, category, data.amount if data.direction == "in" else -data.amount,
                                moment, comment=data.comment)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/transactions/{transaction_id}/reverse")
async def reverse_transaction(transaction_id: int, data: Reversal, ctx: Context = Depends(finance)):
    """
    Исправляет ошибочную операцию встречной, той же датой: журнал не переписывается, а отчёт периода становится верным.
    Перевод отменяется с обеих сторон.
    """
    await lock_operations(ctx.db, ctx.rid)
    row = await owned(ctx.db, FinanceTransaction, transaction_id, ctx.rid, "Операция")
    if row.reverses_id is not None or (await ctx.db.execute(select(FinanceTransaction.id).where(
            FinanceTransaction.reverses_id == row.id))).first():
        raise HTTPException(status_code=409, detail="Эта операция уже исправлена")
    if row.order_id is not None:
        raise HTTPException(status_code=409, detail="Оплату счёта исправляют возвратом в кассе")
    if row.category.kind == "cash_diff":
        raise HTTPException(status_code=409, detail="Расхождение кассы появляется при пересчёте смены, вручную его не исправляют")
    if (await ctx.db.execute(select(PayrollEntry.id).where(PayrollEntry.transaction_id == row.id))).first():
        raise HTTPException(status_code=409, detail="Выплату сотруднику удаляют в разделе «Персонал»")
    legs = [row] if row.transfer_key is None else (await ctx.db.execute(select(FinanceTransaction).where(
        FinanceTransaction.restaurant_id == ctx.rid, FinanceTransaction.transfer_key == row.transfer_key))).scalars().all()
    for leg in legs:
        shift = await ctx.db.get(CashShift, leg.shift_id) if leg.shift_id else None
        if shift is not None and shift.status == "CLOSED":
            raise HTTPException(status_code=409, detail=f"Смена №{shift.id} закрыта и пересчитана. Проведите доход или расход сегодняшним днём")
    for leg in legs:
        ctx.db.add(FinanceTransaction(
            restaurant_id=ctx.rid, account_id=leg.account_id, category_id=leg.category_id, amount=-leg.amount,
            occurred_at=leg.occurred_at, comment=f"Исправление операции №{leg.id}: {data.reason}"[:256],
            supplier_id=leg.supplier_id, shift_id=leg.shift_id, transfer_key=leg.transfer_key, reverses_id=leg.id,
            created_by=ctx.user))
    audit.record(ctx.db, ctx.rid, ctx.user, "finance", f"Исправил операцию {row.id}, {row.category.name}", row.amount, data.reason)
    await ctx.db.commit()
    return {"reversed": [leg.id for leg in legs]}


@router.post("/supplier-payments")
async def pay_supplier(data: SupplierPayment, ctx: Context = Depends(finance)):
    await lock_operations(ctx.db, ctx.rid)
    supplier = await owned(ctx.db, Supplier, data.supplier_id, ctx.rid, "Поставщик")
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    row = await add_transaction(ctx, account, await system_category(ctx.db, ctx.rid, "supplier"), -data.amount,
                                supplier_id=supplier.id, comment=data.comment or f"Оплата: {supplier.name}")
    await ctx.db.commit()
    return {"id": row.id, "debt": (await analytics.supplier_balances(ctx.db, ctx.rid))[supplier.id]["debt"]}


@router.post("/transfers")
async def transfer(data: Transfer, ctx: Context = Depends(finance)):
    if data.from_account_id == data.to_account_id:
        raise HTTPException(status_code=400, detail="Выберите разные счета")
    await lock_operations(ctx.db, ctx.rid)
    source = await owned(ctx.db, FinanceAccount, data.from_account_id, ctx.rid, "Счёт")
    target = await owned(ctx.db, FinanceAccount, data.to_account_id, ctx.rid, "Счёт")
    category, key = await system_category(ctx.db, ctx.rid, "transfer"), uuid.uuid4().hex
    comment = data.comment or f"{source.name} → {target.name}"
    await add_transaction(ctx, source, category, -data.amount, transfer_key=key, comment=comment[:256])
    await add_transaction(ctx, target, category, data.amount, transfer_key=key, comment=comment[:256])
    await ctx.db.commit()
    return {"transfer_key": key}


@router.post("/accounts")
async def create_account(data: AccountIn, ctx: Context = Depends(finance)):
    row = FinanceAccount(restaurant_id=ctx.rid, name=data.name.strip(), kind=data.kind, opening_balance=money(data.opening_balance))
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/categories")
async def create_category(data: CategoryIn, ctx: Context = Depends(finance)):
    row = FinanceCategory(restaurant_id=ctx.rid, name=data.name.strip(), kind=data.kind, is_variable=data.is_variable)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.put("/categories/{category_id}")
async def update_category(category_id: int, data: CategoryEdit, ctx: Context = Depends(finance)):
    """Вид статьи не меняется: прошлые операции переехали бы в другой раздел отчёта."""
    row = await owned(ctx.db, FinanceCategory, category_id, ctx.rid, "Статья")
    if row.is_system:
        raise HTTPException(status_code=400, detail="Системную статью менять нельзя")
    row.name, row.is_variable, row.is_active = data.name.strip(), data.is_variable, data.is_active
    await ctx.db.commit()
    return {"id": row.id}


# ---------------------------------------------------------------- План на месяц

@router.get("/budget")
async def get_budget(month: date, ctx: Context = Depends(finance)):
    return {"currency": ctx.restaurant.currency, **await planning.budget(ctx.db, ctx.rid, ctx.settings, month.replace(day=1))}


@router.put("/budget")
async def save_budget(data: BudgetIn, ctx: Context = Depends(finance)):
    await lock_operations(ctx.db, ctx.rid)
    month = data.month.replace(day=1)
    own = {f"cat:{i}" for i in (await ctx.db.execute(select(FinanceCategory.id).where(
        FinanceCategory.restaurant_id == ctx.rid, FinanceCategory.kind.in_(planning.BUDGET_KINDS)))).scalars().all()}
    if any(x.line.startswith("cat:") and x.line not in own for x in data.lines):
        raise HTTPException(status_code=404, detail="Статья плана не найдена")
    known = {b.line: b for b in (await ctx.db.execute(select(FinanceBudget).where(
        FinanceBudget.restaurant_id == ctx.rid, FinanceBudget.month == month))).scalars().all()}
    for x in {x.line: x for x in data.lines}.values():
        row = known.get(x.line)
        if x.amount is None:
            if row is not None:
                await ctx.db.delete(row)
        elif row is None:
            ctx.db.add(FinanceBudget(restaurant_id=ctx.rid, month=month, line=x.line, amount=money(x.amount)))
        else:
            row.amount = money(x.amount)
    await ctx.db.commit()
    return await get_budget(month, ctx)


# ---------------------------------------------------------------- Календарь платежей

@router.get("/calendar")
async def get_calendar(days: int = Query(30, ge=7, le=92), ctx: Context = Depends(finance)):
    return {"currency": ctx.restaurant.currency, **await planning.forecast(ctx.db, ctx.rid, ctx.settings, days)}


async def planned_category(ctx: Context, data: PlannedIn) -> FinanceCategory:
    category = await owned(ctx.db, FinanceCategory, data.category_id, ctx.rid, "Статья")
    if category.is_system:
        raise HTTPException(status_code=400, detail="Системную статью нельзя выбрать вручную")
    return category


@router.post("/planned")
async def create_planned(data: PlannedIn, ctx: Context = Depends(finance)):
    category = await planned_category(ctx, data)
    row = PlannedPayment(
        restaurant_id=ctx.rid, title=data.title.strip(), category_id=category.id, amount=money(data.amount),
        is_income=data.direction == "in", due_date=data.due_date, repeat=data.repeat, day_of_month=data.due_date.day, created_by=ctx.user)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.get("/planned")
async def list_planned(ctx: Context = Depends(finance)):
    rows = (await ctx.db.execute(select(PlannedPayment).where(
        PlannedPayment.restaurant_id == ctx.rid, PlannedPayment.status == "OPEN")
        .order_by(PlannedPayment.due_date, PlannedPayment.id))).scalars().all()
    return [{"id": r.id, "title": r.title, "category_id": r.category_id, "category": r.category.name, "amount": r.amount,
             "direction": "in" if r.is_income else "out", "due_date": r.due_date.isoformat(), "repeat": r.repeat} for r in rows]


async def open_planned(ctx: Context, planned_id: int) -> PlannedPayment:
    await lock_operations(ctx.db, ctx.rid)
    row = await owned(ctx.db, PlannedPayment, planned_id, ctx.rid, "Платёж")
    await ctx.db.refresh(row, attribute_names=["status", "due_date"])
    if row.status != "OPEN":
        raise HTTPException(status_code=409, detail="Этот платёж уже закрыт")
    return row


@router.put("/planned/{planned_id}")
async def update_planned(planned_id: int, data: PlannedIn, ctx: Context = Depends(finance)):
    row = await open_planned(ctx, planned_id)
    row.category_id = (await planned_category(ctx, data)).id
    row.title, row.amount, row.is_income, row.repeat = data.title.strip(), money(data.amount), data.direction == "in", data.repeat
    row.due_date, row.day_of_month = data.due_date, data.due_date.day
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/planned/{planned_id}/pay")
async def pay_planned(planned_id: int, data: PlannedPay, ctx: Context = Depends(finance)):
    """Проводит платёж и переносит повторяющийся на следующий срок."""
    row = await open_planned(ctx, planned_id)
    if row.due_date != data.due_date:
        raise HTTPException(status_code=409, detail="Этот срок уже оплачен. Обновите страницу")
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    category = await owned(ctx.db, FinanceCategory, row.category_id, ctx.rid, "Статья")
    amount = money(data.amount if data.amount is not None else row.amount)
    operation = await add_transaction(ctx, account, category, amount if row.is_income else -amount, comment=row.title)
    following = planning.next_due(row, row.due_date)
    row.status, row.due_date = ("OPEN", following) if following else ("DONE", row.due_date)
    await ctx.db.commit()
    return {"id": operation.id, "next": following.isoformat() if following else None}


@router.delete("/planned/{planned_id}")
async def cancel_planned(planned_id: int, ctx: Context = Depends(finance)):
    row = await open_planned(ctx, planned_id)
    row.status = "CANCELLED"
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/payment-methods")
async def create_method(data: MethodIn, ctx: Context = Depends(finance)):
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    row = PaymentMethod(restaurant_id=ctx.rid, name=data.name.strip(), account_id=account.id,
                        is_cash=account.kind == "cash", is_active=data.is_active, fee_percent=data.fee_percent)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.put("/payment-methods/{method_id}")
async def update_method(method_id: int, data: MethodIn, ctx: Context = Depends(finance)):
    row = await owned(ctx.db, PaymentMethod, method_id, ctx.rid, "Способ оплаты")
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    row.name, row.account_id, row.is_active, row.is_cash = data.name.strip(), account.id, data.is_active, account.kind == "cash"
    row.fee_percent = data.fee_percent
    await ctx.db.commit()
    return {"id": row.id}
