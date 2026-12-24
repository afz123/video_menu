"""Персонал, гости с бонусами, доставка и обзор модулей."""
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.database import get_session
from app.core.licensing import MODULE_TITLES
from app.models.dish import Dish
from app.models.operations import WorkShift
from app.models.restaurant import Restaurant
from app.services.operations.guests import phone_key
from app.services.operations.overview import BUILDERS, MODULES
from app.services.operations.team import late_minutes, month_share, shift_minutes
from tests.test_backoffice import ALL, shop as base_shop, staff  # noqa: F401
from tests.test_module_audit import book, guest_request, tables

EVERY = ALL + ["staff", "loyalty", "delivery"]
DAY = date.today()
WEEK = f"date_from={DAY - timedelta(days=3)}&date_to={DAY + timedelta(days=3)}"


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def enable(shop, modules=EVERY):
    async with await get_session() as db:
        (await db.get(Restaurant, shop.rid)).enabled_modules = list(modules)
        await db.commit()


@pytest.fixture
def shop(base_shop):   # noqa: F811
    return base_shop


# ---------------------------------------------------------------- Персонал

def test_shift_time_math():
    assert shift_minutes("18:00", "02:00") == 480 and shift_minutes("09:00", None) is None
    assert late_minutes(WorkShift(plan_start="09:00", fact_start="09:20")) == 20
    assert late_minutes(WorkShift(plan_start="09:00", fact_start="08:50")) == 0
    assert late_minutes(WorkShift(plan_start="23:50", fact_start="00:10")) == 20
    assert round(month_share(Decimal(3000), date(2026, 11, 16), date(2026, 11, 30))) == 1500
    assert round(month_share(Decimal(3100), date(2026, 11, 1), date(2026, 12, 31))) == 6200


@pytest.mark.asyncio
async def test_payroll_counts_shifts_sales_tips_and_payments(shop):
    await enable(shop)
    login = f"w-{uuid.uuid4().hex[:6]}"
    waiter = await staff(shop, "waiter", ["operate_pos"], login)
    member = await shop.post("/team/members", {"name": "Али", "login": login, "pay_type": "SHIFT", "rate": 100, "sales_percent": 10})
    await shop.post("/team/members", {"name": "Двойник", "login": login}, expect=409)
    cook = await shop.post("/team/members", {"name": "Повар", "pay_type": "HOUR", "rate": 20})
    await shop.get("/team/members", headers=waiter, expect=403)

    async def shift(who, day=DAY, expect=200, **times):
        return await shop.call("PUT", "/team/shifts", {"member_id": who["id"], "work_date": str(day), **times}, expect=expect)

    await shift(member, plan_start="10:00", plan_end="18:00", fact_start="10:15", fact_end="18:00")
    await shift(cook, fact_start="20:00", fact_end="01:30")
    await shift(cook, plan_start="10:00", expect=400)
    await shift(cook, fact_start="25:00", expect=422)

    await shop.post("/pos/shifts/open", {"opening_cash": 500})
    order = await shop.post("/pos/orders", {"table_number": "1", "items": [{"dish_id": shop.dish_id}]}, headers=waiter)
    await shop.pay(order, amount=order["total"] + 20, tip_amount=20)
    accounts = (await shop.get("/team/members"))["accounts"]
    cash = next(a["id"] for a in accounts if a["name"] == "Касса")

    async def entry(kind, amount, expect=200):
        return await shop.post("/team/entries", {"member_id": member["id"], "kind": kind, "amount": amount,
                                                 "entry_date": str(DAY), "account_id": cash}, expect=expect)

    await entry("BONUS", 50)
    await entry("FINE", 10)
    payment = await entry("PAYMENT", 60)
    await entry("TIPS", 20)

    async def rows():
        return {r["name"]: r for r in (await shop.get(f"/team/payroll?{WEEK}"))["rows"]}

    ali = (await rows())["Али"]
    assert ali["shifts"] == 1 and ali["late"] == 1 and ali["base"] == 100
    assert ali["percent"] == round(order["total"] * 0.1, 2)
    assert ali["accrued"] == pytest.approx(100 + ali["percent"] + 50 - 10) and ali["due"] == pytest.approx(ali["accrued"] - 60)
    assert (ali["tips"], ali["tips_due"]) == (20, 0)
    assert (await rows())["Повар"]["base"] == 110
    # Выплаты из ящика обязаны попасть в кассовую смену
    expected = (await shop.get("/pos/floor"))["shift"]["expected_cash"]
    assert expected == pytest.approx(500 + order["total"] + 20 - 60 - 20)
    await shop.call("DELETE", f"/team/entries/{payment['id']}")
    assert (await shop.get("/pos/floor"))["shift"]["expected_cash"] == pytest.approx(expected + 60)
    assert (await rows())["Али"]["paid"] == 0


