"""Счета столов, кассовые смены, оплата и возврат. Все суммы считает сервер."""
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.licensing import ModuleAccess, module_enabled
from app.models.category import Category
from app.models.dish import Dish
from app.models.operations import (
    CashShift, DishProduction, FinanceAccount, FinanceCategory, FinanceTransaction, OrderPayment, PaymentMethod,
    SalesOrder, SalesOrderItem, StaffMember, StockMovement, TableCart,
)
from app.models.reservation import DiningTable
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services.operations.common import (
    ZERO, get_settings, lock_operations, money, owned, qty, system_category,
)
from app.services.operations import guests
from app.services.operations.stock import (
    Ledger, RecipeBook, SaleWarehouses, check_stock, current_costs, recipe_cost, refresh_stop_list,
)

MAX_LINE_QUANTITY = 999
MAX_ITEM_PRICE = Decimal("99999999")     # выше — опечатка или подделка, а сумма счёта не поместится в базу
MAX_GUEST_TIP_PERCENT = Decimal(100)     # чаевые, которые гость сам добавляет к заказу
OFF_PREMISE = ("DELIVERY", "PICKUP")   # источники счёта без стола


def service_percent(restaurant: Restaurant) -> Decimal:
    if not module_enabled(restaurant, ModuleAccess.GUEST_FINANCE):
        return ZERO
    # В конструкторе интерфейса сказано: «при выключении сбор не начисляется»
    if (restaurant.ui_config.get("cart") or {}).get("show_service_charge") is False:
        return ZERO
    value = restaurant.service_charge_percent
    return Decimal(str(10.0 if value is None else value))


def localized(names: Any, locale: Optional[str]) -> str:
    if not isinstance(names, dict):
        return str(names or "")
    value = names.get(locale or "ru") or names.get("ru") or next((v for v in names.values() if v), "")
    return str(value)


def in_hours(start: Optional[str], end: Optional[str], now: str) -> bool:
    """Часы подачи раздела «ЧЧ:ММ». Конец раньше начала — подают до утра. Без часов — всегда."""
    if not start or not end or start == end:
        return True
    return start <= now <= end if start < end else now >= start or now <= end


def option_names(raw: Any) -> list[str]:
    """Клиенты присылают опции строками, {name} или {optionName}."""
    out = []
    for opt in raw or []:
        name = opt if isinstance(opt, str) else (opt.get("name") or opt.get("optionName")) if isinstance(opt, dict) else None
        if name:
            out.append(str(name))
    return out


def cart_ref(item: dict) -> tuple[Optional[int], bool]:
    """Блюдо из корзины: «15» — само блюдо, «pairing_15_1766600000» — рекомендация к нему."""
    match = re.fullmatch(r"([0-9]{1,9})|pairing_([0-9]{1,9})_[0-9]+", str(item.get("dish_id") or item.get("id") or ""))
    return (int(match.group(1) or match.group(2)), bool(match.group(2))) if match else (None, False)


def menu_options(dish: Dish, raw: Any) -> tuple[list[dict], list[str]]:
    """
    Выбранные опции с группой и ценой из меню и отдельно названия, которых в меню нет.
    Если клиент указал группу, ищем только в ней: «Двойной» может быть и у соуса, и у сыра.
    """
    groups = [g for g in dish.modifiers or [] if isinstance(g, dict)]
    known, unknown = [], []
    for opt in raw or []:
        for name in option_names([opt]):
            asked = (opt.get("group") or opt.get("modifierName")) if isinstance(opt, dict) else None
            scope = [g for g in groups if asked and g.get("name") == asked] or groups
            found = [{"group": g.get("name"), "name": o["name"], "price": float(o.get("price") or 0)}
                     for g in scope for o in g.get("options") or [] if isinstance(o, dict) and o.get("name") == name]
            known += [f for f in found if f not in known]
            if not found:
                unknown.append(name)
    return known, unknown


def pairing_line(dish: Dish, locale: Optional[str]) -> Optional[dict]:
    """Рекомендация к блюду: цена из поля или из текста «Бокал Malbec (120 TJS)», как её видит гость."""
    pairing = next(iter(dish.pairings or []), None)
    if not isinstance(pairing, dict):
        return None
    text = str(pairing.get("text") or "")
    in_text = re.search(r"\((\d+(?:[.,]\d+)?)\s*[A-Za-zА-Яа-я]*\)", text)
    try:
        price = money(pairing.get("price") or (in_text.group(1).replace(",", ".") if in_text else 0))
    except ArithmeticError:
        return None
    if not price.is_finite() or price <= 0:
        return None
    title = re.sub(r"^(Идеально сочетается с:\s*|Рекомендация:\s*)", "", str(pairing.get("name") or text), flags=re.I)
    return {"name": title, "_price": price, "_options": [],
            "chosen_options": [{"group": "Рекомендация к", "name": localized(dish.name_translations, locale), "price": 0}]}


