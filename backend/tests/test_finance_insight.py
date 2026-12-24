"""Управление финансами и глубокая аналитика: прайм-кост, комиссия банка, план-факт, календарь, прогноз, посадка, расход сырья."""
import io
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from xml.etree import ElementTree

import pytest
from sqlalchemy import update

from app.core.database import get_session
from app.models.dish import Dish
from app.models.operations import PlannedPayment, SalesOrder
from app.models.reservation import DiningTable, TableZone
from app.models.restaurant import Restaurant
from app.services.operations import planning
from tests.test_backoffice import shop, staff  # noqa: F401
from tests.test_money_integrity import PERIOD, TODAY, add_tables, enable


async def finance(shop):
    return await shop.get(f"/finance/overview?{PERIOD}")


async def category(shop, name):
    return next(c["id"] for c in (await finance(shop))["categories"] if c["name"] == name)


async def account(shop, kind="bank"):
    return next(a["id"] for a in (await finance(shop))["accounts"] if a["kind"] == kind)


async def spend(shop, name, amount):
    await shop.post("/finance/transactions", {"account_id": await account(shop), "category_id": await category(shop, name),
                                              "amount": amount, "direction": "out"})


async def set_fee(shop, percent):
    method = next(m for m in (await finance(shop))["payment_methods"] if not m["is_cash"])
    await shop.put(f"/finance/payment-methods/{method['id']}", {**method, "fee_percent": percent})


async def cooked(shop, portion=0.3, price=100, stock=10):
    """Блюдо за 100 с сырьём на 30."""
    beef = await shop.ingredient()
    await shop.receive(await shop.supplier(), beef, stock, price)
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [{"ingredient_id": beef, "quantity": portion}]})
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    return beef


@pytest.mark.asyncio
async def test_prime_cost_and_break_even(shop):
    await cooked(shop)
    order = await shop.order(quantity=10)
    await shop.pay(order, order["total"])
    await spend(shop, "Зарплата", 200)
    await spend(shop, "Аренда", 150)
    pnl = (await finance(shop))["pnl"]
    revenue = pnl["revenue"]
    assert pnl["cogs"] == 300 and pnl["payroll"] == 200 and pnl["prime_cost"] == 500
    assert pnl["prime_cost_percent"] == round(500 / revenue * 100, 1)
    assert pnl["food_cost_percent"] == 30                       # от блюд, а не от суммы со сбором
    assert pnl["revenue_parts"]["dishes"] + pnl["revenue_parts"]["service"] == revenue
    assert pnl["fixed_costs"] == 350 and pnl["variable_costs"] == 300
    assert abs(pnl["break_even"] - 350 / (1 - 300 / revenue)) < 0.01
    # Хозяйственные расходы растут вместе с продажами: порог становится выше
    supplies = await category(shop, "Хозяйственные расходы")
    await shop.put(f"/finance/categories/{supplies}", {"name": "Хозяйственные расходы", "is_variable": True})
    await spend(shop, "Хозяйственные расходы", 100)
    after = (await finance(shop))["pnl"]
    assert after["variable_costs"] == 400 and after["fixed_costs"] == 350 and after["break_even"] > pnl["break_even"]


@pytest.mark.asyncio
async def test_bank_fee_is_charged_and_returned(shop):
    await cooked(shop)
    await set_fee(shop, 2)
    order = await shop.order(quantity=2)
    await shop.pay(order, order["total"], cash=False)
    fee = round(order["total"] * 0.02, 2)
    bank = next(a for a in (await finance(shop))["accounts"] if a["kind"] == "bank")
    assert bank["balance"] == pytest.approx(order["total"] - fee)
    assert next(x["amount"] for x in (await finance(shop))["pnl"]["lines"] if x["kind"] == "bank_fee") == -fee
    # Ставку подняли после продажи: вернётся половина удержанного, а не половина по новой ставке
    await set_fee(shop, 10)
    await shop.post(f"/pos/orders/{order['id']}/refund", {
        "items": [{"item_id": order["items"][0]["id"], "quantity": 1}], "reason": "Не понравилось", "restock": False})
    bank = next(a for a in (await finance(shop))["accounts"] if a["kind"] == "bank")
    assert bank["balance"] == pytest.approx((order["total"] - fee) / 2)
    await shop.post(f"/pos/orders/{order['id']}/refund", {"reason": "Совсем не понравилось", "restock": False})
    assert next(a for a in (await finance(shop))["accounts"] if a["kind"] == "bank")["balance"] == 0
    cash = await shop.order(table="2")
    await shop.pay(cash, cash["total"])
    assert next(a for a in (await finance(shop))["accounts"] if a["kind"] == "cash")["balance"] == cash["total"]


