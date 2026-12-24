"""
Общая корзина стола: гости с подписанным QR видят, что выбирают за столом, и могут отправить всё одним заказом.

Черновик живёт по ключу сессии телефона. У каждой строки свой uid: отправленное запоминается по нему, поэтому
блюдо, которое ушло вместе с заказом стола, телефон хозяина не отправит второй раз.
"""
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import TableCart
from app.models.restaurant import Restaurant
from app.services.operations import orders as order_service

FRESH_MINUTES = 20      # телефон убрали или гость ушёл: черновик больше не показываем
TOUCH_SECONDS = 60      # как часто отмечаем, что телефон ещё за столом
KEEP_DAYS = 1
MAX_SENT = 200          # сколько отправленных строк помним


def _fresh(cart: TableCart) -> bool:
    return bool(cart.items) and cart.seen_at >= datetime.utcnow() - timedelta(minutes=FRESH_MINUTES)


def _raw(line: dict) -> dict:
    """Что нужно, чтобы заново посчитать строку по меню. Остальное, что прислал телефон, не храним."""
    options = [{k: str(o[k])[:128] for k in ("name", "optionName", "group", "modifierName") if o.get(k)}
               for o in line.get("chosen_options") or [] if isinstance(o, dict)]
    return {"uid": line["uid"], "dish_id": line["dish_id"], "quantity": line["quantity"], "name": line["name"], "price": line["price"],
            "course": line.get("course"), "comment": line.get("comment") or "", "chosen_options": options}


async def _own(db: AsyncSession, rid: int, session: str) -> Optional[TableCart]:
    return (await db.execute(select(TableCart).where(
        TableCart.restaurant_id == rid, TableCart.guest_session_id == session).with_for_update())).scalar_one_or_none()


async def sync(db: AsyncSession, restaurant: Restaurant, table: str, session: str, lines: list[dict]) -> dict:
    """Сохраняет черновик телефона и возвращает черновики остальных и строки, которые уже ушли на кухню."""
    rid, now = restaurant.id, datetime.utcnow()
    own = await _own(db, rid, session)
    if own is None:
        await db.execute(delete(TableCart).where(TableCart.restaurant_id == rid, TableCart.seen_at < now - timedelta(days=KEEP_DAYS)))
        own = TableCart(restaurant_id=rid, guest_session_id=session, table_number=table, items=[], view=[], sent={}, request_ids=[], seen_at=now)
        try:
            async with db.begin_nested():
                db.add(own)
        except IntegrityError:      # тот же телефон прислал два запроса сразу
            own = await _own(db, rid, session)
    sent = own.sent or {}
    items = [_raw(line) for line in lines if line["uid"] not in sent]
    if items != own.items or own.table_number != table:
        priced = await order_service.price_cart(db, restaurant, items)
        # Название и цену не из меню показал бы чужой телефон, поэтому такие строки гость отправляет сам
        known = [(raw, line) for raw, line in zip(items, priced) if line["price_verified"]]
        own.items, own.table_number, own.seen_at = items, table, now
        own.view = [{"uid": raw["uid"], "name": line["name"], "quantity": line["quantity"], "price": line["price"],
                     "options": line["_options"], "course": line["course"]} for raw, line in known]
    elif own.seen_at < now - timedelta(seconds=TOUCH_SECONDS):
        own.seen_at = now
    await db.commit()

    rows = (await db.execute(select(TableCart).where(
        TableCart.restaurant_id == rid, TableCart.table_number == table).order_by(TableCart.id))).scalars().all()
    mine, others = {line["uid"] for line in lines}, []
    for number, cart in enumerate(rows, 1):
        # Гость отсканировал QR ещё раз: прежняя вкладка — тот же телефон, а не второй гость
        view = [line for line in cart.view if line["uid"] not in mine]
        if cart.id != own.id and _fresh(cart) and view:
            others.append({"guest": number, "items": [{k: v for k, v in line.items() if k != "uid"} for line in view],
                           "total": round(sum(line["price"] * line["quantity"] for line in view), 2)})
    return {"others": others, "sent": {line["uid"]: sent[line["uid"]] for line in lines if line["uid"] in sent}}


async def collect(db: AsyncSession, rid: int, table: str, session: Optional[str], cart: list[dict],
                  whole: bool) -> tuple[list[dict], list[TableCart]]:
    """
    Корзина для кухни. Вызывать под lock_operations. Строку, которая уже ушла с заказом стола, второй раз не примем.
    whole — добавить черновики остальных телефонов. Возвращает корзину и черновики, которые в неё вошли.
    """
    uids = {line["uid"]: line for line in cart if isinstance(line.get("uid"), str) and 8 <= len(line["uid"]) <= 64}
    if not session or not (uids or whole):
        return cart, []
    rows = (await db.execute(select(TableCart).where(
        TableCart.restaurant_id == rid, (TableCart.table_number == table) | (TableCart.guest_session_id == session))
        .order_by(TableCart.id).with_for_update())).scalars().all()
    if any(uids.keys() & (row.sent or {}).keys() for row in rows):
        raise HTTPException(status_code=409, detail="Эти блюда уже отправили вместе с заказом стола. Проверьте корзину")
    own = next((r for r in rows if r.guest_session_id == session), None)
    for row in rows:    # прежняя вкладка этого же телефона держит те же строки
        repeated = {uid: line.get("quantity") or 1 for uid, line in uids.items() if row is own or any(i["uid"] == uid for i in row.items)}
        if repeated:
            _mark_sent(row, repeated, by_me=True)
    taken = []
    for other in rows if whole else []:
        if other is own or other.table_number != table or not _fresh(other):
            continue
        visible = {line["uid"] for line in other.view}
        lines = [line for line in other.items if line["uid"] in visible]
        if lines:
            cart = [*cart, *lines]
            _mark_sent(other, {line["uid"]: line["quantity"] for line in lines}, by_me=False)
            taken.append(other)
    return cart, taken


def _mark_sent(row: TableCart, lines: dict[str, Any], by_me: bool) -> None:
    sent = {**(row.sent or {}), **{uid: {"quantity": quantity, "by_me": by_me} for uid, quantity in lines.items()}}
    row.sent = dict(list(sent.items())[-MAX_SENT:])
    row.items = [i for i in row.items if i["uid"] not in lines]
    row.view = [i for i in row.view if i["uid"] not in lines]


def remember_request(taken: list[TableCart], request_id: int) -> None:
    """Чьи блюда ушли в общем заказе, тот тоже видит его состояние."""
    for row in taken:
        row.request_ids = [*(row.request_ids or []), request_id][-10:]


async def request_ids(db: AsyncSession, rid: int, session: str) -> list[int]:
    return (await db.execute(select(TableCart.request_ids).where(
        TableCart.restaurant_id == rid, TableCart.guest_session_id == session))).scalar_one_or_none() or []