async def price_cart(db: AsyncSession, restaurant: Restaurant, cart: list[dict]) -> list[dict]:
    """
    Собирает корзину заново по меню: название, опции и цену даёт сервер, от клиента остаются количество, курс
    и комментарий. Чего в меню нет, остаётся с ценой клиента и пометкой price_verified=False: её видит персонал.
    """
    refs = [cart_ref(item) for item in cart]
    ids = {dish_id for dish_id, _ in refs if dish_id}
    rows = (await db.execute(
        select(Dish, Category, DishProduction)
        .join(Category, Category.id == Dish.category_id)
        .outerjoin(DishProduction, DishProduction.dish_id == Dish.id)
        .where(Dish.restaurant_id == restaurant.id, Dish.id.in_(ids)))).all() if ids else []
    menu = {dish.id: (dish, category, production) for dish, category, production in rows}

    result = []
    for item, (dish_id, is_pairing) in zip(cart, refs):
        try:
            quantity = int(item.get("quantity") or 1)
            client_price = money(item.get("total_price") or item.get("price") or 0)
        except (TypeError, ValueError, ArithmeticError):
            raise HTTPException(status_code=400, detail="Некорректное количество или цена позиции")
        if not 1 <= quantity <= MAX_LINE_QUANTITY or not client_price.is_finite() \
                or not 0 <= client_price <= MAX_ITEM_PRICE:
            raise HTTPException(status_code=400, detail="Некорректное количество или цена позиции")
        names = option_names(item.get("chosen_options"))
        line = {
            "id": item.get("id") or item.get("dish_id"), "dish_id": None, "quantity": quantity,
            "name": str(item.get("name") or "Позиция не из меню"), "price_verified": False,
            "currency": restaurant.currency or "TJS", "course": item.get("course") or None,
            "comment": str(item.get("comment") or ""), "station": None,
            "chosen_options": [{"name": n, "price": 0} for n in names], "_options": names, "_price": client_price,
            "_category_id": None, "_category": None, "_cook_minutes": None,
        }
        entry = menu.get(dish_id)
        if entry and is_pairing:
            pairing = pairing_line(entry[0], restaurant.default_locale)
            if pairing:
                line.update(pairing, price_verified=True)
        elif entry:
            dish, category, production = entry
            known, unknown = menu_options(dish, item.get("chosen_options"))
            line.update({
                "dish_id": dish.id, "price_verified": not unknown,
                "name": localized(dish.name_translations, restaurant.default_locale),
                "station": production.station if production else None,
                "chosen_options": known + [{"name": n, "price": 0} for n in unknown],
                "_options": [o["name"] for o in known] + unknown,
                "_price": money(Decimal(str(dish.price)) + sum((Decimal(str(o["price"])) for o in known), ZERO)),
                "_category_id": category.id, "_category": localized(category.name_translations, restaurant.default_locale),
                "_cook_minutes": production.cook_minutes if production else None,
            })
        line["price"] = float(line["_price"])
        result.append(line)
    return result


def public_cart(cart: list[dict]) -> list[dict]:
    """Корзина для JSON-поля тикета: без служебных ключей."""
    return [{k: v for k, v in line.items() if not k.startswith("_")} for line in cart]


def recalculate(order: SalesOrder) -> None:
    active = [i for i in order.items if i.status != "CANCELLED"]
    order.subtotal = money(sum((i.unit_price * i.quantity for i in active), ZERO))
    order.discount_amount = money(order.subtotal * order.discount_percent / 100)
    base = order.subtotal - order.discount_amount
    order.service_amount = money(base * order.service_percent / 100)
    # Бонусами оплачивают только блюда, поэтому после отмены позиций списание не может их превысить
    order.bonus_amount = min(order.bonus_amount or ZERO, base)
    order.total = money(base + order.service_amount + (order.delivery_fee or ZERO) + order.tip_amount - order.bonus_amount)


