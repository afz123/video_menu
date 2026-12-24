"""Общая корзина стола, данные для темпа стола на кухне и выход, который переживает перезапуск."""
import asyncio

import pytest
from sqlalchemy import select, update

from app.core.database import get_session as new_session
from app.core.security import create_admin_token, generate_table_signature
from app.models.operations import DishProduction, TableCart
from app.models.service_request import ServiceRequest
from tests.test_hall_comfort import SESSION, STRANGER, bearer, venue  # noqa: F401


def line(venue, uid, quantity=1, **extra):
    return {"uid": f"line-no-{uid}", "dish_id": venue["dish"], "name": "Борщ", "quantity": quantity, "price": 1, **extra}


async def share(client, venue, session, *lines, table="1", token=None, expect=200):
    answer = await client.put(f"{venue['guest']}/table-cart", json={
        "table": table, "token": token or generate_table_signature(venue["id"], table), "guest_session_id": session, "items": list(lines)})
    assert answer.status_code == expect, answer.text
    return answer


async def send(client, venue, session, *lines, whole=False, signed=True, **extra):
    return await client.post(f"{venue['url']}/service-requests", json={
        "table_number": "1", "request_type": "order", "guest_session_id": session, "whole_table": whole,
        "table_token": generate_table_signature(venue["id"], "1") if signed else None, "cart_items": list(lines), **extra})


async def requests_of(venue):
    async with await new_session() as db:
        return (await db.execute(select(ServiceRequest).where(ServiceRequest.restaurant_id == venue["id"]).order_by(ServiceRequest.id))).scalars().all()


@pytest.mark.asyncio
async def test_neighbours_see_menu_prices_and_no_session_keys(client, venue):
    await share(client, venue, SESSION, line(venue, "a", 2))
    seen = await share(client, venue, STRANGER)
    others = seen.json()["others"]
    assert others[0]["total"] == 80 and others[0]["items"][0]["price"] == 40       # телефон прислал цену 1
    assert SESSION not in seen.text and "line-no-a" not in seen.text
    assert (await share(client, venue, SESSION, line(venue, "a", 2))).json()["others"] == []
    assert (await share(client, venue, "gs_" + "d" * 32, table="2")).json()["others"] == []


@pytest.mark.asyncio
async def test_table_cart_needs_the_table_signature(client, venue):
    await share(client, venue, SESSION, token="0" * 32, expect=403)
    await share(client, venue, SESSION, token=generate_table_signature(venue["id"], "2"), expect=403)
    assert (await send(client, venue, SESSION, line(venue, "a"), whole=True, signed=False)).status_code == 403


@pytest.mark.asyncio
async def test_text_from_a_phone_is_not_shown_to_others(client, venue):
    await share(client, venue, SESSION, {**line(venue, "a"), "dish_id": 999999, "name": "Реклама"}, line(venue, "b"))
    others = (await share(client, venue, STRANGER)).json()["others"]
    assert [i["name"] for i in others[0]["items"]] == ["Борщ"]


@pytest.mark.asyncio
async def test_whole_table_goes_as_one_order_and_never_twice(client, venue):
    await share(client, venue, SESSION, line(venue, "a", 2))
    await share(client, venue, STRANGER, line(venue, "b", 1, comment="без сметаны"))
    sent = await send(client, venue, STRANGER, line(venue, "b", 1, comment="без сметаны"), whole=True, tip_percent=10, guest_comment="Скорее")
    assert sent.status_code == 200 and sent.json()["subtotal_amount"] == 120 and sent.json()["tip_amount"] == 12
    assert "телефонов: 2" in sent.json()["guest_comment"]
    # Сосед узнаёт об этом из корзины, не может отправить то же ещё раз и видит состояние заказа
    synced = (await share(client, venue, SESSION, line(venue, "a", 2))).json()
    assert synced["sent"] == {"line-no-a": {"quantity": 2, "by_me": False}}
    assert (await send(client, venue, SESSION, line(venue, "a", 2))).status_code == 409
    assert len(await requests_of(venue)) == 1
    mine = (await client.get(f"{venue['url']}/guest-orders", params={"guest_session_id": SESSION})).json()
    assert [r["id"] for r in mine] == [sent.json()["id"]]
    again = (await client.get(f"{venue['guest']}/table-bill", params={"table": "1", "token": generate_table_signature(venue["id"], "1")})).json()["order"]
    assert again["items"][0]["quantity"] == 3


@pytest.mark.asyncio
async def test_own_order_does_not_come_back_through_a_neighbour(client, venue):
    await share(client, venue, SESSION, line(venue, "a"))
    old_tab = "gs_" + "e" * 32
    await share(client, venue, old_tab, line(venue, "a"))        # тот же телефон после повторного скана
    assert (await share(client, venue, SESSION, line(venue, "a"))).json()["others"] == []
    assert (await send(client, venue, SESSION, line(venue, "a"))).status_code == 200
    assert (await share(client, venue, STRANGER, line(venue, "b"))).json()["others"] == []
    assert (await send(client, venue, STRANGER, line(venue, "b"), whole=True)).json()["subtotal_amount"] == 40
    assert (await share(client, venue, old_tab, line(venue, "a"))).json()["sent"]["line-no-a"]["by_me"] is True


