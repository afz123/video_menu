"""Зал, счета, оплата и кассовые смены."""
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.models.dish import Dish
from app.models.operations import CashShift, FinanceCategory, FinanceTransaction, PaymentMethod, SalesOrder
from app.models.reservation import DiningTable, TableReservation, TableZone
from app.models.service_request import ServiceRequest
from app.services.operations import guests, orders as svc, reports
from app.services.operations.common import business_date, iso, lock_operations, money, owned
from app.services.telegram_service import TelegramService

router = APIRouter(prefix="/pos", tags=["Back-office: касса"])
operate = access(ModuleAccess.POS, "operate_pos")
control = access(ModuleAccess.POS, "cancel_orders")
loyalty = access(ModuleAccess.LOYALTY, "operate_pos")


class CartLine(BaseModel):
    dish_id: int
    quantity: int = Field(1, ge=1, le=svc.MAX_LINE_QUANTITY)
    options: List[str] = []
    comment: Optional[str] = Field(None, max_length=500)
    course: Optional[str] = Field(None, max_length=64)


class AddItems(BaseModel):
    table_number: str = Field(min_length=1, max_length=32)
    guests_count: Optional[int] = Field(None, ge=1, le=500)
    items: List[CartLine] = Field(min_length=1)


class OrderPatch(BaseModel):
    guests_count: Optional[int] = Field(None, ge=1, le=500)
    waiter: Optional[str] = Field(None, max_length=64)
    table_number: Optional[str] = Field(None, min_length=1, max_length=32)


class Discount(BaseModel):
    percent: Decimal = Field(ge=0, le=100)
    reason: str = Field(min_length=2, max_length=160)


class Reason(BaseModel):
    reason: str = Field(min_length=2, max_length=160)
    write_off: bool = False


class Refund(BaseModel):
    reason: str = Field(min_length=2, max_length=160)
    restock: bool = False


class PaymentLine(BaseModel):
    method_id: int
    amount: Decimal = Field(gt=0, le=Decimal("999999999"))


class Payment(BaseModel):
    payments: List[PaymentLine] = []
    tip_amount: Optional[Decimal] = Field(None, ge=0, le=Decimal("999999999"))


class ShiftOpen(BaseModel):
    opening_cash: Optional[Decimal] = Field(None, ge=0)


class ShiftClose(BaseModel):
    actual_cash: Decimal = Field(ge=0)


class CashMove(BaseModel):
    category_id: int
    amount: Decimal = Field(gt=0)
    direction: str = Field(pattern="^(in|out)$")
    comment: Optional[str] = Field(None, max_length=256)


def order_json(o: SalesOrder) -> dict:
    return {
        "id": o.id, "table_number": o.table_number, "status": o.status, "source": o.source, "waiter": o.waiter,
        "guests_count": o.guests_count, "currency": o.currency, "subtotal": o.subtotal,
        "discount_percent": o.discount_percent, "discount_amount": o.discount_amount,
        "discount_reason": o.discount_reason, "service_percent": o.service_percent,
        "service_amount": o.service_amount, "tip_amount": o.tip_amount, "total": o.total,
        "guest_id": o.guest_id, "bonus_amount": o.bonus_amount, "delivery_fee": o.delivery_fee,
        "cost_total": o.cost_total, "cancel_reason": o.cancel_reason, "shift_id": o.shift_id,
        "opened_at": iso(o.opened_at), "closed_at": iso(o.closed_at), "closed_by": o.closed_by,
        "items": [{"id": i.id, "dish_id": i.dish_id, "name": i.name, "quantity": i.quantity, "unit_price": i.unit_price,
                   "amount": i.unit_price * i.quantity, "options": i.options or [], "comment": i.comment,
                   "station": i.station, "status": i.status, "cancel_reason": i.cancel_reason,
                   "price_verified": i.price_verified, "created_at": iso(i.created_at)} for i in o.items],
        "payments": [{"method": p.method_name, "amount": p.amount, "created_at": iso(p.created_at)} for p in o.payments],
    }


async def shift_json(ctx: Context, s: CashShift) -> dict:
    expected = s.expected_cash if s.status == "CLOSED" else await svc.shift_cash(ctx.db, s)
    return {"id": s.id, "status": s.status, "opened_by": s.opened_by, "closed_by": s.closed_by,
            "opened_at": iso(s.opened_at), "closed_at": iso(s.closed_at), "opening_cash": s.opening_cash,
            "expected_cash": expected, "actual_cash": s.actual_cash, "difference": s.difference}