async def open_shift(db: AsyncSession, restaurant_id: int) -> Optional[CashShift]:
    return (await db.execute(
        select(CashShift).where(CashShift.restaurant_id == restaurant_id, CashShift.status == "OPEN")
        .order_by(CashShift.id.desc()))).scalars().first()


async def open_order_for_table(db: AsyncSession, restaurant_id: int, table: str) -> Optional[SalesOrder]:
    return (await db.execute(
        select(SalesOrder).where(
            SalesOrder.restaurant_id == restaurant_id, SalesOrder.table_number == table,
            SalesOrder.status == "OPEN").order_by(SalesOrder.id.desc()))).scalars().first()


async def table_waiter(db: AsyncSession, restaurant_id: int, table: str) -> Optional[str]:
    """За кем закреплён стол. Ему идут продажи и чаевые, в том числе с заказов по QR."""
    return (await db.execute(select(DiningTable.waiter).where(
        DiningTable.restaurant_id == restaurant_id, DiningTable.table_number == table,
        DiningTable.is_active.is_(True), DiningTable.waiter.isnot(None)))).scalars().first()


async def add_ticket(db: AsyncSession, restaurant: Restaurant, request: ServiceRequest, cart: list[dict],
                     source: str, waiter: Optional[str] = None, guests: Optional[int] = None,
                     delivery_fee: Optional[Decimal] = None) -> SalesOrder:
    """
    Добавляет тикет кухни в открытый счёт стола, при необходимости открывая новый.
    delivery_fee задан — это доставка или самовывоз: сбора за обслуживание в зале нет.
    """
    await lock_operations(db, restaurant.id)
    await check_stock(db, restaurant.id, cart)
    waiter = await table_waiter(db, restaurant.id, request.table_number) or waiter
    order = await open_order_for_table(db, restaurant.id, request.table_number)
    if order is None:
        order = SalesOrder(
            restaurant_id=restaurant.id, table_number=request.table_number, source=source, status="OPEN",
            waiter=waiter, guests_count=guests or 1, currency=restaurant.currency or "TJS",
            discount_percent=ZERO, tip_amount=ZERO, bonus_amount=ZERO, delivery_fee=delivery_fee or ZERO,
            service_percent=service_percent(restaurant) if delivery_fee is None else ZERO,
            cost_total=ZERO, items=[], payments=[])
        db.add(order)
    elif waiter and not order.waiter:
        order.waiter = waiter
    cfg = await get_settings(db, restaurant.id)
    for index, line in enumerate(cart):
        order.items.append(SalesOrderItem(
            dish_id=line["dish_id"], category_id=line["_category_id"], category_name=line["_category"],
            name=line["name"][:256], quantity=line["quantity"], unit_price=line["_price"],
            price_verified=line["price_verified"], options=line["_options"], comment=line.get("comment") or None,
            station=line["station"], cook_minutes=line["_cook_minutes"] or cfg.default_cook_minutes, status="PENDING",
            service_request_id=request.id, line_index=index))
    order.tip_amount = money(order.tip_amount + Decimal(str(request.tip_amount or 0)))
    recalculate(order)
    await db.flush()
    await refresh_stop_list(db, restaurant.id)
    return order


async def credit_waiter(db: AsyncSession, request: ServiceRequest, login: Optional[str]) -> None:
    """Заказ по QR без официанта достаётся сотруднику, который его принял: иначе продажи уйдут кассиру."""
    if not login:
        return
    order = (await db.execute(select(SalesOrder).join(SalesOrderItem, SalesOrderItem.order_id == SalesOrder.id).where(
        SalesOrderItem.service_request_id == request.id, SalesOrder.status == "OPEN",
        SalesOrder.waiter.is_(None)))).scalars().first()
    if order is not None and (await db.execute(select(StaffMember.id).where(
            StaffMember.restaurant_id == request.restaurant_id, StaffMember.login == login,
            StaffMember.is_active.is_(True)))).first():
        order.waiter = login


async def cancel_ticket(db: AsyncSession, request: ServiceRequest, reason: str, user: str) -> None:
    """
    Отменяет заказ вместе с его позициями в счёте. Если кухня уже начала готовить, продукты списываются в потери.
    Вызывать под lock_operations.
    """
    order = (await db.execute(select(SalesOrder).join(SalesOrderItem, SalesOrderItem.order_id == SalesOrder.id).where(
        SalesOrderItem.service_request_id == request.id, SalesOrderItem.status != "CANCELLED"))).scalars().first()
    if order is not None:
        if order.status != "OPEN":
            raise HTTPException(status_code=409, detail="Счёт уже оплачен: оформите возврат в кассе")
        for item in order.items:
            if item.service_request_id == request.id and item.status != "CANCELLED":
                await cancel_item(db, order, item, reason, user, item.status != "PENDING", refresh=False)
        order.tip_amount = max(ZERO, money(order.tip_amount - Decimal(str(request.tip_amount or 0))))
        recalculate(order)
        if all(i.status == "CANCELLED" for i in order.items):
            await cancel_order(db, order, reason, user, False)
        await refresh_stop_list(db, order.restaurant_id)
    set_request_status(request, "CANCELLED")