@pytest.mark.asyncio
async def test_transactions_are_paged_with_full_totals(shop):
    for amount in (10, 20, 30):
        await spend(shop, "Аренда", amount)
    page = await shop.get(f"/finance/transactions?{PERIOD}&limit=2")
    assert [t["amount"] for t in page["items"]] == [-30, -20] and page["total"] == 3 and page["expense"] == 60
    rest = await shop.get(f"/finance/transactions?{PERIOD}&limit=2&offset=2")
    assert [t["amount"] for t in rest["items"]] == [-10]
    other = await shop.get(f"/finance/transactions?{PERIOD}&category_id={await category(shop, 'Маркетинг')}")
    assert other["items"] == [] and other["total"] == 0


@pytest.mark.asyncio
async def test_budget_compares_plan_with_fact(shop):
    month = datetime.utcnow().date().replace(day=1).isoformat()
    rent = f"cat:{await category(shop, 'Аренда')}"
    await spend(shop, "Аренда", 1200)
    saved = await shop.put("/finance/budget", {"month": month, "lines": [
        {"line": "revenue", "amount": 10000}, {"line": "cogs", "amount": 3000}, {"line": rent, "amount": 1000}]})
    line = next(x for x in saved["lines"] if x["line"] == rent)
    assert (line["plan"], line["fact"], line["percent"], line["tone"]) == (1000, 1200, 120, "critical")
    assert saved["profit_plan"] == 6000 and saved["profit_fact"] == -1200
    cleared = await shop.put("/finance/budget", {"month": month, "lines": [{"line": rent, "amount": None}]})
    assert next(x for x in cleared["lines"] if x["line"] == rent)["plan"] is None and cleared["profit_plan"] == 7000
    await shop.put("/finance/budget", {"month": month, "lines": [{"line": "cat:999999", "amount": 1}]}, expect=404)


def test_monthly_payment_keeps_its_day():
    row = PlannedPayment(repeat="MONTH", day_of_month=31, due_date=date(2027, 1, 31))
    assert list(planning.occurrences(row, date(2027, 5, 1))) == [
        date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)]
    row = PlannedPayment(repeat="WEEK", due_date=date(2026, 12, 28))
    assert list(planning.occurrences(row, date(2027, 1, 5))) == [date(2026, 12, 28), date(2027, 1, 4)]


@pytest.mark.asyncio
async def test_calendar_forecasts_cash_gap_and_pays_once(shop):
    await shop.post("/finance/transactions", {"account_id": await account(shop), "amount": 1000, "direction": "in",
                                              "category_id": await category(shop, "Прочие доходы")})
    today = date.fromisoformat((await shop.get("/finance/calendar"))["days"][0]["date"])
    due = (today + timedelta(days=5)).isoformat()
    body = {"title": "Аренда зала", "category_id": await category(shop, "Аренда"), "amount": 700, "due_date": due, "repeat": "WEEK"}
    planned = (await shop.post("/finance/planned", body))["id"]
    ahead = await shop.get("/finance/calendar?days=30")
    # 5-й день: 1000 − 700; 12-й день: −400; всего 4 платежа до 30-го дня
    assert ahead["days"][5]["balance_known"] == 300 and ahead["days"][12]["balance_known"] == -400
    assert ahead["gap_known"] == {"date": (today + timedelta(days=12)).isoformat(), "amount": 1800}
    pay = {"account_id": await account(shop), "due_date": due}
    done = await shop.post(f"/finance/planned/{planned}/pay", pay)
    assert done["next"] == (today + timedelta(days=12)).isoformat()
    await shop.post(f"/finance/planned/{planned}/pay", pay, expect=409)
    assert (await shop.get("/finance/calendar"))["start"] == 300
    await shop.call("DELETE", f"/finance/planned/{planned}")
    assert await shop.get("/finance/planned") == []


