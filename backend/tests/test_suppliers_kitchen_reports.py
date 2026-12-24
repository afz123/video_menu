"""Контроль поставщиков, сроки годности, экран кухни и отчёты в Telegram."""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.database import get_session
from app.models.operations import PurchaseOrder, ReportSettings
from app.models.restaurant import Restaurant
from app.services.operations import reports
from app.services.operations.suppliers import parse_price_list
from app.services.telegram_service import TelegramService
from tests.test_backoffice import shop as base_shop, staff  # noqa: F401
from tests.test_team_guests_delivery import enable

TODAY = date.today()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def shop(base_shop):   # noqa: F811
    return base_shop


@pytest.fixture
def sent(monkeypatch):
    """Вместо Telegram складываем сообщения в список."""
    out = []

    async def fake(bot_token, chat_id, text, reply_markup=None, exact_chat=False):
        out.append((chat_id, text, exact_chat))
        return True
    monkeypatch.setattr(TelegramService, "send_message", staticmethod(fake))
    return out


async def connect(shop, **settings):
    async with await get_session() as db:
        (await db.get(Restaurant, shop.rid)).telegram_bot_token = f"bot-{shop.rid}"
        await db.commit()
    return await shop.put("/reports/settings", {"is_enabled": True, "chat_id": "555", "send_time": "00:00", "weekly": True, "monthly": True,
                                                "alerts_enabled": True, "skip_modules": [], **settings})


async def in_db(shop, action):
    async with await get_session() as db:
        restaurant = await db.get(Restaurant, shop.rid)
        return await action(db, restaurant, await reports.report_settings(db, shop.rid))


# ---------------------------------------------------------------- Поставщики

def test_price_list_formats():
    rows, skipped = parse_price_list("Наименование;Ед;Цена, с.;Мин. заказ\nГовядина;кг;1 250,50 с.;5\nЛук;кг;договорная;\n;;;\n")
    assert [(r["name"], str(r["price"]), str(r["min_quantity"])) for r in rows] == [("Говядина", "1250.50", "5")]
    assert skipped[0]["name"] == "Лук" and skipped[0]["row"] == 3
    assert [str(r["price"]) for r in parse_price_list("Мука\t12\nРис\t18,5")[0]] == ["12", "18.5"]


@pytest.mark.asyncio
async def test_prices_drive_purchase_plan(shop):
    beef = await shop.ingredient(min_stock=10)
    dear, cheap = await shop.supplier(), await shop.supplier(name="Дешёвый двор")
    await shop.receive(dear, beef, 1, 100)       # накладная сама обновляет прайс-лист
    plan = (await shop.get("/purchase-plan"))[0]
    assert plan["supplier_id"] == dear and plan["price"] == 100 and plan["cheaper"] is None

    found = await shop.post(f"/suppliers/{cheap}/price-list", {"text": "говядина;80;20\nНеизвестный товар;5"})
    assert [r["ingredient_id"] for r in found["rows"]] == [beef, None]
    await shop.put(f"/suppliers/{cheap}/prices", {"rows": [{"ingredient_id": beef, "price": 80, "min_quantity": 20}]})
    assert (await shop.get("/purchase-plan"))[0]["supplier_id"] == cheap   # основной поставщик не выбран
    item = await shop.stock(beef)
    await shop.put(f"/ingredients/{beef}", {**{k: item[k] for k in ("name", "unit", "min_stock")}, "default_supplier_id": dear})
    plan = (await shop.get("/purchase-plan"))[0]
    assert plan["supplier_id"] == dear and plan["cheaper"]["supplier_id"] == cheap and plan["cheaper"]["saving"] == 180

    await shop.put(f"/suppliers/{dear}/prices", {"rows": [{"ingredient_id": beef, "price": 150}]})
    alerts = (await shop.get("/supplier-control"))["alerts"]
    assert [a["supplier_id"] for a in alerts if a["kind"] == "price"] == [dear]
    assert (await shop.get(f"/suppliers/{dear}/card"))["prices"][0]["best_elsewhere"] == 80
    await shop.put(f"/suppliers/{dear}/prices", {"rows": [{"ingredient_id": 10 ** 8, "price": 1}]}, expect=404)
    waiter = await staff(shop, "waiter", ["operate_pos"], f"sup-{shop.rid}")
    await shop.get("/supplier-control", headers=waiter, expect=403)