async def tell_owner(ctx: Context, background: BackgroundTasks, text: str) -> None:
    """Событие кассы сразу в чат владельца, если он включил оповещения."""
    target = await reports.event_target(ctx.db, ctx.restaurant, ModuleAccess.POS)
    if target:
        background.add_task(TelegramService.send_message, target[0], target[1], text, exact_chat=True)


async def locked_order(ctx: Context, order_id: int) -> SalesOrder:
    """Сначала блокировка, потом чтение: иначе два кассира закроют один счёт по устаревшему статусу."""
    await lock_operations(ctx.db, ctx.rid)
    return await owned(ctx.db, SalesOrder, order_id, ctx.rid, "Счёт")


@router.get("/floor")
async def floor(ctx: Context = Depends(operate)):
    """Карта зала: свободен, занят, скоро бронь."""
    tables = (await ctx.db.execute(
        select(DiningTable, TableZone).join(TableZone, TableZone.id == DiningTable.zone_id)
        .where(DiningTable.restaurant_id == ctx.rid, DiningTable.is_active.is_(True))
        .order_by(TableZone.floor, TableZone.display_order, DiningTable.id))).all()
    opened = (await ctx.db.execute(select(SalesOrder).where(
        SalesOrder.restaurant_id == ctx.rid, SalesOrder.status == "OPEN").order_by(SalesOrder.opened_at))).scalars().all()
    today = business_date(ctx.settings, datetime.utcnow()).isoformat()
    bookings = (await ctx.db.execute(select(TableReservation).where(
        TableReservation.restaurant_id == ctx.rid, TableReservation.reservation_date == today,
        TableReservation.status.in_(["PENDING", "CONFIRMED"])).order_by(TableReservation.start_time))).scalars().all()

    def order_brief(o: SalesOrder) -> dict:
        active = [i for i in o.items if i.status != "CANCELLED"]
        return {"id": o.id, "total": o.total, "guests_count": o.guests_count, "waiter": o.waiter,
                "opened_at": iso(o.opened_at), "items": len(active), "ready": sum(i.status == "READY" for i in active)}

    by_table = {o.table_number: o for o in opened}
    known = {t.table_number for t, _ in tables}
    result = [{"table_number": t.table_number, "zone": z.name, "floor": z.floor, "capacity": t.max_capacity,
               "order": order_brief(by_table[t.table_number]) if t.table_number in by_table else None,
               "next_booking": next(({"time": b.start_time, "guest": b.guest_name, "guests": b.guests_count}
                                     for b in bookings if b.table_id == t.id), None)} for t, z in tables]
    # Счета за столами, которых нет на схеме, терять нельзя
    result += [{"table_number": o.table_number, "zone": "Доставка и самовывоз" if o.source in svc.OFF_PREMISE else "Вне схемы", "floor": None, "capacity": None,
                "order": order_brief(o), "next_booking": None} for o in opened if o.table_number not in known]
    shift = await svc.open_shift(ctx.db, ctx.rid)
    methods = (await ctx.db.execute(select(PaymentMethod).where(
        PaymentMethod.restaurant_id == ctx.rid, PaymentMethod.is_active.is_(True)).order_by(PaymentMethod.id))).scalars().all()
    return {"currency": ctx.restaurant.currency, "tables": result,
            "shift": await shift_json(ctx, shift) if shift else None,
            "payment_methods": [{"id": m.id, "name": m.name, "is_cash": m.is_cash} for m in methods]}


@router.get("/orders")
async def list_orders(status: Optional[str] = None, limit: int = 100, ctx: Context = Depends(operate)):
    query = select(SalesOrder).where(SalesOrder.restaurant_id == ctx.rid)
    if status:
        query = query.where(SalesOrder.status == status)
    rows = (await ctx.db.execute(query.order_by(SalesOrder.id.desc()).limit(max(1, min(limit, 500))))).scalars().all()
    return [order_json(o) for o in rows]


@router.get("/orders/{order_id}")
async def get_order(order_id: int, ctx: Context = Depends(operate)):
    return await with_guest(ctx, await owned(ctx.db, SalesOrder, order_id, ctx.rid, "Счёт"))