def set_request_status(request: ServiceRequest, status: str) -> None:
    """Меняет статус вызова или тикета и запоминает время реакции и готовности для отчётов."""
    now = datetime.utcnow()
    request.status = status
    if status == "PENDING":
        request.responded_at = request.ready_at = None
        return
    request.responded_at = request.responded_at or now
    if status in ("READY", "COMPLETED"):
        request.ready_at = request.ready_at or now
    elif status == "COOKING":
        request.ready_at = None


async def sync_kitchen_status(db: AsyncSession, request_id: int, status: str, line_index: Optional[int] = None,
                              measured: bool = True) -> None:
    """
    Переносит статус тикета KDS в позиции счёта и фиксирует время для аналитики кухни.
    measured=False — заказы закрывают разом в конце дня: время готовности неизвестно, и в отчёт оно не идёт.
    """
    query = select(SalesOrderItem).where(
        SalesOrderItem.service_request_id == request_id, SalesOrderItem.status != "CANCELLED")
    if line_index is not None:
        query = query.where(SalesOrderItem.line_index == line_index)
    now = datetime.utcnow()
    for item in (await db.execute(query)).scalars().all():
        if status == "COOKING":
            item.status, item.ready_at = "COOKING", None
            item.cooking_at = item.cooking_at or now
        elif status == "READY":
            item.status, item.ready_at = "READY", item.ready_at or now
        elif status == "COMPLETED":
            item.status, item.ready_at = "SERVED", item.ready_at or (now if measured else None)
        elif status == "PENDING":
            item.status, item.cooking_at, item.ready_at = "PENDING", None, None


async def move_order(db: AsyncSession, order: SalesOrder, table: str) -> SalesOrder:
    """Пересаживает гостей. Если за новым столом уже открыт счёт, позиции объединяются в нём."""
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    target = await open_order_for_table(db, order.restaurant_id, table)
    if target is not None and target.id == order.id:
        return order
    if any(o is not None and o.source in OFF_PREMISE for o in (order, target)):
        raise HTTPException(status_code=409, detail="Доставку и самовывоз нельзя пересадить за стол")
    request_ids = {i.service_request_id for i in order.items if i.service_request_id}
    for request in (await db.execute(
            select(ServiceRequest).where(ServiceRequest.id.in_(request_ids)))).scalars().all() if request_ids else []:
        request.table_number = table
    if target is None:
        order.table_number = table
        return order
    # Скидка в деньгах остаётся прежней: общий процент считается от обоих счетов
    subtotal, discount = target.subtotal + order.subtotal, target.discount_amount + order.discount_amount
    if discount and subtotal:
        target.discount_percent = (discount / subtotal * 100).quantize(Decimal("0.000001"))
        target.discount_reason = "; ".join(dict.fromkeys(filter(None, (target.discount_reason, order.discount_reason))))[:160]
    for item in list(order.items):
        order.items.remove(item)
        target.items.append(item)
    target.guests_count += order.guests_count
    target.tip_amount = money(target.tip_amount + order.tip_amount)
    order.tip_amount = ZERO
    # Гость и его бонусы остаются у счёта, за который пересели; если он безымянный, переходят вместе с заказом
    if target.guest_id is None:
        target.guest_id, target.bonus_amount = order.guest_id, order.bonus_amount
    order.guest_id, order.bonus_amount = None, ZERO
    order.status, order.cancel_reason, order.closed_at = "CANCELLED", f"Объединён со счётом №{target.id}", datetime.utcnow()
    recalculate(order)
    recalculate(target)
    return target