@pytest.mark.asyncio
async def test_clock_in_and_out(shop):
    await enable(shop)
    who = (await shop.post("/team/members", {"name": "Официант"}))["id"]
    await shop.post("/team/shifts/clock", {"member_id": who, "action": "out"}, expect=409)
    assert (await shop.post("/team/shifts/clock", {"member_id": who, "action": "in"}))["fact_start"]
    await shop.post("/team/shifts/clock", {"member_id": who, "action": "in"}, expect=409)
    closed = await shop.post("/team/shifts/clock", {"member_id": who, "action": "out"})
    assert closed["fact_end"]
    await shop.post("/team/shifts/clock", {"member_id": who, "action": "in"}, expect=409)


# ---------------------------------------------------------------- Гости и бонусы

def test_phone_key_joins_formats():
    assert phone_key("+992 90 123-45-67") == phone_key("90 1234567") == "901234567"
    assert phone_key("12345") is None and phone_key(None) is None


@pytest.mark.asyncio
async def test_bonus_cycle(shop):
    await enable(shop)
    await shop.put("/guests/rules", {"bonus_earn_percent": 10, "bonus_max_spend_percent": 50})
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    order = await shop.order()
    base = order["subtotal"]
    linked = await shop.post(f"/pos/orders/{order['id']}/guest", {"phone": "+992 90 123 45 67", "name": "Нигина"})
    guest = linked["guest"]
    assert guest["balance"] == 0 and guest["limit"] == 0
    await shop.post(f"/pos/orders/{order['id']}/bonus", {"amount": 1}, expect=400)
    await shop.pay(order, amount=order["total"] + 5, tip_amount=5)
    earned = round(order["total"] * 0.1, 2)             # чаевые бонусов не дают

    async def balance():
        return (await shop.get(f"/guests/{guest['id']}"))["bonus_balance"]

    assert await balance() == earned
    await shop.post(f"/guests/{guest['id']}/adjust", {"amount": 1000, "comment": "Подарок"})
    await shop.post(f"/guests/{guest['id']}/adjust", {"amount": -5000, "comment": "Ошибка"}, expect=400)

    second = await shop.order(table="2", quantity=2)
    await shop.post(f"/pos/orders/{second['id']}/guest", {"phone": "901234567"})
    await shop.post(f"/pos/orders/{second['id']}/bonus", {"amount": base + 1}, expect=400)   # больше половины счёта
    reduced = await shop.post(f"/pos/orders/{second['id']}/bonus", {"amount": base})
    assert reduced["total"] == pytest.approx(second["total"] - base)
    await shop.pay(reduced)
    before = await balance()
    assert before == pytest.approx(earned + 1000 - base + round(reduced["total"] * 0.1, 2))
    revenue = (await shop.dashboard())["totals"]["revenue"]
    assert revenue == pytest.approx(order["total"] + reduced["total"])                   # бонусы — не выручка
    await shop.post(f"/pos/orders/{second['id']}/refund", {"reason": "Ошибка", "restock": True})
    assert await balance() == pytest.approx(earned + 1000)

    # Бонусы ушли на другой счёт, пока этот был открыт
    third, fourth = await shop.order(table="3", quantity=2), await shop.order(table="4", quantity=2)
    await shop.post(f"/guests/{guest['id']}/adjust", {"amount": -(await balance()) + base, "comment": "Остаток"})
    ready = []
    for o in (third, fourth):
        await shop.post(f"/pos/orders/{o['id']}/guest", {"phone": "901234567"})
        ready.append(await shop.post(f"/pos/orders/{o['id']}/bonus", {"amount": base}))
    await shop.pay(ready[0])
    await shop.pay(ready[1], expect=409)
    found = await shop.get("/guests?query=1234567")
    assert found["total"] == 1 and found["guests"][0]["visits"] == 2