@router.post("/orders")
async def add_items(data: AddItems, background: BackgroundTasks, ctx: Context = Depends(operate)):
    """Официант принимает заказ: позиции попадают в счёт стола и тикетом на экран кухни."""
    db, restaurant = ctx.db, ctx.restaurant
    await lock_operations(db, ctx.rid)
    ids = {line.dish_id for line in data.items}
    query = select(Dish).where(Dish.restaurant_id == ctx.rid, Dish.id.in_(ids))
    if "postgresql" in db.bind.dialect.name:
        query = query.with_for_update()
    dishes = {d.id: d for d in (await db.execute(query)).scalars().all()}
    if ids - dishes.keys():
        raise HTTPException(status_code=404, detail="Блюдо не найдено в меню")
    stopped = [svc.localized(d.name_translations, restaurant.default_locale) for d in dishes.values() if not d.is_available]
    if stopped:
        raise HTTPException(status_code=409, detail=f"На стопе: {', '.join(stopped)}")

    table = data.table_number.strip()
    cart = await svc.price_cart(db, restaurant, [
        {"dish_id": i.dish_id, "id": i.dish_id, "quantity": i.quantity, "comment": i.comment or "",
         "course": i.course, "chosen_options": [{"name": o} for o in i.options]} for i in data.items])
    subtotal = money(sum(line["_price"] * line["quantity"] for line in cart))
    service = money(subtotal * svc.service_percent(restaurant) / 100)
    existing = await svc.open_order_for_table(db, ctx.rid, table)
    request = ServiceRequest(
        restaurant_id=ctx.rid, table_number=table, request_type="repeat_order" if existing else "order",
        cart_items=svc.public_cart(cart), subtotal_amount=float(subtotal), service_charge_amount=float(service),
        total_amount=float(subtotal + service), currency=restaurant.currency or "TJS", status="PENDING",
        acknowledged_by=ctx.user)
    db.add(request)
    await db.flush()
    order = await svc.add_ticket(db, restaurant, request, cart, "STAFF", ctx.user, data.guests_count)
    await db.commit()
    return order_json(order)


@router.patch("/orders/{order_id}")
async def update_order(order_id: int, data: OrderPatch, ctx: Context = Depends(operate)):
    order = await locked_order(ctx, order_id)
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    if data.guests_count is not None:
        order.guests_count = data.guests_count
    if data.waiter is not None:
        order.waiter = data.waiter.strip() or None
    if data.table_number is not None:
        order = await svc.move_order(ctx.db, order, data.table_number.strip())
    await ctx.db.commit()
    return order_json(order)


@router.post("/orders/{order_id}/pay")
async def pay(order_id: int, data: Payment, ctx: Context = Depends(operate)):
    order = await locked_order(ctx, order_id)
    result = await svc.pay_order(ctx.db, order, [p.model_dump() for p in data.payments], ctx.user, data.tip_amount)
    await ctx.db.commit()
    return {**order_json(order), **result}


@router.post("/orders/{order_id}/discount")
async def discount(order_id: int, data: Discount, ctx: Context = Depends(control)):
    order = await locked_order(ctx, order_id)
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    order.discount_percent, order.discount_reason = data.percent, f"{data.reason} ({ctx.user})"[:160]
    svc.recalculate(order)
    await ctx.db.commit()
    return order_json(order)


class GuestLink(BaseModel):
    phone: Optional[str] = Field(None, max_length=32)      # пусто — отвязать гостя
    name: Optional[str] = Field(None, max_length=128)


class BonusSpend(BaseModel):
    amount: Decimal = Field(ge=0, le=Decimal("999999999"))


async def with_guest(ctx: Context, order: SalesOrder) -> dict:
    guest = await guests.locked_guest(ctx.db, order.guest_id) if order.guest_id else None
    return {**order_json(order), "guest": {
        "id": guest.id, "name": guest.name, "phone": guest.phone, "notes": guest.notes, "balance": guest.bonus_balance,
        "limit": await guests.bonus_limit(ctx.db, order) if order.status == "OPEN" else 0} if guest else None}


@router.post("/orders/{order_id}/guest")
async def link_guest(order_id: int, data: GuestLink, ctx: Context = Depends(loyalty)):
    """Привязывает к счёту гостя по телефону. Нового гостя заводит сама."""
    order = await locked_order(ctx, order_id)
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    guest = await guests.remember(ctx.db, ctx.rid, data.phone, data.name) if data.phone else None
    if data.phone and guest is None:
        raise HTTPException(status_code=400, detail="Укажите полный номер телефона")
    order.guest_id, order.bonus_amount = guest.id if guest else None, Decimal(0)
    svc.recalculate(order)
    await ctx.db.commit()
    return await with_guest(ctx, order)