async def cancel_item(db: AsyncSession, order: SalesOrder, item: SalesOrderItem, reason: str, user: str,
                      write_off: bool, refresh: bool = True) -> None:
    """Удаляет позицию из счёта. write_off=True — блюдо приготовлено, сырьё списывается в потери."""
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    if item.status == "CANCELLED":
        raise HTTPException(status_code=409, detail="Позиция уже отменена")
    item.status, item.cancel_reason, item.cancelled_by = "CANCELLED", reason, user
    recalculate(order)
    if write_off:
        book = await RecipeBook.load(db, order.restaurant_id)
        place = (await SaleWarehouses.load(db, order.restaurant_id)).of(item.station)
        ledger = Ledger(db, order.restaurant_id)
        for ingredient_id, amount in book.dish_consumption(item.dish_id, item.quantity, item.options or []).items():
            await ledger.move(place, ingredient_id, -amount, "WASTE", order_id=order.id)

    request = await db.get(ServiceRequest, item.service_request_id) if item.service_request_id else None
    if request and request.cart_items and item.line_index is not None and item.line_index < len(request.cart_items):
        cart = [dict(line) for line in request.cart_items]
        cart[item.line_index]["status"] = "CANCELLED"
        request.cart_items = cart
        flag_modified(request, "cart_items")
        if all(line.get("status") == "CANCELLED" for line in cart):
            request.status = "CANCELLED"
    if refresh:
        await refresh_stop_list(db, order.restaurant_id)


async def cancel_order(db: AsyncSession, order: SalesOrder, reason: str, user: str, write_off: bool) -> None:
    from app.services.operations.delivery import mark_cancelled  # модуль доставки сам использует этот файл
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    for item in order.items:
        if item.status != "CANCELLED":
            await cancel_item(db, order, item, reason, user, write_off, refresh=False)
    order.status, order.cancel_reason = "CANCELLED", reason
    order.closed_at, order.closed_by = datetime.utcnow(), user
    await mark_cancelled(db, order.id, reason)
    await refresh_stop_list(db, order.restaurant_id)


async def _add_transaction(db: AsyncSession, order: SalesOrder, method: PaymentMethod, shift: CashShift,
                           kind: str, amount: Decimal, user: str, note: str = "") -> None:
    if amount:
        category = await system_category(db, order.restaurant_id, kind)
        db.add(FinanceTransaction(
            restaurant_id=order.restaurant_id, account_id=method.account_id, category_id=category.id,
            amount=amount, comment=". ".join(filter(None, (
                f"Счёт №{order.id}, {'' if order.source in OFF_PREMISE else 'стол '}{order.table_number}", note)))[:256],
            order_id=order.id,
            shift_id=shift.id, created_by=user))


def bank_fee(method: PaymentMethod, amount: Decimal) -> Decimal:
    """Комиссия банка за оплату. С наличных её не бывает."""
    return ZERO if method.is_cash else money(amount * (method.fee_percent or ZERO) / 100)


