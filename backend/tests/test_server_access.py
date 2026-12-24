"""Перебор паролей, спам, вход после смены пароля, журнал действий, старт без базы."""
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.core import rate_limit
from app.core.config import settings
from app.core.database import get_session as new_session
from app.core.security import create_admin_token, generate_table_signature
from app.services.seed_data import add_new_columns

LOGIN = "/api/v1/auth/login"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def venue(client, admin_headers):
    uid = uuid.uuid4().hex[:8]
    slug, login = f"srv-{uid}", f"waiter_{uid}"
    rest = (await client.post("/api/v1/restaurants", headers=admin_headers, json={
        "name": "Сервер", "slug": slug, "admin_password": "Manager-pass-1",
        "enabled_modules": ["menu", "ordering", "service_dispatch", "pos"]})).json()
    category = (await client.post("/api/v1/categories", headers=admin_headers, json={
        "restaurant_id": rest["id"], "name_translations": {"ru": "Супы"}, "icon": "x", "display_order": 1})).json()
    dish = (await client.post("/api/v1/dishes", headers=admin_headers, json={
        "restaurant_id": rest["id"], "category_id": category["id"], "name_translations": {"ru": "Борщ"}, "price": 40})).json()
    await client.post("/api/v1/auth/staff", headers=admin_headers, json={
        "username": login, "password": "Waiter-pass-1", "role": "waiter", "restaurant_slug": slug,
        "permissions": ["view_menu", "resolve_requests", "operate_pos"]})
    return {"id": rest["id"], "slug": slug, "dish": dish["id"], "waiter": login, "manager": f"manager_{slug}",
            "url": f"/api/v1/restaurants/{slug}", "office": f"/api/v1/backoffice/{slug}"}


async def enter(client, login, password):
    return await client.post(LOGIN, json={"username": login, "password": password})


async def journal(client, venue, admin_headers, action):
    return (await client.get(f"{venue['office']}/audit?action={action}", headers=admin_headers)).json()["rows"]


@pytest.mark.asyncio
async def test_password_guessing_stops_but_other_people_can_enter(client, venue):
    for _ in range(rate_limit.LOGIN_FAILS_FROM_ADDRESS):
        assert (await enter(client, venue["waiter"], "wrong")).status_code == 401
    assert (await enter(client, venue["waiter"], "Waiter-pass-1")).status_code == 429
    assert (await enter(client, venue["manager"], "Manager-pass-1")).status_code == 200


@pytest.mark.asyncio
async def test_table_cannot_flood_the_kitchen(client, venue):
    order = {"table_number": "1", "request_type": "order", "cart_items": [{"dish_id": venue["dish"], "quantity": 1}]}
    codes = [(await client.post(f"{venue['url']}/service-requests", json=order)).status_code
             for _ in range(rate_limit.TABLE_REQUESTS + 1)]
    assert set(codes[:-1]) == {200} and codes[-1] == 429
    assert (await client.post(f"{venue['url']}/service-requests", json={**order, "table_number": "2"})).status_code == 200


@pytest.mark.asyncio
async def test_table_must_exist_or_have_signed_code(client, venue, admin_headers):
    async def order(**extra):
        return (await client.post(f"{venue['url']}/service-requests", json={
            "table_number": "777", "request_type": "order", "cart_items": [{"dish_id": venue["dish"], "quantity": 1}], **extra})).status_code

    async def rule(value):
        assert (await client.put(f"{venue['url']}/ui-config", headers=admin_headers,
                                 json={"service_bar": {"table_check": value}})).status_code == 200

    place = {"restaurant_slug": venue["slug"]}
    zone = (await client.post("/api/v1/reservations/admin/zones", headers=admin_headers, json={**place, "name": "Зал"})).json()["zone"]
    await client.post("/api/v1/reservations/admin/tables", headers=admin_headers, json={**place, "zone_id": zone["id"], "table_number": "A1"})
    signed = generate_table_signature(venue["id"], "777")
    assert await order() == 404 and await order(table_token=signed) == 200 and await order(table_number="A1") == 200
    await rule("signed")
    assert await order(table_number="A1") == 403 and await order(table_token=signed) == 200
    await rule("any")
    assert await order() == 200