@router.post("/orders/{order_id}/bonus")
async def spend_bonus(order_id: int, data: BonusSpend, ctx: Context = Depends(loyalty)):
    order = await locked_order(ctx, order_id)
    if order.status != "OPEN" or order.guest_id is None:
        raise HTTPException(status_code=409, detail="Сначала привяжите гостя к открытому счёту")
    limit = await guests.bonus_limit(ctx.db, order)
    if data.amount > limit:
        raise HTTPException(status_code=400, detail=f"Можно списать не больше {limit}")
    order.bonus_amount = money(data.amount)
    svc.recalculate(order)
    await ctx.db.commit()
    return await with_guest(ctx, order)


@router.post("/orders/{order_id}/items/{item_id}/cancel")
async def cancel_item(order_id: int, item_id: int, data: Reason, ctx: Context = Depends(control)):
    order = await locked_order(ctx, order_id)
    item = next((i for i in order.items if i.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    await svc.cancel_item(ctx.db, order, item, data.reason, ctx.user, data.write_off)
    await ctx.db.commit()
    return order_json(order)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(order_id: int, data: Reason, ctx: Context = Depends(control)):
    order = await locked_order(ctx, order_id)
    await svc.cancel_order(ctx.db, order, data.reason, ctx.user, data.write_off)
    await ctx.db.commit()
    return order_json(order)


@router.post("/orders/{order_id}/refund")
async def refund(order_id: int, data: Refund, background: BackgroundTasks, ctx: Context = Depends(control)):
    order = await locked_order(ctx, order_id)
    await svc.refund_order(ctx.db, order, data.reason, ctx.user, data.restock)
    await ctx.db.commit()
    await tell_owner(ctx, background, reports.refund_text(ctx.restaurant, order, data.reason, ctx.user))
    return order_json(order)


@router.get("/shifts")
async def list_shifts(ctx: Context = Depends(operate)):
    rows = (await ctx.db.execute(select(CashShift).where(CashShift.restaurant_id == ctx.rid)
                                 .order_by(CashShift.id.desc()).limit(60))).scalars().all()
    return [await shift_json(ctx, s) for s in rows]


@router.post("/shifts/open")
async def open_shift(data: ShiftOpen, ctx: Context = Depends(operate)):
    await lock_operations(ctx.db, ctx.rid)
    shift = await svc.start_shift(ctx.db, ctx.rid, data.opening_cash, ctx.user)
    await ctx.db.commit()
    return await shift_json(ctx, shift)


@router.post("/shifts/close")
async def close_shift(data: ShiftClose, background: BackgroundTasks, ctx: Context = Depends(operate)):
    await lock_operations(ctx.db, ctx.rid)
    shift = await svc.open_shift(ctx.db, ctx.rid)
    if shift is None:
        raise HTTPException(status_code=409, detail="Кассовая смена не открыта")
    await svc.close_shift(ctx.db, shift, data.actual_cash, ctx.user)
    await ctx.db.commit()
    await tell_owner(ctx, background, await reports.shift_summary(ctx.db, ctx.restaurant, shift))
    return await shift_json(ctx, shift)


@router.post("/shifts/cash-move")
async def cash_move(data: CashMove, ctx: Context = Depends(operate)):
    """Внесение и изъятие наличных в течение смены."""
    await lock_operations(ctx.db, ctx.rid)
    shift = await svc.open_shift(ctx.db, ctx.rid)
    if shift is None:
        raise HTTPException(status_code=409, detail="Кассовая смена не открыта")
    category = await owned(ctx.db, FinanceCategory, data.category_id, ctx.rid, "Статья")
    if category.is_system:
        raise HTTPException(status_code=400, detail="Системную статью нельзя выбрать вручную")
    account = await svc.cash_drawer(ctx.db, ctx.rid)
    ctx.db.add(FinanceTransaction(
        restaurant_id=ctx.rid, account_id=account.id, category_id=category.id, shift_id=shift.id,
        amount=money(data.amount) * (1 if data.direction == "in" else -1), comment=data.comment, created_by=ctx.user))
    await ctx.db.commit()
    return await shift_json(ctx, shift)


@router.get("/cash-categories")
async def cash_categories(ctx: Context = Depends(operate)):
    rows = (await ctx.db.execute(select(FinanceCategory).where(
        FinanceCategory.restaurant_id == ctx.rid, FinanceCategory.is_system.is_(False),
        FinanceCategory.is_active.is_(True)).order_by(FinanceCategory.id))).scalars().all()
    return [{"id": c.id, "name": c.name, "kind": c.kind} for c in rows]