async def pay_order(db: AsyncSession, order: SalesOrder, payments: list[dict], user: str,
                    tip_amount: Optional[Decimal] = None) -> dict:
    """
    Закрывает счёт: оплаты, деньги на счетах, списание сырья по техкартам и себестоимость.
    payments: [{"method_id": int, "amount": Decimal}]. Сдача возможна только с наличных.
    """
    if order.status != "OPEN":
        raise HTTPException(status_code=409, detail="Счёт уже закрыт")
    active = [i for i in order.items if i.status != "CANCELLED"]
    if not active:
        raise HTTPException(status_code=400, detail="В счёте нет активных позиций: отмените его")
    shift = await open_shift(db, order.restaurant_id)
    if shift is None:
        raise HTTPException(status_code=409, detail="Кассовая смена не открыта")

    if tip_amount is not None:
        order.tip_amount = money(tip_amount)
    recalculate(order)
    await guests.check_bonus(db, order)

    rows = []
    for payment in payments:
        method = await owned(db, PaymentMethod, payment["method_id"], order.restaurant_id, "Способ оплаты")
        amount = money(payment["amount"])
        if amount <= 0 or not method.is_active:
            raise HTTPException(status_code=400, detail="Некорректная оплата")
        rows.append([method, amount])
    paid = sum((amount for _, amount in rows), ZERO)
    if paid < order.total:
        raise HTTPException(status_code=400, detail=f"Не хватает {order.total - paid} {order.currency}")
    change = paid - order.total
    rest = change
    for row in rows:
        if rest and row[0].is_cash:
            part = min(rest, row[1])
            row[1] -= part
            rest -= part
    if rest:
        raise HTTPException(status_code=400, detail="Сумма безналичной оплаты больше счёта")

    tips_left = order.tip_amount
    for method, amount in rows:
        if not amount:
            continue
        order.payments.append(OrderPayment(shift_id=shift.id, method_id=method.id, method_name=method.name, amount=amount))
        tip_part = min(tips_left, amount)
        tips_left -= tip_part
        await _add_transaction(db, order, method, shift, "revenue", amount - tip_part, user)
        await _add_transaction(db, order, method, shift, "tips", tip_part, user)
        await _add_transaction(db, order, method, shift, "bank_fee", -bank_fee(method, amount), user)

    # Списание сырья и фактическая себестоимость
    book = await RecipeBook.load(db, order.restaurant_id)
    costs = await current_costs(db, order.restaurant_id)
    places = await SaleWarehouses.load(db, order.restaurant_id)
    need: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    for item in active:
        consumption = book.dish_consumption(item.dish_id, item.quantity, item.options or [])
        item.unit_cost = qty(recipe_cost(consumption, costs) / item.quantity) if consumption else None
        for ingredient_id, amount in consumption.items():
            need[places.of(item.station), ingredient_id] += amount
    ledger = Ledger(db, order.restaurant_id)
    cost_total = ZERO
    for place, ingredient_id in sorted(need):
        cost_total -= await ledger.move(place, ingredient_id, -need[place, ingredient_id], "SALE",
                                        costs.get(ingredient_id, ZERO), order_id=order.id)

    order.cost_total = money(cost_total)
    order.status, order.closed_at, order.closed_by, order.shift_id = "CLOSED", datetime.utcnow(), user, shift.id
    order.waiter = order.waiter or user
    # Счёт оплачен — просьба «принесите счёт» выполнена
    for call in (await db.execute(select(ServiceRequest).where(
            ServiceRequest.restaurant_id == order.restaurant_id, ServiceRequest.table_number == order.table_number,
            ServiceRequest.request_type.contains("bill"), ServiceRequest.status.in_(["PENDING", "ACKNOWLEDGED"])))).scalars().all():
        set_request_status(call, "COMPLETED")
        call.acknowledged_by = call.acknowledged_by or user
    await guests.settle(db, order, user)
    # Гости уходят: то, что они набрали и не заказали, не должно достаться следующим за этим столом
    await db.execute(update(TableCart).where(
        TableCart.restaurant_id == order.restaurant_id, TableCart.table_number == order.table_number).values(items=[], view=[]))
    await db.flush()
    await refresh_stop_list(db, order.restaurant_id)
    return {"change": change}


async def refund_order(db: AsyncSession, order: SalesOrder, reason: str, user: str, restock: bool) -> None:
    """Полный возврат: деньги теми же способами оплаты, сырьё — на склад только если блюдо не готовили."""
    if order.status != "CLOSED":
        raise HTTPException(status_code=409, detail="Вернуть можно только закрытый счёт")
    shift = await open_shift(db, order.restaurant_id)
    if shift is None:
        raise HTTPException(status_code=409, detail="Кассовая смена не открыта")
    for payment in list(order.payments):
        order.payments.append(OrderPayment(shift_id=shift.id, method_id=payment.method_id,
                                           method_name=payment.method_name, amount=-payment.amount))
    for tx in (await db.execute(
            select(FinanceTransaction).where(FinanceTransaction.order_id == order.id))).scalars().all():
        db.add(FinanceTransaction(
            restaurant_id=order.restaurant_id, account_id=tx.account_id, category_id=tx.category_id,
            amount=-tx.amount, comment=f"Возврат по счёту №{order.id}: {reason}"[:256], order_id=order.id,
            shift_id=shift.id, created_by=user))
    ledger = Ledger(db, order.restaurant_id)
    for move in (await db.execute(select(StockMovement).where(
            StockMovement.order_id == order.id, StockMovement.kind == "SALE"))).scalars().all():
        # Сторно датируется самой продажей: возвращённый счёт исчезает из выручки и себестоимости одного периода.
        # Если блюдо уже приготовлено, сырьё списывается заново, теперь в потери.
        await ledger.move(move.warehouse_id, move.ingredient_id, -move.quantity, "SALE", move.unit_cost,
                          order_id=order.id, moment=move.created_at)
        if not restock:
            await ledger.move(move.warehouse_id, move.ingredient_id, move.quantity, "WASTE", move.unit_cost, order_id=order.id)
    order.status, order.cancel_reason = "REFUNDED", reason
    await guests.revert(db, order, user)
    from app.services.operations.delivery import mark_cancelled
    await mark_cancelled(db, order.id, reason)
    await db.flush()
    await refresh_stop_list(db, order.restaurant_id)