@pytest.mark.asyncio
async def test_new_password_closes_old_sessions(client, venue, admin_headers):
    old = (await enter(client, venue["waiter"], "Waiter-pass-1")).json()["token"]
    # Вход был за минуту до смены пароля
    async with await new_session() as db:
        import jwt
        payload = jwt.decode(old, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        old = jwt.encode({**payload, "iat": payload["iat"] - 60}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    change = {"current_password": "Waiter-pass-1", "new_password": "short"}
    assert (await client.post("/api/v1/auth/change-password", headers=bearer(old), json=change)).status_code == 400
    res = await client.post("/api/v1/auth/change-password", headers=bearer(old), json={**change, "new_password": "Waiter-pass-2"})
    assert res.status_code == 200
    floor = f"{venue['office']}/pos/floor"
    assert (await client.get(floor, headers=bearer(old))).status_code == 401
    assert (await client.get(floor, headers=bearer(res.json()["token"]))).status_code == 200
    assert (await enter(client, venue["waiter"], "Waiter-pass-1")).status_code == 401


@pytest.mark.asyncio
async def test_cash_shift_needs_its_own_permission(client, venue, admin_headers):
    waiter = bearer((await enter(client, venue["waiter"], "Waiter-pass-1")).json()["token"])
    url = f"{venue['office']}/pos/shifts/open"
    assert (await client.post(url, headers=waiter, json={"opening_cash": 0})).status_code == 403
    staff = (await client.get(f"/api/v1/auth/staff?restaurant_slug={venue['slug']}", headers=admin_headers)).json()
    user = next(u for u in staff if u["username"] == venue["waiter"])
    await client.put(f"/api/v1/auth/staff/{user['id']}", headers=admin_headers, json={"permissions": [*user["permissions"], "manage_shift"]})
    assert (await client.post(url, headers=waiter, json={"opening_cash": 0})).status_code == 200
    assert "выданы права: manage_shift" in (await journal(client, venue, admin_headers, "staff"))[0]["text"]


@pytest.mark.asyncio
async def test_update_keeps_shift_access_for_people_who_already_had_it(client, venue):
    async with await new_session() as db:
        await db.execute(text("ALTER TABLE admin_users DROP COLUMN sessions_from"))
        await db.commit()
        conn = await db.connection()
        await add_new_columns(conn, conn.dialect.name == "postgresql")
        await db.commit()
    token = (await enter(client, venue["waiter"], "Waiter-pass-1")).json()
    assert "manage_shift" in token["permissions"]


@pytest.mark.asyncio
async def test_journal_keeps_who_changed_what(client, venue, admin_headers):
    manager = bearer((await enter(client, venue["manager"], "Manager-pass-1")).json()["token"])
    await client.put(f"/api/v1/dishes/{venue['dish']}", headers=manager, json={"price": 55})
    row = (await journal(client, venue, admin_headers, "price"))[0]
    assert row["user"] == venue["manager"] and "40 → 55" in row["text"]

    order = (await client.post(f"{venue['office']}/pos/orders", headers=manager, json={
        "table_number": "5", "items": [{"dish_id": venue["dish"], "quantity": 2}]})).json()
    await client.post(f"{venue['office']}/pos/orders/{order['id']}/discount", headers=manager, json={"percent": 10, "reason": "Друг"})
    row = (await journal(client, venue, admin_headers, "discount"))[0]
    assert row["amount"] == 11 and row["reason"] == "Друг"
    waiter = bearer((await enter(client, venue["waiter"], "Waiter-pass-1")).json()["token"])
    assert (await client.get(f"{venue['office']}/audit", headers=waiter)).status_code == 403


@pytest.mark.asyncio
async def test_clearing_the_list_keeps_history_for_reports(client, venue, admin_headers):
    await client.post(f"{venue['url']}/service-requests", json={"table_number": "1", "request_type": "call_waiter", "nps_score": 5})
    listed = f"{venue['url']}/service-requests"
    assert len((await client.get(listed, headers=admin_headers)).json()) == 1
    assert (await client.delete(f"{listed}/clear-all", headers=admin_headers)).json()["deleted_count"] == 1
    assert (await client.get(listed, headers=admin_headers)).json() == []
    async with await new_session() as db:
        kept = (await db.execute(text("SELECT nps_score, status FROM service_requests WHERE restaurant_id = :r"), {"r": venue["id"]})).all()
    assert [tuple(r) for r in kept] == [(5, "COMPLETED")]


@pytest.mark.asyncio
async def test_owner_sees_the_network_and_staff_only_own_place(client, venue):
    token = create_admin_token("waiter", ["view_menu"], venue["id"], venue["slug"], venue["waiter"])
    assert [r["slug"] for r in (await client.get("/api/v1/restaurants", headers=bearer(token))).json()] == [venue["slug"]]


@pytest.mark.asyncio
async def test_production_does_not_fall_back_to_sqlite(monkeypatch, caplog):
    from app.core import database
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+asyncpg://menu:hidden-word@127.0.0.1:1/menu")
    monkeypatch.setattr(database, "_engine", None)
    monkeypatch.setattr(database, "AsyncSessionLocal", None)
    monkeypatch.setattr(database, "CONNECT_ATTEMPTS", 2)
    monkeypatch.setattr(database, "CONNECT_PAUSE_SECONDS", 0)
    with pytest.raises(RuntimeError) as error:
        await database.init_engine()
    assert "hidden-word" not in str(error.value) + caplog.text