@pytest.mark.asyncio
async def test_defects_do_not_enter_stock_or_debt(shop):
    beef, supplier = await shop.ingredient(), await shop.supplier()

    async def receipt(expect=200, **line):
        return await shop.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "lines": [
            {"ingredient_id": beef, "quantity": 8, "price": 50, **line}]}, expect=expect)

    await receipt(defect_quantity=2, expect=400)
    doc = await receipt(defect_quantity=2, defect_reason="Запах")
    assert (await shop.stock(beef))["quantity"] == 8 and doc["total"] == 400
    control = await shop.get("/supplier-control")
    claim, score = control["claims"][0], control["scores"][0]
    assert claim["amount"] == 100 and score["defect_percent"] == 20 and score["debt"] == 400
    await shop.post(f"/supplier-claims/{claim['id']}", {"status": "SENT"})
    await shop.post(f"/supplier-claims/{claim['id']}", {"status": "CLOSED"}, expect=400)
    await shop.post(f"/supplier-claims/{claim['id']}", {"status": "CLOSED", "resolution": "REPLACED"})
    await shop.post(f"/supplier-claims/{claim['id']}", {"status": "SENT"}, expect=409)

    await receipt(quantity=0, expect=400)
    spoiled = await receipt(quantity=0, defect_quantity=3, defect_reason="Всё испорчено")
    assert spoiled["total"] == 0 and (await shop.stock(beef))["quantity"] == 8
    await shop.post(f"/documents/{spoiled['id']}/cancel")
    second = await receipt(defect_quantity=1, defect_reason="Мятая тара")
    await shop.post(f"/documents/{second['id']}/cancel")
    assert [c["status"] for c in (await shop.get("/supplier-control"))["claims"]] == ["CLOSED"]


@pytest.mark.asyncio
async def test_late_delivery_contract_and_tasks(shop):
    beef = await shop.ingredient()
    supplier = await shop.supplier(contract_until=str(TODAY + timedelta(days=5)))
    order = await shop.post("/purchase-orders", {"supplier_id": supplier, "expected_date": str(TODAY + timedelta(days=1)),
                                                 "lines": [{"ingredient_id": beef, "quantity": 5, "price": 10}]})
    await shop.post(f"/purchase-orders/{order['id']}/send")
    async with await get_session() as db:
        (await db.get(PurchaseOrder, order["id"])).expected_date = TODAY - timedelta(days=3)
        await db.commit()
    await shop.post(f"/suppliers/{supplier}/notes", {"kind": "TASK", "text": "Попросить скидку"}, expect=400)
    note = await shop.post(f"/suppliers/{supplier}/notes", {"kind": "TASK", "text": "Попросить скидку", "due_date": str(TODAY - timedelta(days=2))})
    assert {a["kind"] for a in (await shop.get("/supplier-control"))["alerts"]} == {"late", "contract", "task"}
    await shop.receive(supplier, beef, 5, 10, purchase_order_id=order["id"])
    await shop.post(f"/supplier-notes/{note['id']}/done")
    control = await shop.get("/supplier-control")
    assert "late" not in {a["kind"] for a in control["alerts"]} and "task" not in {a["kind"] for a in control["alerts"]}
    assert control["scores"][0]["on_time_percent"] == 0 and control["scores"][0]["avg_delay_days"] >= 2


# ---------------------------------------------------------------- Кухня

@pytest.mark.asyncio
async def test_expiry_uses_what_is_left(shop):
    """Старая партия израсходована — предупреждать о ней незачем."""
    beef, milk, supplier = await shop.ingredient(), await shop.ingredient("Молоко", "л"), await shop.supplier()

    async def receipt(item, quantity, day):
        await shop.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "lines": [
            {"ingredient_id": item, "quantity": quantity, "price": 10, "expires_at": str(TODAY + timedelta(days=day))}]})

    await receipt(beef, 5, 1)
    await receipt(beef, 5, 30)
    await receipt(milk, 4, 1)
    await shop.post("/documents", {"doc_type": "WRITEOFF", "reason": "Продано", "lines": [
        {"ingredient_id": beef, "quantity": 5}, {"ingredient_id": milk, "quantity": 1}]})
    await enable(shop)
    board = (await shop.client.get(f"/api/v1/restaurants/{shop.slug}/kds/board", headers=shop.headers)).json()
    assert [(x["name"], float(x["quantity"])) for x in board["expiring"]] == [("Молоко", 3)]


