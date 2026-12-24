"""Секреты Telegram не уходят в открытые ответы, экран кухни доступен только сотрудникам ресторана."""
import uuid

import pytest
import pytest_asyncio

from app.core.security import create_admin_token
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest

TOKEN = "123456:TEST-not-a-real-token"
CHAT = "-100777000111"


async def new_session():
    from app.core import database
    await database.init_engine()
    return database.AsyncSessionLocal()


@pytest_asyncio.fixture
async def venue():
    async with await new_session() as db:
        rest = Restaurant(slug=f"sec-{uuid.uuid4().hex[:10]}", name="Проверка", telegram_enabled=True,
                          telegram_bot_token=TOKEN, telegram_chat_id=CHAT)
        db.add(rest)
        await db.flush()
        order = ServiceRequest(restaurant_id=rest.id, table_number="1", request_type="order", status="PENDING",
                               cart_items=[{"name": "Плов", "quantity": 1}])
        db.add(order)
        await db.commit()
        return {"id": rest.id, "slug": rest.slug, "order": order.id, "url": f"/api/v1/restaurants/{rest.slug}"}


def staff(role, permissions, restaurant_id, slug):
    return {"Authorization": "Bearer " + create_admin_token(role, permissions, restaurant_id, slug)}


async def stored(venue):
    async with await new_session() as db:
        rest = await db.get(Restaurant, venue["id"])
        return rest.telegram_bot_token, rest.telegram_chat_id


@pytest.mark.asyncio
async def test_open_responses_have_no_telegram_secrets(venue, client, admin_headers):
    for url in ("/api/v1/restaurants", venue["url"], venue["url"] + "/full-menu", venue["url"] + "/engine-config",
                f"/api/v1/kiosk/{venue['slug']}/config"):
        body = (await client.get(url)).text
        assert TOKEN not in body and CHAT not in body, url
        assert "telegram_bot_token" not in body, url
    updated = await client.put(venue["url"], json={"tagline": "Новый"}, headers=admin_headers)
    assert updated.status_code == 200 and TOKEN not in updated.text


@pytest.mark.asyncio
async def test_telegram_settings_only_for_manager_and_without_token(venue, client):
    url = venue["url"] + "/telegram-settings"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=staff("waiter", ["view_menu"], venue["id"], venue["slug"]))).status_code == 403
    assert (await client.get(url, headers=staff("manager", ["*"], venue["id"] + 100000, "x"))).status_code == 403
    res = await client.get(url, headers=staff("manager", ["*"], venue["id"], venue["slug"]))
    assert res.json() == {"telegram_enabled": True, "telegram_chat_id": CHAT, "has_bot_token": True}


@pytest.mark.asyncio
async def test_saving_empty_token_keeps_it_and_null_removes_it(venue, client, admin_headers):
    async def save(**data):
        assert (await client.put(venue["url"], json=data, headers=admin_headers)).status_code == 200
        return await stored(venue)

    assert await save(telegram_bot_token="", telegram_chat_id="  ") == (TOKEN, CHAT)
    assert await save(telegram_bot_token=" 9:new ") == ("9:new", CHAT)
    assert await save(telegram_bot_token=None, telegram_chat_id=None) == (None, None)


@pytest.mark.asyncio
async def test_kitchen_requires_staff_of_this_restaurant(venue, client, admin_headers):
    await client.put(venue["url"], json={"telegram_enabled": False}, headers=admin_headers)
    board = venue["url"] + "/kds/orders"
    ticket = f"{board}/{venue['order']}"
    calls = [("GET", board, None), ("PATCH", ticket + "/items/0", {"status": "READY"}),
             ("PATCH", ticket + "/status", {"status": "COMPLETED"})]
    stranger = staff("chef", ["view_menu"], venue["id"] + 100000, "other")
    for method, url, body in calls:
        assert (await client.request(method, url, json=body)).status_code == 401, url
        assert (await client.request(method, url, json=body, headers=stranger)).status_code == 403, url
    async with await new_session() as db:
        order = await db.get(ServiceRequest, venue["order"])
        assert order.status == "PENDING" and "status" not in order.cart_items[0]

    chef = staff("chef", ["view_menu", "toggle_stop_list"], venue["id"], venue["slug"])
    for method, url, body in calls:
        assert (await client.request(method, url, json=body, headers=chef)).status_code == 200, url
