"""Замкнутый цикл учёта: закупка → склад → техкарта → заказ → касса → финансы → аналитика."""
import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
import pytest_asyncio

from app.core.database import get_session
from app.core.security import create_admin_token
from app.models.admin_user import AdminUser
from app.models.category import Category
from app.models.dish import Dish
from app.models.restaurant import Restaurant

ALL = ["menu", "ordering", "service_dispatch", "guest_finance", "reservations", "kiosk", "kds",
       "pos", "inventory", "finance", "analytics"]


class Shop:
    """Отдельный ресторан на каждый тест: остатки и касса не пересекаются."""

    def __init__(self, client, headers, slug, rid, dish_id):
        self.client, self.headers, self.slug, self.rid, self.dish_id = client, headers, slug, rid, dish_id
        self.base = f"/api/v1/backoffice/{slug}"

    async def call(self, method, path, body=None, expect=200, headers=None):
        res = await self.client.request(method, self.base + path, json=body, headers=headers or self.headers)
        assert res.status_code == expect, f"{method} {path}: {res.status_code} {res.text}"
        return res.json()

    async def get(self, path, **kw):
        return await self.call("GET", path, **kw)

    async def post(self, path, body=None, **kw):
        return await self.call("POST", path, body or {}, **kw)

    async def put(self, path, body, **kw):
        return await self.call("PUT", path, body, **kw)

    async def ingredient(self, name="Говядина", unit="кг", **kw):
        return (await self.post("/ingredients", {"name": name, "unit": unit, **kw}))["id"]

    async def supplier(self, **kw):
        return (await self.post("/suppliers", {"name": "Мясной двор", **kw}))["id"]

    async def receive(self, supplier, ingredient, quantity, price, **kw):
        return await self.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "lines": [
            {"ingredient_id": ingredient, "quantity": quantity, "price": price}], **kw})

    async def stock(self, ingredient):
        return next(i for i in await self.get("/ingredients") if i["id"] == ingredient)

    async def order(self, table="1", quantity=1, **kw):
        return await self.post("/pos/orders", {"table_number": table, "items": [
            {"dish_id": self.dish_id, "quantity": quantity, **kw}]})

    async def method(self, cash=True):
        return next(m["id"] for m in (await self.get("/pos/floor"))["payment_methods"] if m["is_cash"] is cash)

    async def pay(self, order, amount=None, cash=True, expect=200, **kw):
        return await self.post(f"/pos/orders/{order['id']}/pay", {"payments": [
            {"method_id": await self.method(cash), "amount": amount or order["total"]}], **kw}, expect=expect)

    async def dashboard(self):
        # С запасом в день: учётная дата зависит от часового пояса ресторана
        today = datetime.utcnow().date()
        return await self.get(f"/analytics/dashboard?date_from={today - timedelta(days=1)}&date_to={today + timedelta(days=1)}")


async def staff(shop, role, permissions, username=None):
    """Заголовки сотрудника. Сервер сверяет токен с учётной записью, поэтому она должна существовать."""
    username = username or f"u-{uuid.uuid4().hex[:8]}"
    async with await get_session() as db:
        db.add(AdminUser(username=username, password_hash="x", role=role, permissions=permissions,
                         restaurant_id=shop.rid, is_active=True))
        await db.commit()
    return {"Authorization": "Bearer " + create_admin_token(role, permissions, shop.rid, shop.slug, username=username)}


@pytest_asyncio.fixture
async def shop(client, admin_headers):
    slug = f"ops-{uuid.uuid4().hex[:10]}"
    async with await get_session() as db:
        rest = Restaurant(slug=slug, name="Тест учёта", currency="TJS", service_charge_percent=10.0, enabled_modules=ALL)
        db.add(rest)
        await db.flush()
        category = Category(restaurant_id=rest.id, name_translations={"ru": "Горячее"})
        db.add(category)
        await db.flush()
        dish = Dish(restaurant_id=rest.id, category_id=category.id, name_translations={"ru": "Стейк"}, price=100,
                    modifiers=[{"id": "s", "name": "Соус", "type": "multiple", "options": [{"name": "Трюфель", "price": 20}]}])
        db.add(dish)
        await db.commit()
        ids = rest.id, dish.id
    return Shop(client, admin_headers, slug, *ids)