@pytest.mark.asyncio
async def test_supplier_debt_lands_on_its_due_date(shop):
    supplier, beef = await shop.supplier(payment_terms_days=7), await shop.ingredient()
    await shop.receive(supplier, beef, 10, 50)
    await shop.receive(supplier, beef, 10, 30)
    await shop.post("/finance/supplier-payments", {"supplier_id": supplier, "account_id": await account(shop), "amount": 600})
    days = (await shop.get("/finance/calendar"))["days"]
    assert [e["amount"] for e in days[7]["events"]] == [-200] and not days[0]["events"]


@pytest.mark.asyncio
async def test_receipt_can_be_posted_with_past_date(shop):
    supplier, beef = await shop.supplier(payment_terms_days=3), await shop.ingredient()
    past = (TODAY - timedelta(days=10)).isoformat()
    doc = await shop.receive(supplier, beef, 5, 40, doc_date=past)
    assert doc["posted_at"].startswith(past)
    assert (await finance(shop))["suppliers"][0]["overdue"] == 200         # срок оплаты идёт от дня поставки
    line = [{"ingredient_id": beef, "quantity": 4}]
    await shop.post("/documents", {"doc_type": "INVENTORY", "lines": line})
    await shop.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "doc_date": past, "lines": [{**line[0], "price": 1}]}, expect=409)
    await shop.post("/documents", {"doc_type": "INVENTORY", "doc_date": past, "lines": line}, expect=400)
    await shop.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "doc_date": (TODAY + timedelta(days=3)).isoformat(),
                                   "lines": [{**line[0], "price": 1}]}, expect=400)


@pytest.mark.asyncio
async def test_station_takes_products_from_its_own_warehouse(shop):
    beef = await cooked(shop, portion=1)
    bar = (await shop.post("/warehouses", {"name": "Бар"}))["id"]
    await shop.put(f"/recipes/{shop.dish_id}", {"station": "BAR", "lines": [{"ingredient_id": beef, "quantity": 1}]})
    settings = await shop.get("/analytics/settings")
    stations = [{**s, "warehouse_id": bar if s["code"] == "BAR" else None} for s in settings["kitchen_stations"]]
    await shop.put("/analytics/settings", {**settings, "kitchen_stations": stations, "auto_stop_list": True})
    await shop.post("/pos/orders", {"table_number": "1", "items": [{"dish_id": shop.dish_id, "quantity": 1}]}, expect=409)   # в баре пусто
    main = next(w["id"] for w in await shop.get("/warehouses") if w["is_default"])
    await shop.post("/documents", {"doc_type": "TRANSFER", "warehouse_id": main, "target_warehouse_id": bar,
                                   "lines": [{"ingredient_id": beef, "quantity": 3}]})
    order = await shop.order(quantity=2)
    await shop.pay(order, order["total"])
    assert (await shop.stock(beef))["by_warehouse"] == {str(main): 7, str(bar): 1}
    await shop.post(f"/pos/orders/{order['id']}/refund", {
        "items": [{"item_id": order["items"][0]["id"], "quantity": 1}], "reason": "Ошибка заказа", "restock": True})
    assert (await shop.stock(beef))["by_warehouse"] == {str(main): 7, str(bar): 2}
    wrong = [{**s, "warehouse_id": 999999} for s in stations]
    await shop.put("/analytics/settings", {**settings, "kitchen_stations": wrong}, expect=404)


