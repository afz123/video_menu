"""Деньги и заказы: отмена, остатки, повторы, скидки, возвраты, исправления, начисленная зарплата, брони."""
import asyncio
import uuid
from datetime import datetime, timedelta

import pytest

from app.core.database import get_session
from app.models.reservation import DiningTable, TableZone
from app.models.restaurant import Restaurant
from tests.test_backoffice import shop, staff  # noqa: F401

TODAY = datetime.utcnow().date()
PERIOD = f"date_from={TODAY - timedelta(days=1)}&date_to={TODAY + timedelta(days=1)}"


async def guest_order(shop, table="7", quantity=1, expect=200, **extra):
    res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={
        "table_number": table, "request_type": "order",
        "cart_items": [{"dish_id": shop.dish_id, "quantity": quantity}], **extra})
    assert res.status_code == expect, res.text
    return res.json()


async def set_status(shop, request_id, status, expect=200, headers=None):
    res = await shop.client.patch(f"/api/v1/restaurants/{shop.slug}/service-requests/{request_id}/status",
                                  json={"status": status}, headers=headers or shop.headers)
    assert res.status_code == expect, res.text


async def opened(shop):
    return await shop.get("/pos/orders?status=OPEN")


async def recipe(shop, stock, portion=1, auto_stop=True):
    beef = await shop.ingredient()
    if stock:
        await shop.receive(await shop.supplier(), beef, stock, 10)
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [{"ingredient_id": beef, "quantity": portion}]})
    if auto_stop:
        await shop.put("/analytics/settings", {**await shop.get("/analytics/settings"), "auto_stop_list": True})
    return beef


async def enable(shop, *modules):
    async with await get_session() as db:
        restaurant = await db.get(Restaurant, shop.rid)
        restaurant.enabled_modules = [*restaurant.enabled_modules, *modules]
        await db.commit()


async def add_tables(shop, *numbers, hours=None):
    async with await get_session() as db:
        zone = TableZone(restaurant_id=shop.rid, name="Зал")
        db.add(zone)
        await db.flush()
        db.add_all([DiningTable(restaurant_id=shop.rid, zone_id=zone.id, table_number=n, min_capacity=1, max_capacity=8) for n in numbers])
        if hours:
            (await db.get(Restaurant, shop.rid)).theme_config = {"contact_info": {"hours": hours}}
        await db.commit()


@pytest.mark.asyncio
async def test_cancelled_guest_order_leaves_the_bill(shop):
    first, second = await guest_order(shop, tip_amount=10), await guest_order(shop)
    waiter = await staff(shop, "waiter", ["operate_pos", "resolve_requests"])
    await set_status(shop, first["id"], "CANCELLED", 403, waiter)       # деньги со счёта снимает только менеджер
    await set_status(shop, first["id"], "CANCELLED")
    order = (await opened(shop))[0]
    assert (order["subtotal"], order["tip_amount"]) == (100, 0)
    await set_status(shop, first["id"], "COOKING", 409)
    await set_status(shop, second["id"], "CANCELLED")
    assert await opened(shop) == []                                     # пустой счёт не держит стол занятым


@pytest.mark.asyncio
async def test_cancel_after_payment_needs_refund_and_statuses_are_checked(shop):
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    sent = await guest_order(shop)
    await shop.pay((await opened(shop))[0])
    await set_status(shop, sent["id"], "CANCELLED", 409)
    await set_status(shop, sent["id"], "ЧТО УГОДНО", 422)
    for path in ("status", "items/0"):
        res = await shop.client.patch(f"/api/v1/restaurants/{shop.slug}/kds/orders/{sent['id']}/{path}",
                                      json={"status": "BOILED"}, headers=shop.headers)
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_cancel_of_cooked_order_writes_products_off(shop):
    beef = await recipe(shop, 5)
    sent = await guest_order(shop, quantity=2)
    await set_status(shop, sent["id"], "COOKING")
    await set_status(shop, sent["id"], "CANCELLED")
    assert (await shop.stock(beef))["quantity"] == 3