@pytest.mark.asyncio
async def test_kitchen_board_and_recipe_for_cook(shop):
    beef, sauce = await shop.ingredient(), await shop.ingredient("Соус", "л", kind="semi", auto_expand=False, min_stock=3)
    await shop.put(f"/ingredients/{sauce}/recipe", {"lines": [{"ingredient_id": beef, "quantity": 0.5}]})
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [{"ingredient_id": beef, "quantity": 0.2}], "cook_minutes": 15, "instructions": "Жарить 4 минуты"})
    await enable(shop)
    cook = await staff(shop, "chef", ["view_menu"], f"cook-{shop.rid}")
    url = f"/api/v1/restaurants/{shop.slug}/kds"
    board = (await shop.client.get(f"{url}/board", headers=cook)).json()
    assert board["prepare"][0]["name"] == "Соус" and float(board["prepare"][0]["quantity"]) == 3
    recipe = await shop.client.get(f"{url}/recipes/{shop.dish_id}", headers=cook)
    assert recipe.json()["instructions"] == "Жарить 4 минуты" and "cost" not in recipe.text and "price" not in recipe.text
    assert (await shop.client.get(f"{url}/board")).status_code == 401
    assert (await shop.client.get(f"{url}/recipes/{10 ** 8}", headers=cook)).status_code == 404
    await enable(shop, ["menu", "kds"])
    assert (await shop.client.get(f"{url}/recipes/{shop.dish_id}", headers=cook)).status_code == 403
    assert (await shop.client.get(f"{url}/board", headers=cook)).json()["has_stock"] is False


@pytest.mark.asyncio
async def test_expired_and_expiring_are_separate_alerts(shop):
    old, soon, supplier = await shop.ingredient("Сыр"), await shop.ingredient("Зелень"), await shop.supplier()
    for item, day in ((old, -2), (soon, 2)):
        await shop.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "lines": [
            {"ingredient_id": item, "quantity": 1, "price": 10, "expires_at": str(TODAY + timedelta(days=day))}]})
    alerts = {a["text"]: a["severity"] for a in (await shop.get(f"/overview?date_from={TODAY}&date_to={TODAY}"))["attention"]}
    assert alerts["Вышел срок годности: Сыр"] == "critical" and alerts["Истекает срок годности: Зелень"] == "warning"


# ---------------------------------------------------------------- Telegram

@pytest.mark.asyncio
async def test_report_settings_are_validated(shop, sent):
    await shop.put("/reports/settings", {"is_enabled": True, "send_time": "09:00", "weekly": True, "monthly": True, "alerts_enabled": True}, expect=400)
    await connect(shop)
    for bad in ({"chat_id": "мой чат"}, {"skip_modules": ["нет такого"]}):
        await shop.put("/reports/settings", {"is_enabled": True, "chat_id": "555", "send_time": "09:00", "weekly": True, "monthly": True,
                                             "alerts_enabled": True, **bad}, expect=400)
    waiter = await staff(shop, "waiter", ["view_analytics"], f"rep-{shop.rid}")
    await shop.get("/reports/settings", headers=waiter, expect=403)
    await shop.post("/reports/send", {"target": "owner"})
    assert sent[0][0] == "555" and sent[0][2] is True and "Сравнение с тем же днём неделю назад" in sent[-1][1]
    await shop.post("/reports/send", {"target": "kitchen"}, expect=400)
    assert "Обзор" in "".join((await shop.get("/reports/preview"))["messages"])


@pytest.mark.asyncio
async def test_daily_report_goes_once_and_escapes_text(shop, sent):
    await enable(shop)
    await connect(shop, kitchen_chat_id="-100777")
    async with await get_session() as db:
        row = await db.get(ReportSettings, shop.rid)
        assert row.last_daily is not None   # включили после времени отправки: сегодня уже не шлём
        row.last_daily = None
        (await db.get(Restaurant, shop.rid)).name = "Дом <плова>"
        await db.commit()
    assert await in_db(shop, reports.run_daily) is True
    assert await in_db(shop, reports.run_daily) is False
    assert {chat for chat, *_ in sent} == {"555", "-100777"}
    assert "Дом &lt;плова&gt;" in sent[0][1] and "Дом <плова>" not in sent[0][1]


