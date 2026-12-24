"""Счета, статьи, операции, расчёты с поставщиками, P&L и движение денег."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.models.operations import FinanceAccount, FinanceCategory, FinanceTransaction, PaymentMethod, Supplier
from app.services.operations import analytics
from app.services.operations.common import (
    ZERO, business_date, iso, lock_operations, money, owned, period_bounds, system_category, zone,
)
from app.services.operations.orders import cash_drawer, open_shift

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


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    kind: Literal["cash", "bank"] = "bank"
    opening_balance: Decimal = ZERO


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    kind: Literal["opex", "payroll", "tax", "other_income", "capex", "owner"]


class MethodIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    account_id: int
    is_active: bool = True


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
            "categories": [{"id": c.id, "name": c.name, "kind": c.kind, "is_system": c.is_system} for c in categories],
            "payment_methods": [{"id": m.id, "name": m.name, "is_cash": m.is_cash, "account_id": m.account_id,
                                 "is_active": m.is_active} for m in methods],
            "suppliers": [{"id": i, **s} for i, s in suppliers.items() if s["received"] or s["paid"]]}


@router.get("/transactions")
async def list_transactions(date_from: date, date_to: date, account_id: Optional[int] = None,
                            ctx: Context = Depends(finance)):
    start, end = period_bounds(ctx.settings, date_from, date_to)
    query = select(FinanceTransaction).where(
        FinanceTransaction.restaurant_id == ctx.rid, FinanceTransaction.occurred_at >= start,
        FinanceTransaction.occurred_at < end)
    if account_id is not None:
        query = query.where(FinanceTransaction.account_id == account_id)
    rows = (await ctx.db.execute(query.order_by(FinanceTransaction.occurred_at.desc(), FinanceTransaction.id.desc())
                                 .limit(500))).scalars().all()
    return [{"id": t.id, "account": t.account.name, "category": t.category.name, "kind": t.category.kind,
             "amount": t.amount, "occurred_at": iso(t.occurred_at), "comment": t.comment, "order_id": t.order_id,
             "supplier_id": t.supplier_id, "created_by": t.created_by} for t in rows]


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
        # Полдень учётного дня: операция не съедет на соседнюю дату
        day = data.occurred_on
        moment = datetime(day.year, day.month, day.day, max(12, ctx.settings.day_start_hour), tzinfo=zone(ctx.settings)) \
            .astimezone(timezone.utc).replace(tzinfo=None)
    row = await add_transaction(ctx, account, category, data.amount if data.direction == "in" else -data.amount,
                                moment, comment=data.comment)
    await ctx.db.commit()
    return {"id": row.id}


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
    row = FinanceCategory(restaurant_id=ctx.rid, name=data.name.strip(), kind=data.kind)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/payment-methods")
async def create_method(data: MethodIn, ctx: Context = Depends(finance)):
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    row = PaymentMethod(restaurant_id=ctx.rid, name=data.name.strip(), account_id=account.id,
                        is_cash=account.kind == "cash", is_active=data.is_active)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.put("/payment-methods/{method_id}")
async def update_method(method_id: int, data: MethodIn, ctx: Context = Depends(finance)):
    row = await owned(ctx.db, PaymentMethod, method_id, ctx.rid, "Способ оплаты")
    account = await owned(ctx.db, FinanceAccount, data.account_id, ctx.rid, "Счёт")
    row.name, row.account_id, row.is_active, row.is_cash = data.name.strip(), account.id, data.is_active, account.kind == "cash"
    await ctx.db.commit()
    return {"id": row.id}
