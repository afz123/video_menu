"""Доставка и самовывоз: приём заказа, подтверждение в кассу и на кухню, отмена."""
import re
import secrets
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.licensing import ModuleAccess, module_enabled
from app.models.dish import Dish
from app.models.operations import DeliveryOrder, SalesOrder
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services.operations import guests, orders
from app.services.operations.common import ZERO, dec, lock_operations, money
from app.services.operations.stock import check_stock

KIND_TITLES = {"DELIVERY": "Доставка", "PICKUP": "Самовывоз"}
MAX_WAITING_PER_PHONE = 3
MAX_WAITING_TOTAL = 200


async def price(db: AsyncSession, restaurant: Restaurant, items: list[dict]) -> list[dict]:
    """Цены и наличие — только из меню: заказ приходит из интернета."""
    refs = [orders.cart_ref(i) for i in items]
    if any(dish_id is None for dish_id, _ in refs):
        raise HTTPException(status_code=404, detail="Блюдо не найдено в меню")
    ids = {dish_id for dish_id, _ in refs}
    dishes = {d.id: d for d in (await db.execute(select(Dish).where(
        Dish.restaurant_id == restaurant.id, Dish.id.in_(ids)))).scalars().all()}
    if ids - dishes.keys():
        raise HTTPException(status_code=404, detail="Блюдо не найдено в меню")
    ordered = {dish_id for dish_id, is_pairing in refs if not is_pairing}
    stopped = [orders.localized(dishes[i].name_translations, restaurant.default_locale) for i in ordered if not dishes[i].is_available]
    if stopped:
        raise HTTPException(status_code=409, detail=f"Закончилось: {', '.join(stopped)}")
    return await orders.price_cart(db, restaurant, [
        {"dish_id": i["dish_id"], "id": i["dish_id"], "quantity": i["quantity"], "comment": i.get("comment") or "",
         "chosen_options": i.get("options") or []} for i in items])