@pytest.mark.asyncio
async def test_urgent_alert_is_not_repeated_until_resolved(shop, sent):
    await enable(shop)
    beef = await shop.ingredient(min_stock=5)
    await connect(shop)

    async def check():
        async with await get_session() as db:
            (await db.get(ReportSettings, shop.rid)).checked_at = None
            await db.commit()
        return await in_db(shop, reports.run_alerts)

    first = await check()
    assert any("Говядина" in text for text in first) and sent
    assert await check() == []
    lamb = await shop.ingredient("Баранина", min_stock=5)
    assert any("Баранина" in text for text in await check())
    supplier = await shop.supplier(payment_terms_days=10)
    await shop.receive(supplier, lamb, 50, 10)
    assert await check() == []   # одну проблему решили — про вторую второй раз не пишем
    await shop.receive(supplier, beef, 50, 10)
    assert await check() == []
    await shop.post("/documents", {"doc_type": "WRITEOFF", "reason": "Испортилось", "lines": [{"ingredient_id": beef, "quantity": 50}]})
    assert any("Говядина" in text for text in await check())
    assert await in_db(shop, reports.run_alerts) == []   # чаще раза в пять минут не проверяем


@pytest.mark.asyncio
async def test_shift_close_and_refund_reach_owner(shop, sent):
    await shop.post("/pos/shifts/open", {"opening_cash": 100})
    order = await shop.order()
    await shop.pay(order)
    await connect(shop)
    await shop.post(f"/pos/orders/{order['id']}/refund", {"reason": "Гость <недоволен>", "restock": True})
    await shop.post("/pos/shifts/close", {"actual_cash": 90})
    assert "Гость &lt;недоволен&gt;" in sent[0][1] and "Недостача: <b>10 " in sent[1][1]
    await connect(shop, alerts_enabled=False)
    await shop.post("/pos/shifts/open", {"opening_cash": 90})
    assert len(sent) == 2


@pytest.mark.asyncio
async def test_bot_commands_only_answer_known_chats(shop, sent):
    await connect(shop, kitchen_chat_id="777")

    async def say(text, chat):
        sent.clear()
        async with await get_session() as db:
            await reports.handle_command(f"bot-{shop.rid}", {"text": text, "chat": {"id": chat}}, db)
        return "".join(t for _, t, _ in sent)

    assert "<code>999</code>" in await say("/start", 999)
    assert await say("/report", 999) == "" and await say("привет", 555) == ""
    assert "Меню" in await say("/report@shop_bot", 555) and "Кухня" in await say("/report", 777)


def test_numbers_are_readable():
    assert reports.show(10775, "money", "TJS") == "10 775 TJS" and reports.show(12.5, "percent", "") == "12,5%"
    assert "🔴" in reports.change({"value": 30, "previous": 20, "kind": "percent", "better": "down"})
    assert reports.readable("Упала на 88.9% <b>") == "Упала на 88,9% &lt;b&gt;"


def test_long_report_is_split():
    parts = reports.split(["а" * 3000, "б" * 3000, "\n".join(["строка"] * 1200)])
    assert len(parts) >= 3 and all(len(p) <= 4096 for p in parts)


def test_weekly_and_monthly_periods():
    row = ReportSettings(weekly=True, monthly=True)
    assert reports.due_periods(row, date(2027, 2, 1)) == [   # понедельник и первое число
        (date(2027, 1, 31), date(2027, 1, 31)), (date(2027, 1, 25), date(2027, 1, 31)), (date(2027, 1, 1), date(2027, 1, 31))]
    assert len(reports.due_periods(row, date(2027, 2, 3))) == 1


@pytest.mark.asyncio
async def test_bot_cannot_touch_foreign_reservation(shop, monkeypatch):
    from app.models.reservation import TableReservation
    from tests.test_module_audit import book, tables
    async def quiet(*args, **kwargs):
        return True
    monkeypatch.setattr(TelegramService, "answer_callback_query", staticmethod(quiet))
    monkeypatch.setattr(TelegramService, "edit_message_reply_markup", staticmethod(quiet))
    await tables(shop, 4)
    booking = await book(shop)
    async with await get_session() as db:
        await TelegramService.handle_callback_query("чужой-бот", {"id": "1", "data": f"cancel_bk_{booking['id']}"}, db)
        status = (await db.execute(select(TableReservation.status).where(TableReservation.id == booking["id"]))).scalar_one()
        assert status != "CANCELLED"