@pytest.mark.asyncio
async def test_full_cycle_from_supplier_to_profit(shop):
    supplier = await shop.supplier(payment_terms_days=0)
    beef = await shop.ingredient(min_stock=1, default_supplier_id=supplier)
    purchase = await shop.post("/purchase-orders", {"supplier_id": supplier, "lines": [
        {"ingredient_id": beef, "quantity": 10, "price": 60}]})
    await shop.post(f"/purchase-orders/{purchase['id']}/send")
    await shop.receive(supplier, beef, 4, 60, purchase_order_id=purchase["id"])
    assert (await shop.get("/purchase-orders"))[0]["status"] == "PARTIAL"
    await shop.receive(supplier, beef, 6, 80, purchase_order_id=purchase["id"])
    assert (await shop.get("/purchase-orders"))[0]["status"] == "RECEIVED"
    item = await shop.stock(beef)
    assert item["quantity"] == 10 and item["avg_cost"] == 72      # (4*60 + 6*80) / 10

    recipe = await shop.put(f"/recipes/{shop.dish_id}", {"station": "HOT", "cook_minutes": 15, "lines": [
        {"ingredient_id": beef, "quantity": 0.5}]})
    assert recipe["cost"] == 36 and recipe["food_cost_percent"] == 36

    await shop.post("/pos/shifts/open", {"opening_cash": 500})
    order = await shop.order(quantity=2)
    assert (order["subtotal"], order["service_amount"], order["total"]) == (200, 20, 220)
    paid = await shop.pay(order, amount=250)
    assert paid["change"] == 30 and paid["status"] == "CLOSED" and paid["cost_total"] == 72
    assert (await shop.stock(beef))["quantity"] == 9

    accounts = (await shop.get("/finance/overview?date_from=2026-01-01&date_to=2026-01-02"))["accounts"]
    cash = next(a for a in accounts if a["kind"] == "cash")
    assert cash["balance"] == 720
    result = await shop.post("/finance/supplier-payments", {"supplier_id": supplier, "account_id": cash["id"], "amount": 220})
    assert result["debt"] == 500                                  # 720 поступило, 220 оплачено
    closed = await shop.post("/pos/shifts/close", {"actual_cash": 490})
    assert (closed["expected_cash"], closed["difference"]) == (500, -10)

    report = await shop.dashboard()
    assert report["totals"]["revenue"] == 220 and report["totals"]["orders"] == 1
    assert report["pnl"]["cogs"] == 72 and report["pnl"]["gross_profit"] == 148
    assert report["pnl"]["net_profit"] == 138                     # минус недостача 10
    assert report["dishes"][0]["cost"] == 72
    titles = " | ".join(i["title"] for i in report["insights"])
    assert "Просрочена оплата" in titles and "Недостача" in titles


@pytest.mark.asyncio
async def test_guest_price_is_taken_from_menu_not_from_request(shop, client):
    res = await client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={
        "table_number": "7", "request_type": "order", "guest_session_id": "kiosk_internal_t", "tip_amount": 5,
        "cart_items": [{"dish_id": shop.dish_id, "name": "Стейк", "price": 1, "quantity": 2, "chosen_options": [{"name": "Трюфель", "price": 0}]},
                       {"dish_id": "pairing_1", "name": "Вино", "price": 30, "quantity": 1}]})
    assert res.status_code == 200, res.text
    assert res.json()["subtotal_amount"] == 270                   # 2 × (100 + 20) + 30
    order = (await shop.get("/pos/orders?status=OPEN"))[0]
    assert order["source"] == "QR" and order["subtotal"] == 270 and order["tip_amount"] == 5
    assert [i["price_verified"] for i in order["items"]] == [True, False]
    more = await shop.order(table="7")
    assert more["id"] == order["id"] and len(more["items"]) == 3  # дозаказ официанта попал в тот же счёт


@pytest.mark.asyncio
async def test_kitchen_status_reaches_order_and_time_is_utc(shop, client):
    await shop.put(f"/recipes/{shop.dish_id}", {"station": "BAR", "cook_minutes": 1, "lines": []})
    await shop.order()
    kds = f"/api/v1/restaurants/{shop.slug}/kds/orders"
    board = (await client.get(kds, headers=shop.headers)).json()
    assert {"code": "HOT", "name": "Горячий цех"} in board["stations"]
    ticket = board["orders"][0]
    assert ticket["created_at"].endswith("Z") and ticket["cart_items"][0]["station"] == "BAR"
    await client.patch(f"{kds}/{ticket['id']}/items/0", json={"status": "READY"}, headers=shop.headers)
    order = (await shop.get("/pos/orders"))[0]
    assert order["items"][0]["status"] == "READY"
    assert (await shop.dashboard())["kitchen"][0]["station"] == "BAR"


