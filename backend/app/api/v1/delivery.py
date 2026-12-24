"""Доставка и самовывоз для гостя: условия, заказ и его статус."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.backoffice.delivery import DeliveryIn
from app.core.database import get_db
from app.core.rate_limit import limit_bookings
from app.core.licensing import ModuleAccess, require_module
from app.models.operations import DeliveryOrder, SalesOrder
from app.models.restaurant import Restaurant
from app.services.operations import delivery as svc
from app.services.operations.common import iso
from app.services.operations.guests import program
from app.services.telegram_service import TelegramService

router = APIRouter(prefix="/delivery", tags=["Доставка"])


async def open_restaurant(slug: str, db: AsyncSession) -> Restaurant:
    from app.api.v1.restaurants import find_restaurant_by_slug
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    require_module(restaurant, ModuleAccess.DELIVERY)
    require_module(restaurant, ModuleAccess.POS)   # подтверждённый заказ становится счётом в кассе
    return restaurant


@router.get("/{slug}/config")
async def config(slug: str, db: AsyncSession = Depends(get_db)):
    restaurant = await open_restaurant(slug, db)
    rules = await program(db, restaurant.id)
    await db.commit()
    return {"currency": restaurant.currency, "delivery_enabled": rules.delivery_enabled,
            "pickup_enabled": rules.pickup_enabled, "delivery_fee": rules.delivery_fee,
            "delivery_free_from": rules.delivery_free_from, "delivery_min_total": rules.delivery_min_total}


@router.post("/{slug}/orders")
async def create(slug: str, data: DeliveryIn, request: Request, background: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    restaurant = await open_restaurant(slug, db)
    limit_bookings(request)
    row = await svc.create(db, restaurant, data.model_dump(), "ONLINE")
    await db.commit()
    if restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        background.add_task(
            TelegramService.notify_delivery, restaurant.telegram_bot_token, restaurant.telegram_chat_id,
            f"{svc.KIND_TITLES[row.kind]} {row.id}", row.guest_name, row.guest_phone, row.address, row.comment,
            row.due_time, list(row.cart), float(row.items_total + row.fee), restaurant.currency or "TJS")
    return {"token": row.public_token, "id": row.id, "total": row.items_total + row.fee, "fee": row.fee,
            "currency": restaurant.currency}


@router.get("/orders/{token}")
async def status(token: str, db: AsyncSession = Depends(get_db)):
    """Доступ — по случайному ключу заказа. Имя, телефон и адрес не возвращаются."""
    found = (await db.execute(
        select(DeliveryOrder, SalesOrder).outerjoin(SalesOrder, SalesOrder.id == DeliveryOrder.order_id)
        .where(DeliveryOrder.public_token == token))).first()
    if found is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    row, order = found
    ready = bool(order) and all(i.status in ("READY", "SERVED", "CANCELLED") for i in order.items)
    return {"id": row.id, "kind": row.kind, "status": row.status, "kitchen_ready": ready,
            "total": order.total if order else row.items_total + row.fee, "cancel_reason": row.cancel_reason,
            "created_at": iso(row.created_at)}