@pytest.mark.asyncio
async def test_failed_order_leaves_drafts_untouched(client, venue, admin_headers):
    await share(client, venue, SESSION, line(venue, "a"))
    await client.patch(f"/api/v1/dishes/{venue['dish']}/toggle-stop-list", headers=admin_headers)
    assert (await send(client, venue, STRANGER, line(venue, "b"), whole=True)).status_code == 409
    seen = (await share(client, venue, STRANGER, line(venue, "b"))).json()
    assert len(seen["others"]) == 1 and seen["sent"] == {}


@pytest.mark.asyncio
async def test_two_phones_send_the_whole_table_at_once(client, venue):
    await share(client, venue, SESSION, line(venue, "a"))
    await share(client, venue, STRANGER, line(venue, "b"))
    answers = await asyncio.gather(send(client, venue, SESSION, line(venue, "a"), whole=True, client_key="key-aaaaaa"),
                                   send(client, venue, STRANGER, line(venue, "b"), whole=True, client_key="key-bbbbbb"))
    async with await new_session() as db:
        if db.bind.dialect.name != "postgresql":
            pytest.skip("блокировки проверяются только на PostgreSQL")
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert [r.subtotal_amount for r in await requests_of(venue)] == [80]


@pytest.mark.asyncio
async def test_next_guests_do_not_inherit_drafts(client, venue, admin_headers):
    office = venue["office"]
    await client.post(f"{office}/pos/shifts/open", headers=admin_headers, json={"opening_cash": 0})
    await share(client, venue, SESSION, line(venue, "a"))
    await send(client, venue, STRANGER, line(venue, "b"))
    bill = next(o for o in (await client.get(f"{office}/pos/orders", headers=admin_headers)).json() if o["status"] == "OPEN")
    methods = (await client.get(f"{office}/pos/floor", headers=admin_headers)).json()["payment_methods"]
    cash = next(m for m in methods if m["is_cash"])
    paid = await client.post(f"{office}/pos/orders/{bill['id']}/pay", headers=admin_headers, json={"payments": [{"method_id": cash["id"], "amount": bill["total"]}]})
    assert paid.status_code == 200, paid.text
    assert (await share(client, venue, STRANGER)).json()["others"] == []


@pytest.mark.asyncio
async def test_forgotten_phone_disappears(client, venue):
    from datetime import datetime, timedelta
    await share(client, venue, SESSION, line(venue, "a"))
    async with await new_session() as db:
        await db.execute(update(TableCart).where(TableCart.guest_session_id == SESSION, TableCart.restaurant_id == venue["id"])
                         .values(seen_at=datetime.utcnow() - timedelta(hours=1)))
        await db.commit()
    assert (await share(client, venue, STRANGER, line(venue, "b"))).json()["others"] == []
    assert (await send(client, venue, STRANGER, line(venue, "b"), whole=True)).json()["subtotal_amount"] == 40


@pytest.mark.asyncio
async def test_kitchen_gets_cooking_time(client, venue, admin_headers):
    await client.put(f"/api/v1/restaurants/{venue['slug']}", headers=admin_headers, json={"enabled_modules": ["menu", "ordering", "pos", "kds"]})
    async with await new_session() as db:
        row = await db.get(DishProduction, venue["dish"])
        if row is None:
            db.add(DishProduction(dish_id=venue["dish"], restaurant_id=venue["id"], cook_minutes=25))
        else:
            row.cook_minutes = 25
        await db.commit()
    await send(client, venue, SESSION, line(venue, "a"))
    answer = (await client.get(f"{venue['url']}/kds/orders", headers=admin_headers)).json()
    assert answer["cook_minutes"] == {str(venue["dish"]): 25} and len(answer["orders"]) == 1


@pytest.mark.asyncio
async def test_logout_survives_a_restart(client, venue):
    token, other = (create_admin_token(role="superadmin", username="superadmin") for _ in range(2))
    assert (await client.get("/api/v1/restaurants", headers=bearer(token))).status_code == 200
    for _ in range(2):
        assert (await client.post("/api/v1/auth/logout", json={"token": token})).status_code == 200
    # Список в базе, а не в памяти процесса: новый процесс прочитает его так же
    assert (await client.get("/api/v1/restaurants", headers=bearer(token))).status_code == 401
    assert (await client.post("/api/v1/auth/verify", json={"token": token})).json() == {"valid": False}
    assert (await client.get("/api/v1/restaurants", headers=bearer(other))).status_code == 200
    assert (await client.post("/api/v1/auth/logout", json={"token": "мусор"})).status_code == 200