@pytest.mark.parametrize("body", [{"tip_amount": 5_000_000}, {"tip_amount": 1e20}, {"tip_percent": 500},
                                  {"table_number": "x" * 40}, {"nps_score": 9}])
@pytest.mark.asyncio
async def test_absurd_guest_values_are_rejected(shop, body):
    res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={
        "table_number": "7", "request_type": "order", "cart_items": [{"dish_id": shop.dish_id}], **body})
    assert res.status_code in (400, 422), res.text


@pytest.mark.asyncio
async def test_absurd_price_of_unknown_item_is_rejected(shop):
    await guest_order(shop, cart_items=[{"name": "Нет в меню", "price": 1e15}], expect=400)


@pytest.mark.asyncio
async def test_last_portions_are_sold_once(shop):
    await recipe(shop, 4)
    first = await guest_order(shop, "1", 3)
    res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={
        "table_number": "2", "request_type": "order", "cart_items": [{"dish_id": shop.dish_id, "quantity": 3}]})
    assert res.status_code == 409 and "осталось порций: 1" in res.text
    await guest_order(shop, "2", 1)
    await guest_order(shop, "3", 1, expect=409)                         # блюдо уже на стопе, хотя счета не оплачены
    await set_status(shop, first["id"], "CANCELLED")
    await guest_order(shop, "3", 3)


@pytest.mark.asyncio
async def test_parallel_orders_do_not_oversell(shop):
    await recipe(shop, 4)
    results = await asyncio.gather(*[shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={
        "table_number": str(n), "request_type": "order", "cart_items": [{"dish_id": shop.dish_id, "quantity": 3}]}) for n in range(4)])
    async with await get_session() as db:
        if "postgresql" not in db.bind.dialect.name:
            pytest.skip("Блокировки есть только в PostgreSQL")
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]


@pytest.mark.asyncio
async def test_repeated_send_keeps_one_order(shop):
    key = uuid.uuid4().hex
    first, again = await guest_order(shop, client_key=key), await guest_order(shop, client_key=key)
    assert first["id"] == again["id"] and (await opened(shop))[0]["subtotal"] == 100
    body = {"table_number": "9", "items": [{"dish_id": shop.dish_id}], "client_key": uuid.uuid4().hex}
    a, b = await shop.post("/pos/orders", body), await shop.post("/pos/orders", body)
    assert a["id"] == b["id"] and b["subtotal"] == 100


@pytest.mark.asyncio
async def test_parallel_repeats_keep_one_order(shop):
    async with await get_session() as db:
        if "postgresql" not in db.bind.dialect.name:
            pytest.skip("Блокировки есть только в PostgreSQL")
    key = uuid.uuid4().hex
    sent = await asyncio.gather(*[guest_order(shop, client_key=key) for _ in range(5)])
    assert len({r["id"] for r in sent}) == 1


@pytest.mark.asyncio
async def test_merged_bills_keep_the_discount_to_the_cent(shop):
    big, small = await shop.order("1", 7), await shop.order("2", 3)
    await shop.post(f"/pos/orders/{big['id']}/discount", {"percent": 15, "reason": "Постоянный гость"})
    merged = await shop.call("PATCH", f"/pos/orders/{big['id']}", {"table_number": "2"})
    assert merged["id"] == small["id"]
    assert (merged["subtotal"], merged["discount_amount"]) == (1000, 105)
    assert "Постоянный гость" in merged["discount_reason"]