async def create(db: AsyncSession, restaurant: Restaurant, data: dict, source: str) -> DeliveryOrder:
    rules = await guests.program(db, restaurant.id)
    await lock_operations(db, restaurant.id)
    if data.get("client_key"):
        sent = (await db.execute(select(DeliveryOrder).where(
            DeliveryOrder.restaurant_id == restaurant.id, DeliveryOrder.client_key == data["client_key"]))).scalars().first()
        if sent:
            return sent
    kind = data["kind"]
    if not (rules.delivery_enabled if kind == "DELIVERY" else rules.pickup_enabled):
        raise HTTPException(status_code=409, detail=f"{KIND_TITLES[kind]} сейчас не принимается")
    if guests.phone_key(data["guest_phone"]) is None:
        raise HTTPException(status_code=400, detail="Укажите полный номер телефона")
    if kind == "DELIVERY" and len((data.get("address") or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Укажите адрес доставки")
    if data.get("due_time") and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", data["due_time"]):
        raise HTTPException(status_code=400, detail="Время укажите как ЧЧ:ММ")
    if source == "ONLINE":
        waiting = (await db.execute(select(DeliveryOrder.guest_phone).where(
            DeliveryOrder.restaurant_id == restaurant.id, DeliveryOrder.status == "NEW"))).scalars().all()
        own = sum(guests.phone_key(p) == guests.phone_key(data["guest_phone"]) for p in waiting)
        if own >= MAX_WAITING_PER_PHONE or len(waiting) >= MAX_WAITING_TOTAL:
            raise HTTPException(status_code=429, detail="Ваши заказы уже ждут подтверждения. Ресторан скоро перезвонит.")

    cart = await price(db, restaurant, data["items"])
    await check_stock(db, restaurant.id, cart)
    total = money(sum((line["_price"] * line["quantity"] for line in cart), ZERO))
    fee = ZERO
    if kind == "DELIVERY":
        if total < rules.delivery_min_total:
            raise HTTPException(status_code=400, detail=f"Минимальная сумма доставки {rules.delivery_min_total} {restaurant.currency}")
        free = rules.delivery_free_from is not None and total >= rules.delivery_free_from
        fee = ZERO if free else rules.delivery_fee
    row = DeliveryOrder(
        restaurant_id=restaurant.id, kind=kind, status="NEW", source=source, public_token=secrets.token_urlsafe(24),
        guest_name=data["guest_name"].strip(), guest_phone=data["guest_phone"].strip(),
        address=(data.get("address") or "").strip() or None if kind == "DELIVERY" else None,
        comment=(data.get("comment") or "").strip() or None, due_time=data.get("due_time") or None,
        cart=orders.public_cart(cart), items_total=total, fee=fee, client_key=data.get("client_key"))
    db.add(row)
    await db.flush()
    return row


async def confirm(db: AsyncSession, restaurant: Restaurant, row: DeliveryOrder, user: str) -> SalesOrder:
    """Подтверждённый заказ становится счётом в кассе и тикетом на кухне. Цены — те, что видел гость."""
    if row.status != "NEW":
        raise HTTPException(status_code=409, detail="Заказ уже обработан")
    cart = await price(db, restaurant, [
        {"dish_id": line["dish_id"] or line["id"], "quantity": line["quantity"], "comment": line.get("comment"),
         "options": line.get("chosen_options")} for line in row.cart])
    for line, promised in zip(cart, row.cart):
        line["_price"], line["price"] = money(promised["price"]), promised["price"]
    label = f"{KIND_TITLES[row.kind]} {row.id}"
    note = ". ".join(filter(None, [f"К {row.due_time}" if row.due_time else None, row.address, row.comment]))
    request = ServiceRequest(
        restaurant_id=restaurant.id, table_number=label, request_type="order", guest_comment=note or None,
        cart_items=orders.public_cart(cart), subtotal_amount=float(row.items_total), service_charge_amount=0.0,
        total_amount=float(row.items_total + row.fee), currency=restaurant.currency or "TJS", status="PENDING",
        acknowledged_by=user)
    db.add(request)
    await db.flush()
    order = await orders.add_ticket(db, restaurant, request, cart, row.kind, user, delivery_fee=dec(row.fee))
    if module_enabled(restaurant, ModuleAccess.LOYALTY):
        guest = await guests.remember(db, restaurant.id, row.guest_phone, row.guest_name)
        order.guest_id = guest.id if guest else None
    row.order_id, row.status, row.confirmed_at = order.id, "CONFIRMED", datetime.utcnow()
    return order


async def hand_over(db: AsyncSession, row: DeliveryOrder, status: str, courier: Optional[str]) -> None:
    """ON_WAY — отдан курьеру, DONE — у гостя. Кухонный тикет закрывается: блюда уехали."""
    allowed = {"ON_WAY": ("CONFIRMED",), "DONE": ("CONFIRMED", "ON_WAY")}[status]
    if row.status not in allowed or (status == "ON_WAY" and row.kind != "DELIVERY"):
        raise HTTPException(status_code=409, detail="Для заказа с таким статусом это действие недоступно")
    row.status = status
    row.courier = (courier or "").strip()[:64] or row.courier
    if status == "DONE":
        row.done_at = datetime.utcnow()
    order = await db.get(SalesOrder, row.order_id) if row.order_id else None
    for request_id in {i.service_request_id for i in order.items if i.service_request_id} if order else ():
        request = await db.get(ServiceRequest, request_id)
        if request and request.status not in ("COMPLETED", "CANCELLED"):
            orders.set_request_status(request, "COMPLETED")
            await orders.sync_kitchen_status(db, request_id, "COMPLETED")


async def cancel(db: AsyncSession, row: DeliveryOrder, reason: str, user: str, write_off: bool) -> None:
    if row.status in ("DONE", "CANCELLED"):
        raise HTTPException(status_code=409, detail="Заказ уже завершён")
    order = await db.get(SalesOrder, row.order_id) if row.order_id else None
    if order and order.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Счёт уже оплачен: сначала оформите возврат в кассе")
    if order and order.status == "OPEN":
        await orders.cancel_order(db, order, reason, user, write_off)
    else:
        await mark_cancelled(db, row.order_id, reason, row)


async def mark_cancelled(db: AsyncSession, order_id: Optional[int], reason: str, row: Optional[DeliveryOrder] = None) -> None:
    """Счёт отменён или возвращён в кассе — заказ на доставку не должен остаться в работе."""
    if row is None and order_id is not None:
        row = (await db.execute(select(DeliveryOrder).where(DeliveryOrder.order_id == order_id))).scalars().first()
    if row is not None and row.status not in ("DONE", "CANCELLED"):
        row.status, row.cancel_reason = "CANCELLED", reason[:160]