async def refund_items(db: AsyncSession, order: SalesOrder, quantities: dict[int, int], reason: str, user: str,
                       restock: bool, method_id: Optional[int] = None) -> Decimal:
    """
    Возврат части счёта. Счёт остаётся оплаченным, но без возвращённых позиций: скидка, сбор и бонусы
    пересчитываются, деньги идут тем способом, которым платили. Возвращает сумму к выдаче.
    """
    if order.status != "CLOSED":
        raise HTTPException(status_code=409, detail="Вернуть можно только закрытый счёт")
    active = {i.id: i for i in order.items if i.status != "CANCELLED"}
    for item_id, count in quantities.items():
        if item_id not in active or not 1 <= count <= active[item_id].quantity:
            raise HTTPException(status_code=400, detail="Проверьте позиции и количество для возврата")
    if all(quantities.get(i.id) == i.quantity for i in active.values()):
        total = order.total
        await refund_order(db, order, reason, user, restock)
        return total
    shift = await open_shift(db, order.restaurant_id)
    if shift is None:
        raise HTTPException(status_code=409, detail="Кассовая смена не открыта")

    before_total, before_bonus = order.total, order.bonus_amount
    before_paid = order.total - order.tip_amount - order.delivery_fee
    book, need = await RecipeBook.load(db, order.restaurant_id), defaultdict(lambda: ZERO)
    places = await SaleWarehouses.load(db, order.restaurant_id)
    note = f"Возврат: {reason}"[:160]
    for item_id, count in quantities.items():
        item = active[item_id]
        for ingredient_id, amount in book.dish_consumption(item.dish_id, count, item.options or []).items():
            need[places.of(item.station), ingredient_id] += amount
        if count == item.quantity:
            item.status, item.cancel_reason, item.cancelled_by = "CANCELLED", note, user
            continue
        item.quantity -= count
        order.items.append(SalesOrderItem(
            dish_id=item.dish_id, category_id=item.category_id, category_name=item.category_name, name=item.name,
            quantity=count, unit_price=item.unit_price, price_verified=item.price_verified, options=item.options,
            comment=item.comment, station=item.station, cook_minutes=item.cook_minutes, unit_cost=item.unit_cost,
            status="CANCELLED", cancel_reason=note, cancelled_by=user, created_at=item.created_at))
    recalculate(order)

    # Возвращаем не больше, чем списала сама продажа: техкарта с тех пор могла измениться
    sold: dict[int, list[StockMovement]] = defaultdict(list)
    for move in (await db.execute(select(StockMovement).where(
            StockMovement.order_id == order.id, StockMovement.kind == "SALE").order_by(StockMovement.id))).scalars().all():
        sold[move.ingredient_id].append(move)
    ledger = Ledger(db, order.restaurant_id)
    for place, ingredient_id in sorted(need):
        # Склад цеха могли сменить после продажи: тогда возвращаем туда, откуда списали
        moves = [m for m in sold[ingredient_id] if m.warehouse_id == place] or sold[ingredient_id]
        amount = min(need[place, ingredient_id], -sum((m.quantity for m in moves), ZERO))
        if amount <= 0:
            continue
        first = moves[0]
        order.cost_total -= await ledger.move(first.warehouse_id, ingredient_id, amount, "SALE", first.unit_cost,
                                              order_id=order.id, moment=first.created_at)
        if not restock:
            await ledger.move(first.warehouse_id, ingredient_id, -amount, "WASTE", first.unit_cost, order_id=order.id)

    refund = rest = before_total - order.total
    paid: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for payment in order.payments:
        paid[payment.method_id] += payment.amount
    if method_id is not None:
        paid = {method_id: paid.get(method_id, ZERO)}
    for source in sorted(paid, key=lambda m: -paid[m]):
        part = min(rest, paid[source])
        if part <= 0:
            continue
        rest -= part
        method = await db.get(PaymentMethod, source)
        order.payments.append(OrderPayment(shift_id=shift.id, method_id=method.id, method_name=method.name, amount=-part))
        await _add_transaction(db, order, method, shift, "revenue", -part, user, note)
        # Комиссию возвращаем долей от удержанной: ставку с тех пор могли изменить
        held = -money((await db.execute(select(func.sum(FinanceTransaction.amount)).join(
            FinanceCategory, FinanceCategory.id == FinanceTransaction.category_id).where(
            FinanceTransaction.order_id == order.id, FinanceTransaction.account_id == method.account_id,
            FinanceCategory.kind == "bank_fee"))).scalar() or 0)
        await _add_transaction(db, order, method, shift, "bank_fee", money(held * part / paid[source]), user, note)
    if rest > 0:
        raise HTTPException(status_code=409, detail="Этим способом заплатили меньше, чем нужно вернуть")
    await guests.revert_part(db, order, user, before_bonus - order.bonus_amount, before_paid,
                             order.total - order.tip_amount - order.delivery_fee)
    await db.flush()
    await refresh_stop_list(db, order.restaurant_id)
    return refund