@pytest.mark.asyncio
async def test_cancel_with_writeoff_and_refund(shop):
    beef, supplier = await shop.ingredient(), await shop.supplier()
    await shop.receive(supplier, beef, 10, 50)
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [
        {"ingredient_id": beef, "quantity": 1}, {"ingredient_id": beef, "quantity": 0.5, "modifier_option": "Трюфель"}]})
    order = await shop.order(quantity=1, options=["Трюфель"])
    order = await shop.post(f"/pos/orders/{order['id']}/items/{order['items'][0]['id']}/cancel",
                            {"reason": "Пережарен", "write_off": True})
    assert order["total"] == 0 and (await shop.stock(beef))["quantity"] == 8.5
    await shop.order(quantity=1)
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    paid = await shop.pay((await shop.get("/pos/orders?status=OPEN"))[0], cash=False)
    assert (await shop.stock(beef))["quantity"] == 7.5
    await shop.post(f"/pos/orders/{paid['id']}/refund", {"reason": "Жалоба гостя"})
    assert (await shop.stock(beef))["quantity"] == 7.5            # блюдо съедено — сырьё не вернулось
    report = await shop.dashboard()
    assert report["totals"]["revenue"] == 0 and report["pnl"]["cogs"] == 0 and report["pnl"]["losses"] == 125
    await shop.post(f"/pos/orders/{paid['id']}/refund", {"reason": "Повтор"}, expect=409)


@pytest.mark.asyncio
async def test_semi_finished_inventory_and_document_cancel(shop):
    beef, supplier = await shop.ingredient(), await shop.supplier()
    mince = await shop.ingredient("Фарш", kind="semi", recipe_yield=2, auto_expand=False)
    await shop.put(f"/ingredients/{mince}/recipe", {"lines": [{"ingredient_id": beef, "quantity": 3}]})
    receipt = await shop.receive(supplier, beef, 10, 40)
    await shop.post("/documents", {"doc_type": "PRODUCTION", "lines": [{"ingredient_id": mince, "quantity": 4}]})
    assert (await shop.stock(beef))["quantity"] == 4
    made = await shop.stock(mince)
    assert made["quantity"] == 4 and made["avg_cost"] == 60       # 6 кг × 40 / 4
    doc = await shop.post("/documents", {"doc_type": "INVENTORY", "lines": [{"ingredient_id": beef, "quantity": 3}]})
    assert doc["total"] == -40 and doc["lines"][0]["book_quantity"] == 4
    await shop.post(f"/documents/{doc['id']}/cancel")
    assert (await shop.stock(beef))["quantity"] == 4
    await shop.post(f"/documents/{doc['id']}/cancel", expect=409)
    await shop.post(f"/documents/{receipt['id']}/cancel")
    assert (await shop.stock(beef))["quantity"] == -6             # расход остался, прихода больше нет
    await shop.put(f"/ingredients/{mince}/recipe", {"lines": [{"ingredient_id": mince, "quantity": 1}]}, expect=409)


@pytest.mark.asyncio
async def test_auto_stop_list_follows_stock_but_respects_manual_stop(shop, client):
    beef, supplier = await shop.ingredient(), await shop.supplier()
    cfg = await shop.get("/analytics/settings")
    await shop.put("/analytics/settings", {**cfg, "auto_stop_list": True})
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [{"ingredient_id": beef, "quantity": 1}]})

    async def available():
        return (await shop.get("/recipes"))["dishes"][0]["is_available"]

    assert await available() is False
    await shop.receive(supplier, beef, 5, 10)
    assert await available() is True
    toggle = f"/api/v1/dishes/{shop.dish_id}/toggle-stop-list"
    assert (await client.patch(toggle, headers=shop.headers)).status_code == 200
    await shop.receive(supplier, beef, 5, 10)
    assert await available() is False                             # снято человеком — приход не возвращает


@pytest.mark.asyncio
async def test_shift_and_payment_guards(shop):
    order = await shop.order()
    await shop.pay(order, expect=409)                             # смена не открыта
    await shop.post("/pos/shifts/open", {"opening_cash": 100})
    await shop.post("/pos/shifts/open", {"opening_cash": 100}, expect=409)
    await shop.pay(order, amount=1, expect=400)
    await shop.pay(order, amount=9999, cash=False, expect=400)    # сдача с карты невозможна
    await shop.post("/pos/shifts/close", {"actual_cash": 0}, expect=409)
    discounted = await shop.post(f"/pos/orders/{order['id']}/discount", {"percent": 50, "reason": "Постоянный гость"})
    assert discounted["total"] == 55
    moved = await shop.call("PATCH", f"/pos/orders/{order['id']}", {"table_number": "VIP"})
    assert moved["table_number"] == "VIP"
    await shop.pay(discounted, tip_amount=0)
    closed = await shop.post("/pos/shifts/close", {"actual_cash": 155})
    assert closed["difference"] == 0
    assert (await shop.post("/pos/shifts/open"))["opening_cash"] == 155