@pytest.mark.asyncio
async def test_partial_refund(shop):
    beef = await recipe(shop, 10, auto_stop=False)
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    order = await shop.order(quantity=3)
    await shop.pay(order, tip_amount=30, amount=360)                    # 300 + 10 % сбора + 30 чаевых
    line = order["items"][0]["id"]
    await shop.post(f"/pos/orders/{order['id']}/refund", {"reason": "Пересолили", "items": [{"item_id": line, "quantity": 4}]}, expect=400)
    back = await shop.post(f"/pos/orders/{order['id']}/refund", {"reason": "Пересолили", "items": [{"item_id": line, "quantity": 1}]})
    assert (back["refund"], back["status"], back["total"], back["tip_amount"]) == (110, "CLOSED", 250, 30)
    assert back["refunded_amount"] == 110 and back["cost_total"] == 20
    assert (await shop.stock(beef))["quantity"] == 7                    # блюдо приготовили: продукты ушли в потери
    assert (await shop.get("/pos/floor"))["shift"]["expected_cash"] == 250
    report = await shop.dashboard()
    assert report["totals"]["revenue"] == 220 and report["pnl"]["cogs"] == 20 and report["pnl"]["losses"] == 10
    rest = await shop.post(f"/pos/orders/{order['id']}/refund", {"reason": "Ушли", "items": [{"item_id": line, "quantity": 2}]})
    assert (rest["refund"], rest["status"]) == (250, "REFUNDED")
    assert (await shop.get("/pos/floor"))["shift"]["expected_cash"] == 0
    report = await shop.dashboard()
    assert report["pnl"]["cogs"] == 0 and report["pnl"]["losses"] == 30


@pytest.mark.asyncio
async def test_partial_refund_uses_the_payment_method_and_returns_bonuses(shop):
    await enable(shop, "loyalty")
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    order = await shop.order(quantity=2)
    await shop.post(f"/pos/orders/{order['id']}/guest", {"phone": "+992901234567"})
    await shop.pay(order, cash=False)                                   # 220 картой, начислено 5 % = 11
    guest = (await shop.get("/guests?query=901234567"))["guests"][0]
    assert guest["bonus_balance"] == 11
    refund = {"reason": "Не понравилось", "items": [{"item_id": order["items"][0]["id"], "quantity": 1}]}
    await shop.post(f"/pos/orders/{order['id']}/refund", {**refund, "method_id": await shop.method(True)}, expect=409)
    back = await shop.post(f"/pos/orders/{order['id']}/refund", refund)
    assert [p["amount"] for p in back["payments"]] == [220, -110] and len({p["method_id"] for p in back["payments"]}) == 1
    assert (await shop.get("/guests?query=901234567"))["guests"][0]["bonus_balance"] == 5.5


@pytest.mark.asyncio
async def test_wrong_transaction_is_corrected_by_a_counter_entry(shop):
    data = await shop.get(f"/finance/overview?{PERIOD}")
    rent = next(c["id"] for c in data["categories"] if c["name"] == "Аренда")
    cash, bank = (next(a["id"] for a in data["accounts"] if a["kind"] == k) for k in ("cash", "bank"))
    row = await shop.post("/finance/transactions", {"account_id": bank, "category_id": rent, "amount": 5000, "direction": "out"})
    await shop.post(f"/finance/transactions/{row['id']}/reverse", {"reason": "Лишний ноль"})
    await shop.post(f"/finance/transactions/{row['id']}/reverse", {"reason": "Ещё раз"}, expect=409)
    await shop.post("/finance/transfers", {"from_account_id": bank, "to_account_id": cash, "amount": 100})
    leg = (await shop.get(f"/finance/transactions?{PERIOD}"))["items"][0]
    assert len((await shop.post(f"/finance/transactions/{leg['id']}/reverse", {"reason": "Не туда"}))["reversed"]) == 2
    data = await shop.get(f"/finance/overview?{PERIOD}")
    assert [a["balance"] for a in data["accounts"]] == [0, 0] and data["pnl"]["net_profit"] == 0
    assert not any(t["can_reverse"] for t in (await shop.get(f"/finance/transactions?{PERIOD}"))["items"])


@pytest.mark.asyncio
async def test_sale_transaction_is_corrected_only_by_refund(shop):
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    await shop.pay(await shop.order())
    sale = (await shop.get(f"/finance/transactions?{PERIOD}"))["items"][0]
    await shop.post(f"/finance/transactions/{sale['id']}/reverse", {"reason": "Ошибка"}, expect=409)