async def cash_drawer(db: AsyncSession, restaurant_id: int) -> FinanceAccount:
    """Денежный ящик — первый наличный счёт. Кассовая смена считает только его."""
    return (await db.execute(select(FinanceAccount).where(
        FinanceAccount.restaurant_id == restaurant_id, FinanceAccount.kind == "cash")
        .order_by(FinanceAccount.id))).scalars().first()


async def account_balance(db: AsyncSession, account: FinanceAccount) -> Decimal:
    moved = (await db.execute(select(func.coalesce(func.sum(FinanceTransaction.amount), 0))
                              .where(FinanceTransaction.account_id == account.id))).scalar()
    return money(account.opening_balance + money(moved))


async def shift_cash(db: AsyncSession, shift: CashShift) -> Decimal:
    """Сколько наличных должно быть в ящике: размен плюс все движения смены."""
    drawer = await cash_drawer(db, shift.restaurant_id)
    moved = (await db.execute(select(func.coalesce(func.sum(FinanceTransaction.amount), 0)).where(
        FinanceTransaction.shift_id == shift.id, FinanceTransaction.account_id == drawer.id))).scalar()
    return money(shift.opening_cash + money(moved))


async def start_shift(db: AsyncSession, restaurant_id: int, opening_cash: Optional[Decimal], user: str) -> CashShift:
    """
    Открывает смену. Остаток счёта «Касса» приводится к деньгам в ящике: перед первой сменой это
    начальный остаток, дальше — расхождение, возникшее между сменами.
    """
    if await open_shift(db, restaurant_id):
        raise HTTPException(status_code=409, detail="Смена уже открыта")
    drawer = await cash_drawer(db, restaurant_id)
    balance = await account_balance(db, drawer)
    opening = balance if opening_cash is None else money(opening_cash)
    if opening < 0:
        raise HTTPException(status_code=400, detail="Остаток кассы отрицательный: укажите фактическую сумму в ящике")
    first = (await db.execute(select(CashShift.id).where(CashShift.restaurant_id == restaurant_id).limit(1))).first() is None
    shift = CashShift(restaurant_id=restaurant_id, status="OPEN", opened_by=user, opening_cash=opening)
    db.add(shift)
    if opening != balance:
        if first:
            drawer.opening_balance = money(drawer.opening_balance + opening - balance)
        else:
            category = await system_category(db, restaurant_id, "cash_diff")
            db.add(FinanceTransaction(
                restaurant_id=restaurant_id, account_id=drawer.id, category_id=category.id,
                amount=opening - balance, comment="Расхождение между сменами", created_by=user))
    await db.flush()
    return shift


async def close_shift(db: AsyncSession, shift: CashShift, actual_cash: Decimal, user: str) -> CashShift:
    if shift.status != "OPEN":
        raise HTTPException(status_code=409, detail="Смена уже закрыта")
    tables = (await db.execute(select(SalesOrder.table_number).where(
        SalesOrder.restaurant_id == shift.restaurant_id, SalesOrder.status == "OPEN"))).scalars().all()
    if tables:
        raise HTTPException(status_code=409, detail=f"Есть открытые счета: столы {', '.join(sorted(set(tables)))}")
    shift.expected_cash = await shift_cash(db, shift)
    shift.actual_cash = money(actual_cash)
    shift.difference = shift.actual_cash - shift.expected_cash
    shift.status, shift.closed_at, shift.closed_by = "CLOSED", datetime.utcnow(), user
    if shift.difference:
        # Остаток счёта должен совпасть с пересчитанными деньгами
        account = await cash_drawer(db, shift.restaurant_id)
        category = await system_category(db, shift.restaurant_id, "cash_diff")
        db.add(FinanceTransaction(
            restaurant_id=shift.restaurant_id, account_id=account.id, category_id=category.id,
            amount=shift.difference, comment=f"Пересчёт кассы, смена №{shift.id}", created_by=user))
    return shift