@pytest.mark.asyncio
async def test_deep_report_on_hall_and_products(shop):
    beef = await cooked(shop)
    await add_tables(shop, "1", "2", hours="10:00 — 20:00")
    async with await get_session() as db:
        dish = await db.get(Dish, shop.dish_id)
        dish.modifiers = [{"name": "Соус", "options": [{"name": "Перечный", "price": 5}]}]
        await db.commit()
    order = await shop.order(quantity=2, options=["Перечный"])
    await shop.pay(order, order["total"])
    async with await get_session() as db:      # гости просидели час вчетвером
        await db.execute(update(SalesOrder).where(SalesOrder.id == order["id"]).values(
            guests_count=4, opened_at=datetime.utcnow() - timedelta(hours=1),
            closed_at=datetime.utcnow()))
        await db.commit()
    await shop.post("/documents", {"doc_type": "WRITEOFF", "reason": "Порча", "lines": [{"ingredient_id": beef, "quantity": 0.4}]})
    await shop.post("/documents", {"doc_type": "INVENTORY", "lines": [{"ingredient_id": beef, "quantity": 8.8}]})
    today = (await shop.get("/finance/calendar"))["days"][0]["date"]
    deep = await shop.get(f"/analytics/deep?date_from={today}&date_to={today}")
    seat, revenue = deep["seating"], order["total"]
    assert (seat["tables"], seat["seats"], seat["hours"], seat["turnover"]) == (2, 16, 10, 0.5)
    assert seat["occupancy_percent"] == 2.5                               # 4 гостя × 1 час из 16 мест × 10 часов
    assert seat["revpash"] == round(revenue / 160 + 1e-9, 2)
    assert abs(sum(h["percent"] for h in seat["by_hour"]) - 25) <= 0.2    # 4 из 16 мест в течение часа
    assert deep["weekdays"][0]["revenue"] == revenue and deep["sources"][0]["share"] == 100
    option = deep["modifiers"][0]
    assert (option["option"], option["quantity"], option["share"], option["revenue"]) == ("Перечный", 2, 100, 10)
    used = deep["consumption"][0]
    # По техкартам 0,6; списали 0,4; на полке 8,8 вместо 9,0
    assert (used["planned"], used["written_off"], used["difference"], used["actual"]) == (0.6, 0.4, 0.2, 1.2)
    assert used["deviation_percent"] == 100 and used["amount"] == 60 and used["counted"]
    assert {r["reason"]: r["amounts"][-1] for r in deep["losses"]["rows"]} == {"Порча": 40, "Недостача при инвентаризации": 20}


@pytest.mark.asyncio
async def test_menu_sections_add_up_to_revenue(shop):
    await cooked(shop)
    order = await shop.order(quantity=3)
    await shop.pay(order, order["total"] + 0, tip_amount=0)
    report = await shop.dashboard()
    assert sum(Decimal(str(p["amount"])) for p in report["revenue_parts"]) == Decimal(str(report["totals"]["revenue"]))


@pytest.mark.asyncio
async def test_guest_retention(shop):
    await cooked(shop)
    ids = []
    for table in ("1", "2", "3"):
        order = await shop.order(table=table)
        await shop.pay(order, order["total"])
        ids.append(order["id"])
    now = datetime.utcnow()
    async with await get_session() as db:      # гость 1 был месяц назад и сегодня, гость 2 впервые сегодня
        for order_id, guest, closed in ((ids[0], 1, now - timedelta(days=30)), (ids[1], 1, now), (ids[2], 2, now)):
            await db.execute(update(SalesOrder).where(SalesOrder.id == order_id).values(guest_id=guest, closed_at=closed))
        await db.commit()
    guests = (await shop.get(f"/analytics/deep?{PERIOD}"))["retention"]
    assert (guests["new"], guests["returning"], guests["returning_percent"], guests["lost"]) == (1, 1, 50, 0)


@pytest.mark.asyncio
async def test_export_is_one_valid_workbook_and_respects_rights(shop, client):
    await cooked(shop)
    await enable(shop, "staff")
    order = await shop.order(quantity=1, comment="=HYPERLINK(1)")
    await shop.pay(order, order["total"])
    await spend(shop, "Аренда", 10)

    async def sheets(headers):
        res = await client.get(f"{shop.base}/analytics/export?{PERIOD}", headers=headers)
        assert res.status_code == 200, res.text
        with zipfile.ZipFile(io.BytesIO(res.content)) as book:
            for name in book.namelist():
                ElementTree.fromstring(book.read(name))                   # каждый лист — правильный XML
            root = ElementTree.fromstring(book.read("xl/workbook.xml"))
        return [s.get("name") for s in root.iter() if s.tag.endswith("}sheet")]

    owner = await sheets(shop.headers)
    assert {"Сводка", "Прибыль и убытки", "Столы", "Операции", "Зарплата"} <= set(owner) and len(owner) == len(set(owner))
    analyst = await sheets(await staff(shop, "analyst", ["view_analytics"]))
    assert "Операции" not in analyst and "Зарплата" not in analyst and "Прибыль и убытки" in analyst
    waiter = await staff(shop, "waiter", ["operate_pos"], "no-export")
    assert (await client.get(f"{shop.base}/analytics/export?{PERIOD}", headers=waiter)).status_code == 403
