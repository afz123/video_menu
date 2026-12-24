"""То, что гость видит о себе: общий счёт стола, оценка визита, своя бронь."""
from collections import OrderedDict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.restaurants import find_restaurant_by_slug
from app.core import rate_limit
from app.core.database import get_db
from app.core.licensing import ModuleAccess, module_enabled, require_module
from app.core.security import verify_table_signature
from app.models.operations import LoyaltyGuest, SalesOrder, SalesOrderItem
from app.models.reservation import DiningTable, TableReservation, TableZone
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services import table_cart
from app.services.operations import orders as order_service
from app.services.operations.common import ZERO, money, restaurant_now
from app.services.operations.guests import phone_key, program
from app.services.telegram_service import TelegramService, sanitize_tg

router = APIRouter(prefix="/guest", tags=["Гость"])
MIN_SESSION_KEY = 12
VISIT_HOURS = 24
LOW_SCORE = 3
CANCELLABLE = ("PENDING", "CONFIRMED")


class FeedbackIn(BaseModel):
    guest_session_id: str = Field(min_length=MIN_SESSION_KEY, max_length=128)
    score: int = Field(ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=500)


class CartLine(BaseModel):
    uid: str = Field(min_length=8, max_length=64)
    dish_id: Union[int, str]
    name: str = Field(max_length=256)
    quantity: int = Field(ge=1, le=order_service.MAX_LINE_QUANTITY)
    price: float = Field(ge=0, le=99999999, allow_inf_nan=False)
    course: Optional[str] = Field(None, max_length=64)
    comment: Optional[str] = Field(None, max_length=500)
    chosen_options: List[Dict[str, Any]] = Field([], max_length=40)


class TableCartIn(BaseModel):
    table: str = Field(min_length=1, max_length=32)
    token: str = Field(min_length=1, max_length=64)
    guest_session_id: str = Field(min_length=MIN_SESSION_KEY, max_length=64)
    items: List[CartLine] = Field([], max_length=50)


class BookingKey(BaseModel):
    booking_code: str = Field(min_length=4, max_length=16)
    guest_phone: str = Field(min_length=6, max_length=32)


async def restaurant_of(slug: str, db: AsyncSession) -> Restaurant:
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    return restaurant


def flag(restaurant: Restaurant, section: str, name: str) -> bool:
    return ((restaurant.ui_config or {}).get(section) or {}).get(name) is not False


@router.get("/{slug}/table-bill")
async def table_bill(slug: str, table: str, request: Request, guest_session_id: str = "", token: str = "",
                     db: AsyncSession = Depends(get_db)):
    """
    Открытый счёт стола со всеми заказами. Его видит тот, кто за столом: по подписи QR-кода или по ключу сессии,
    из которой в этот счёт уже заказывали. По одному номеру стола чужой счёт не открыть.
    """
    restaurant = await restaurant_of(slug, db)
    require_module(restaurant, ModuleAccess.POS)
    if not flag(restaurant, "cart", "show_table_bill"):
        raise HTTPException(status_code=403, detail="Счёт на телефоне выключен рестораном")
    rate_limit.limit(f"bill:{rate_limit.client_address(request)}", rate_limit.ADDRESS_POLLS, rate_limit.GUEST_WINDOW,
                     "Слишком много запросов подряд")
    order = await order_service.open_order_for_table(db, restaurant.id, table.strip())
    if order is None:
        return {"order": None}
    allowed = bool(token) and verify_table_signature(restaurant.id, table.strip(), token)
    if not allowed and len(guest_session_id) >= MIN_SESSION_KEY:
        allowed = (await db.execute(select(ServiceRequest.id).join(
            SalesOrderItem, SalesOrderItem.service_request_id == ServiceRequest.id).where(
            SalesOrderItem.order_id == order.id, ServiceRequest.guest_session_id == guest_session_id).limit(1))).first()
    return {"order": await bill_json(db, restaurant, order) if allowed else None}


async def bill_json(db: AsyncSession, restaurant: Restaurant, order: SalesOrder) -> dict:
    lines: OrderedDict = OrderedDict()
    for item in order.items:
        if item.status == "CANCELLED":
            continue
        key = (item.dish_id, item.name, item.unit_price, tuple(item.options or []))
        line = lines.setdefault(key, {"name": item.name, "options": item.options or [], "unit_price": item.unit_price,
                                      "quantity": 0, "amount": ZERO})
        line["quantity"] += item.quantity
        line["amount"] += item.unit_price * item.quantity
    bonus = None
    if order.guest_id and module_enabled(restaurant, ModuleAccess.LOYALTY):
        guest = await db.get(LoyaltyGuest, order.guest_id)
        rules = await program(db, restaurant.id)
        if guest:
            earns = max(ZERO, order.total - order.tip_amount - order.delivery_fee) * rules.bonus_earn_percent / Decimal(100)
            bonus = {"balance": guest.bonus_balance, "will_earn": money(earns)}
    return {"id": order.id, "table_number": order.table_number, "currency": order.currency, "items": list(lines.values()),
            "subtotal": order.subtotal, "discount_amount": order.discount_amount, "service_percent": order.service_percent,
            "service_amount": order.service_amount, "tip_amount": order.tip_amount, "bonus_amount": order.bonus_amount,
            "total": order.total, "bonus": bonus}