@pytest.mark.asyncio
async def test_license_permission_and_tenant_isolation(shop, client, admin_headers):
    other = await client.get("/api/v1/restaurants/asr-royale")
    name = f"ali-{uuid.uuid4().hex[:6]}"
    waiter = await staff(shop, "waiter", ["operate_pos"], name)
    stranger = {"Authorization": "Bearer " + create_admin_token("manager", ["*"], other.json()["id"], "asr-royale")}
    await shop.get("/pos/floor", headers=waiter)
    await shop.get("/finance/overview?date_from=2026-01-01&date_to=2026-01-02", headers=waiter, expect=403)
    await shop.get("/pos/floor", headers=stranger, expect=403)
    buyer = {"Authorization": "Bearer " + create_admin_token("waiter", ["manage_purchasing"], shop.rid, shop.slug)}
    for path in ("/suppliers", "/purchase-plan", "/purchase-orders", "/ingredients"):
        await shop.get(path, headers=buyer)
    await shop.get("/documents", headers=buyer, expect=403)
    assert (await client.get(f"{shop.base}/pos/floor")).status_code == 401
    order = await shop.post("/pos/orders", {"table_number": "1", "items": [{"dish_id": shop.dish_id}]}, headers=waiter)
    assert order["waiter"] == name
    await shop.post(f"/pos/orders/{order['id']}/discount", {"percent": 10, "reason": "Друг"}, headers=waiter, expect=403)

    supplier = await shop.supplier()
    beef = await shop.ingredient()
    async with await get_session() as db:
        foreign = Restaurant(slug=f"ops-{uuid.uuid4().hex[:10]}", name="Чужой", enabled_modules=ALL)
        db.add(foreign)
        await db.commit()
        slug = foreign.slug
    alien = Shop(client, admin_headers, slug, 0, shop.dish_id)
    await alien.put(f"/recipes/{shop.dish_id}", {"lines": []}, expect=404)
    await alien.post("/documents", {"doc_type": "RECEIPT", "supplier_id": supplier, "lines": [
        {"ingredient_id": beef, "quantity": 1}]}, expect=404)

    async with await get_session() as db:
        rest = await db.get(Restaurant, shop.rid)
        rest.enabled_modules = ["menu"]
        await db.commit()
    for path in ("/pos/floor", "/ingredients", "/finance/overview?date_from=2026-01-01&date_to=2026-01-02",
                 "/analytics/dashboard?date_from=2026-01-01&date_to=2026-01-02"):
        await shop.get(path, expect=403)


@pytest.mark.asyncio
async def test_parallel_payment_charges_once(shop):
    """Гонка кассиров. На SQLite блокировки нет, поэтому доказательна только на PostgreSQL."""
    from app.core.database import init_engine
    if "postgresql" not in (await init_engine()).dialect.name:
        pytest.skip("нужен PostgreSQL")
    beef, supplier = await shop.ingredient(), await shop.supplier()
    await shop.receive(supplier, beef, 100, 10)
    await shop.put(f"/recipes/{shop.dish_id}", {"lines": [{"ingredient_id": beef, "quantity": 1}]})
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    order, method = await shop.order(), await shop.method()
    body = {"payments": [{"method_id": method, "amount": order["total"]}]}
    url = f"{shop.base}/pos/orders/{order['id']}/pay"
    results = await asyncio.gather(*[shop.client.post(url, json=body, headers=shop.headers) for _ in range(8)])
    assert sorted(r.status_code for r in results) == [200] + [409] * 7
    assert (await shop.stock(beef))["quantity"] == 99
    # Одновременные заказы за один стол — один счёт
    await asyncio.gather(*[shop.order(table="5") for _ in range(6)])
    opened = await shop.get("/pos/orders?status=OPEN")
    assert len(opened) == 1 and len(opened[0]["items"]) == 6


@pytest.mark.asyncio
async def test_login_returns_staff_permissions(shop, client):
    """Без прав в ответе входа админка прячет от сотрудника вкладку кассы."""
    name, password = f"ali-{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    created = await client.post("/api/v1/auth/staff", headers=shop.headers, json={
        "username": name, "password": password, "role": "waiter",
        "permissions": ["view_menu", "operate_pos"], "restaurant_slug": shop.slug})
    assert created.status_code == 200, created.text
    login = (await client.post("/api/v1/auth/login", json={"username": name, "password": password})).json()
    assert login["role"] == "waiter"
    assert login["permissions"] == ["view_menu", "operate_pos"]