@pytest.mark.asyncio
async def test_payroll_is_an_expense_when_earned_not_when_paid(shop):
    await enable(shop, "staff")
    member = await shop.post("/team/members", {"name": "Али", "pay_type": "SHIFT", "rate": 200})
    await shop.put("/team/shifts", {"member_id": member["id"], "work_date": str(TODAY), "fact_start": "10:00", "fact_end": "20:00"})
    pnl = (await shop.get(f"/finance/overview?{PERIOD}"))["pnl"]
    assert pnl["net_profit"] == -200
    bank = next(a["id"] for a in (await shop.get(f"/finance/overview?{PERIOD}"))["accounts"] if a["kind"] == "bank")
    await shop.post("/team/entries", {"member_id": member["id"], "kind": "PAYMENT", "amount": 200, "entry_date": str(TODAY), "account_id": bank})
    data = await shop.get(f"/finance/overview?{PERIOD}")
    assert data["pnl"]["net_profit"] == -200 and [line["amount"] for line in data["pnl"]["lines"]] == [-200]


@pytest.mark.asyncio
async def test_guest_order_belongs_to_the_waiter_of_the_table(shop):
    await add_tables(shop, "7", "8")
    login, other = (f"w-{uuid.uuid4().hex[:6]}" for _ in range(2))
    waiter = await staff(shop, "waiter", ["operate_pos"], login)
    rival = await staff(shop, "waiter", ["operate_pos"], other)
    await shop.put("/pos/tables/waiter", {"tables": ["7"], "waiter": login}, headers=waiter)
    await shop.put("/pos/tables/waiter", {"tables": ["7"], "waiter": other}, headers=rival, expect=403)
    await guest_order(shop)
    order = (await opened(shop))[0]
    assert order["waiter"] == login
    await shop.call("PATCH", f"/pos/orders/{order['id']}", {"waiter": other}, headers=rival, expect=403)
    await shop.call("PATCH", f"/pos/orders/{order['id']}", {"waiter": "опечатка"}, expect=400)
    await guest_order(shop, "8")
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    free = next(o for o in await opened(shop) if o["table_number"] == "8")
    assert (await shop.pay(free, waiter=other))["waiter"] == other      # кассир указывает, кто обслуживал


@pytest.mark.asyncio
async def test_closing_everything_does_not_distort_kitchen_time(shop):
    await guest_order(shop)
    res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests/close-shift", headers=shop.headers)
    assert res.json()["updated_count"] == 1
    assert (await shop.dashboard())["kitchen"] == []


@pytest.mark.asyncio
async def test_bookings_respect_hours_numbers_and_phone_limit(shop):
    await add_tables(shop, "1", "2", "3", "4", "5", hours="10:00 — 22:00")
    day = str(TODAY + timedelta(days=5))

    async def book(expect=200, **kw):
        res = await shop.client.post("/api/v1/reservations", json={
            "restaurant_slug": shop.slug, "guest_name": "Лола", "guest_phone": "+992 90 555 44 33", "guests_count": 2,
            "reservation_date": day, "start_time": "12:00", **kw})
        assert res.status_code == expect, res.text

    await book(400, start_time="04:07")
    await book(400, start_time="22:00")
    await book(400, guests_count="два")
    await book(400, guests_count=0)
    await book(400, reservation_date=str(TODAY + timedelta(days=4000)))
    for _ in range(3):
        await book()
    await book(429, guest_phone="905554433")
    await book(guest_phone="+992901112233", start_time="9:30".replace("9:30", "10:00"))


@pytest.mark.asyncio
async def test_floor_shows_who_waits_for_the_bill_until_it_is_paid(shop):
    await guest_order(shop)
    await guest_order(shop, request_type="request_bill_card", cart_items=[])
    table = (await shop.get("/pos/floor"))["tables"][0]
    assert table["wants_bill"] and not table["calls_waiter"]
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    await shop.pay((await opened(shop))[0])
    rows = (await shop.client.get(f"/api/v1/restaurants/{shop.slug}/service-requests", headers=shop.headers)).json()
    assert next(r["status"] for r in rows if "bill" in r["request_type"]) == "COMPLETED"
    assert len(await shop.get("/pos/orders?search=7")) == 1 and await shop.get("/pos/orders?search=нет") == []