@router.put("/{slug}/table-cart")
async def share_table_cart(slug: str, data: TableCartIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Что выбирают за столом. Доступ только по подписи QR-кода: по одному номеру чужой стол не увидеть."""
    restaurant = await restaurant_of(slug, db)
    require_module(restaurant, ModuleAccess.ORDERING)
    if not flag(restaurant, "cart", "show_table_cart"):
        raise HTTPException(status_code=403, detail="Общая корзина выключена рестораном")
    rate_limit.limit(f"cart:{rate_limit.client_address(request)}", rate_limit.ADDRESS_POLLS, rate_limit.GUEST_WINDOW,
                     "Слишком много запросов подряд")
    table = data.table.strip()
    if not verify_table_signature(restaurant.id, table, data.token):
        raise HTTPException(status_code=403, detail="Отсканируйте QR-код на столе")
    return await table_cart.sync(db, restaurant, table, data.guest_session_id, [line.model_dump() for line in data.items])


@router.post("/{slug}/feedback")
async def feedback(slug: str, data: FeedbackIn, request: Request, background: BackgroundTasks,
                   db: AsyncSession = Depends(get_db)):
    """Оценка визита без запроса счёта. Ставит тот, кто заказывал; повторная оценка заменяет прежнюю."""
    restaurant = await restaurant_of(slug, db)
    require_module(restaurant, ModuleAccess.SERVICE_DISPATCH)
    if not flag(restaurant, "service_bar", "show_nps_rating"):
        raise HTTPException(status_code=403, detail="Оценка визита выключена рестораном")
    rate_limit.limit(f"guest:{rate_limit.client_address(request)}", rate_limit.ADDRESS_REQUESTS, rate_limit.GUEST_WINDOW,
                     "Слишком много запросов подряд")
    recent = (await db.execute(select(ServiceRequest).where(
        ServiceRequest.restaurant_id == restaurant.id, ServiceRequest.guest_session_id == data.guest_session_id,
        ServiceRequest.created_at >= datetime.utcnow() - timedelta(hours=VISIT_HOURS))
        .order_by(ServiceRequest.id.desc()))).scalars().all()
    if not recent:
        raise HTTPException(status_code=409, detail="Оценить можно после заказа или вызова официанта")
    row = next((r for r in recent if r.request_type == "feedback"), None)
    if row is None:
        row = ServiceRequest(restaurant_id=restaurant.id, table_number=recent[0].table_number, request_type="feedback",
                             guest_session_id=data.guest_session_id, status="COMPLETED", cart_items=[],
                             currency=restaurant.currency)
        db.add(row)
    row.nps_score, row.guest_comment = data.score, (data.comment or "").strip() or None
    await db.commit()
    if data.score <= LOW_SCORE and restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        background.add_task(TelegramService.notify_low_nps_alert, bot_token=restaurant.telegram_bot_token,
                            chat_id=restaurant.telegram_chat_id, restaurant_name=restaurant.name,
                            table_number=row.table_number, nps_score=data.score, guest_comment=row.guest_comment)
    return {"status": "ok"}


async def own_booking(slug: str, data: BookingKey, request: Request, db: AsyncSession) -> tuple[Restaurant, TableReservation]:
    """Код брони вместе с телефоном. Одинаковый ответ на неверный код и чужой телефон не подсказывает подбору."""
    restaurant = await restaurant_of(slug, db)
    require_module(restaurant, ModuleAccess.RESERVATIONS)
    rate_limit.limit(f"own-booking:{rate_limit.client_address(request)}", rate_limit.ADDRESS_BOOKINGS,
                     rate_limit.GUEST_WINDOW, "Слишком много попыток. Подождите несколько минут или позвоните в ресторан.")
    row = (await db.execute(select(TableReservation).where(
        TableReservation.restaurant_id == restaurant.id,
        TableReservation.booking_code == data.booking_code.strip().upper()))).scalar_one_or_none()
    same = row and (phone_key(row.guest_phone) or row.guest_phone) == (phone_key(data.guest_phone) or data.guest_phone.strip())
    if not same:
        raise HTTPException(status_code=404, detail="Бронь не найдена. Проверьте код и телефон.")
    return restaurant, row


async def booking_json(db: AsyncSession, row: TableReservation) -> dict:
    table = await db.get(DiningTable, row.table_id) if row.table_id else None
    zone = await db.get(TableZone, row.zone_id) if row.zone_id else None
    now = (await restaurant_now(db, row.restaurant_id)).strftime("%Y-%m-%d %H:%M")
    return {"booking_code": row.booking_code, "status": row.status, "reservation_date": row.reservation_date,
            "start_time": row.start_time, "end_time": row.end_time, "guests_count": row.guests_count,
            "table_number": table.table_number if table else None, "zone_name": zone.name if zone else None,
            "can_cancel": row.status in CANCELLABLE and f"{row.reservation_date} {row.start_time}" > now}


@router.post("/{slug}/booking")
async def booking_status(slug: str, data: BookingKey, request: Request, db: AsyncSession = Depends(get_db)):
    _, row = await own_booking(slug, data, request, db)
    return await booking_json(db, row)


@router.post("/{slug}/booking/cancel")
async def cancel_booking(slug: str, data: BookingKey, request: Request, background: BackgroundTasks,
                         db: AsyncSession = Depends(get_db)):
    restaurant, row = await own_booking(slug, data, request, db)
    if not (await booking_json(db, row))["can_cancel"]:
        raise HTTPException(status_code=409, detail="Эту бронь уже нельзя отменить здесь. Позвоните в ресторан.")
    row.status = "CANCELLED"
    row.admin_notes = f"{row.admin_notes}\nОтменил гость" if row.admin_notes else "Отменил гость"
    await db.commit()
    if restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        background.add_task(
            TelegramService.send_message, restaurant.telegram_bot_token, restaurant.telegram_chat_id,
            f"<b>Гость отменил бронь {sanitize_tg(row.booking_code)}</b>\n{sanitize_tg(row.guest_name)}, "
            f"{row.reservation_date} в {row.start_time}, гостей: {row.guests_count}")
    return await booking_json(db, row)