@pytest.mark.asyncio
async def test_booking_adds_guest_to_directory_only_when_module_is_on(shop):
    await tables(shop, 4, 4)
    await book(shop)
    await enable(shop)
    assert (await shop.get("/guests"))["total"] == 0
    await book(shop)
    guests = (await shop.get("/guests"))["guests"]
    assert [g["phone"] for g in guests] == ["+992900001122"]
    assert len((await shop.get(f"/guests/{guests[0]['id']}"))["reservations"]) == 2


# ---------------------------------------------------------------- Доставка

async def online(shop, expect=200, **kw):
    body = {"kind": "DELIVERY", "guest_name": "Гость", "guest_phone": "+992 93 111 22 33", "address": "ул. Рудаки, 1",
            "items": [{"dish_id": shop.dish_id, "quantity": 2}], **kw}
    res = await shop.client.post(f"/api/v1/delivery/{shop.slug}/orders", json=body)
    assert res.status_code == expect, res.text
    return res.json()


@pytest.mark.asyncio
async def test_online_delivery_goes_to_kitchen_and_cash_desk_after_confirmation(shop):
    await online(shop, expect=403)        # модуль не подключён
    await enable(shop)
    await shop.put("/delivery/rules", {"delivery_enabled": True, "pickup_enabled": False, "delivery_fee": 15,
                                       "delivery_free_from": None, "delivery_min_total": 0})
    await online(shop, kind="PICKUP", expect=409)
    await online(shop, address="", expect=400)
    await online(shop, guest_phone="12345", expect=400)
    await online(shop, items=[{"dish_id": 10 ** 8}], expect=404)
    created = await online(shop)
    status_url = f"/api/v1/delivery/orders/{created['token']}"

    async def public():
        body = (await shop.client.get(status_url)).json()
        assert "guest_phone" not in body and "address" not in body
        return body["status"]

    assert await public() == "NEW"
    assert await shop.get("/pos/orders?status=OPEN") == []       # до подтверждения кухня заказ не видит
    async with await get_session() as db:                         # цену подняли после заказа
        dish = await db.get(Dish, shop.dish_id)
        old = float(dish.price)
        dish.price = old * 2
        await db.commit()

    async def act(expect=200, **kw):
        return await shop.post(f"/delivery/orders/{created['id']}/action", kw, expect=expect)

    confirmed = await act(action="confirm")
    await act(action="confirm", expect=409)
    bill = await shop.get(f"/pos/orders/{confirmed['order_id']}")
    assert bill["total"] == pytest.approx(old * 2 + 15) and bill["service_amount"] == 0 and bill["delivery_fee"] == 15
    assert bill["guest"]["phone"] == "+992 93 111 22 33"
    await shop.call("PATCH", f"/pos/orders/{bill['id']}", {"table_number": "1"}, expect=409)
    await act(action="on_way", courier="Рустам")
    assert await public() == "ON_WAY"
    done = await act(action="done")
    assert done["paid"] is False and [o["id"] for o in (await shop.get("/delivery/orders"))["orders"]] == [created["id"]]
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    await shop.pay(bill)
    assert (await shop.get("/delivery/orders"))["orders"] == []
    await act(action="cancel", reason="Поздно", expect=409)


@pytest.mark.asyncio
async def test_cancelling_the_bill_cancels_the_delivery(shop):
    await enable(shop)
    row = await shop.post("/delivery/orders", {"kind": "PICKUP", "guest_name": "Гость", "guest_phone": "931112233",
                                               "items": [{"dish_id": shop.dish_id}]})
    assert row["status"] == "CONFIRMED" and row["fee"] == 0
    await shop.post(f"/pos/orders/{row['order_id']}/cancel", {"reason": "Передумал"})
    assert (await shop.get("/delivery/orders?history=true"))["orders"][0]["status"] == "CANCELLED"
    other = await shop.post("/delivery/orders", {"kind": "PICKUP", "guest_name": "Гость", "guest_phone": "931112233",
                                                 "items": [{"dish_id": shop.dish_id}]})
    await shop.post(f"/delivery/orders/{other['id']}/action", {"action": "cancel", "reason": "Нет курьера"})
    assert (await shop.get(f"/pos/orders/{other['order_id']}"))["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_one_phone_cannot_flood_the_restaurant(shop):
    await enable(shop)
    for _ in range(3):
        await online(shop)
    await online(shop, expect=429)
    await online(shop, guest_phone="+992 93 000 00 00")


# ---------------------------------------------------------------- Обзор

async def report(shop, **kw):
    data = await shop.get(f"/overview?{WEEK}", **kw)
    return (data, {m["id"]: m for m in data["modules"]}) if "modules" in data else data


def metric(module, label):
    return next(m["value"] for m in module["metrics"] if m["label"] == label)


def test_every_licensed_module_has_a_report():
    assert set(MODULE_TITLES) == set(MODULES) == set(BUILDERS)


@pytest.mark.asyncio
async def test_overview_of_an_empty_restaurant(shop):
    await enable(shop)
    data, modules = await report(shop)
    assert list(modules) == list(MODULES) and all(m["enabled"] for m in modules.values())
    assert modules["staff"]["status"] == "setup"
    await enable(shop, ["menu"])
    data, modules = await report(shop)
    assert [k for k, m in modules.items() if m["enabled"]] == ["menu"]
    assert modules["pos"]["metrics"] == [] and {a["module"] for a in data["attention"]} <= {"menu"}


@pytest.mark.asyncio
async def test_overview_numbers_and_alerts(shop):
    await enable(shop)
    await tables(shop, 4)
    await guest_request(shop, request_type="call_waiter")
    await guest_request(shop, request_type="order", guest_session_id="gs_" + uuid.uuid4().hex, cart_items=[
        {"dish_id": shop.dish_id, "name": "Плов", "quantity": 2, "price": 1}])
    await shop.order(table="2")                                   # заказ официанта — не «с телефона»
    await book(shop, day=str(DAY + timedelta(days=1)))
    await online(shop)
    from sqlalchemy import update
    from app.models.operations import DeliveryOrder
    from app.models.service_request import ServiceRequest
    async with await get_session() as db:
        old = datetime.utcnow() - timedelta(minutes=30)
        await db.execute(update(ServiceRequest).where(ServiceRequest.restaurant_id == shop.rid).values(created_at=old))
        await db.execute(update(DeliveryOrder).where(DeliveryOrder.restaurant_id == shop.rid).values(created_at=old))
        await db.commit()
    for event in ("menu_open", "menu_open", "kiosk_session"):
        res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/usage", json={"event": event})
        assert res.status_code == 204, res.text
    assert (await shop.client.post(f"/api/v1/restaurants/{shop.slug}/usage", json={"event": "x"})).status_code == 422

    data, modules = await report(shop)
    assert metric(modules["menu"], "Открытий меню") == 2 and metric(modules["kiosk"], "Касаний экрана") == 1
    assert metric(modules["ordering"], "Заказов с телефона") == 1
    assert metric(modules["service_dispatch"], "Ждут сейчас") == 1
    assert metric(modules["reservations"], "Броней") == 1 and metric(modules["delivery"], "Заказов") == 1
    assert metric(modules["kds"], "Готовится сейчас") == 2
    assert {"service_dispatch", "kds", "reservations", "delivery"} <= {a["module"] for a in data["attention"]}
    waiter = await staff(shop, "waiter", ["operate_pos"])
    await shop.get(f"/overview?{WEEK}", headers=waiter, expect=403)
    await shop.get(f"/overview?date_from={DAY - timedelta(days=200)}&date_to={DAY}", expect=400)


@pytest.mark.asyncio
async def test_branches_are_for_the_owner_only(shop):
    rows = await shop.get(f"/overview/branches?{WEEK}")
    assert shop.slug in {r["slug"] for r in rows}
    manager = await staff(shop, "manager", ["*"])
    await shop.get(f"/overview/branches?{WEEK}", headers=manager, expect=403)
