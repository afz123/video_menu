"""Ошибки, найденные при проверке модулей: брони, вызовы, заказы гостя, права, Telegram."""
import uuid
from datetime import date, datetime, timedelta

import pytest

from app.core.database import get_session
from app.models.admin_user import AdminUser
from app.models.reservation import DiningTable, TableZone
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services.reservation_service import ReservationService
from app.services.telegram_service import TelegramService
from tests.test_backoffice import shop, staff  # noqa: F401  (shop — фикстура)

VISIT = (date.today() + timedelta(days=20)).isoformat()


async def tables(shop, *capacities):
    async with await get_session() as db:
        zone = TableZone(restaurant_id=shop.rid, name="Зал", floor=1)
        db.add(zone)
        await db.flush()
        rows = [DiningTable(restaurant_id=shop.rid, zone_id=zone.id, table_number=str(i + 1),
                            min_capacity=1, max_capacity=c, is_active=True) for i, c in enumerate(capacities)]
        db.add_all(rows)
        await db.commit()
        return [t.id for t in rows]


async def book(shop, day=VISIT, time="19:00", guests=2, expect=200, **kw):
    res = await shop.client.post("/api/v1/reservations", json={
        "restaurant_slug": shop.slug, "reservation_date": day, "start_time": time, "guests_count": guests,
        "guest_name": "Гость", "guest_phone": "+992900001122", **kw})
    assert res.status_code == expect, res.text
    return res.json()


async def guest_request(shop, expect=200, **kw):
    res = await shop.client.post(f"/api/v1/restaurants/{shop.slug}/service-requests", json={"table_number": "1", **kw})
    assert res.status_code == expect, res.text
    return res.json()


async def last_request(shop):
    from sqlalchemy import select
    async with await get_session() as db:
        return (await db.execute(select(ServiceRequest).where(ServiceRequest.restaurant_id == shop.rid)
                                 .order_by(ServiceRequest.id.desc()).limit(1))).scalar_one()


@pytest.mark.asyncio
async def test_confirming_a_booking_keeps_its_table(shop):
    first, second = await tables(shop, 2, 2)
    booking = await book(shop, table_id=first)
    url = f"/api/v1/reservations/{booking['id']}/status"

    async def patch(body, expect=200):
        res = await shop.client.patch(url, json=body, headers=shop.headers)
        assert res.status_code == expect, res.text

    async def saved():
        rows = (await shop.client.get(f"/api/v1/reservations/admin/list?restaurant_slug={shop.slug}&date_from={VISIT}",
                                      headers=shop.headers)).json()
        return next(r for r in rows if r["id"] == booking["id"])

    # Старый клиент присылал table_id: null вместе со сменой статуса
    await patch({"status": "CONFIRMED", "table_id": None, "admin_notes": None})
    assert (await saved())["table_number"] == "1"
    await book(shop, table_id=second)
    await patch({"table_id": second}, expect=409)          # стол занят другой бронью
    await patch({"table_id": 10 ** 8}, expect=404)
    waiter = await staff(shop, "waiter", ["operate_pos"])
    assert (await shop.client.patch(url, json={"status": "CANCELLED"}, headers=waiter)).status_code == 403


@pytest.mark.asyncio
async def test_booking_without_free_table_and_in_the_past_is_refused(shop):
    await tables(shop, 2)
    await book(shop)
    await book(shop, time="20:00", expect=409)             # 19:00 + 90 минут ещё занято
    await book(shop, guests=9, expect=409)
    await book(shop, day=(date.today() - timedelta(days=2)).isoformat(), expect=400)


@pytest.mark.parametrize("hours,expected", [
    ("11:00 — 23:00", ("11:00", "22:30")), ("08:15-22:00", ("08:30", "21:30")),
    ("18:00 — 02:00", ("18:00", "23:30")), ("круглосуточно", ("11:00", "22:30")), (None, ("11:00", "22:30")),
])
def test_slots_follow_opening_hours(hours, expected):
    assert ReservationService.booking_hours(hours) == expected


@pytest.mark.asyncio
async def test_guest_sees_real_order_status_of_own_session_only(shop):
    session = "gs_" + uuid.uuid4().hex
    created = await guest_request(shop, request_type="order", guest_session_id=session,
                                  cart_items=[{"dish_id": shop.dish_id, "name": "Плов", "quantity": 1, "price": 1}])
    url = f"/api/v1/restaurants/{shop.slug}/guest-orders"

    async def status(key):
        res = await shop.client.get(url, params={"guest_session_id": key})
        assert res.status_code == 200, res.text
        return [r["status"] for r in res.json()]

    assert await status(session) == ["PENDING"]
    assert await status("gs_" + uuid.uuid4().hex) == [] and await status("gs") == []
    request = await last_request(shop)
    assert created["id"] == request.id
    res = await shop.client.patch(f"/api/v1/restaurants/{shop.slug}/service-requests/{request.id}/status",
                                  json={"status": "COOKING"}, headers=shop.headers)
    assert res.status_code == 200, res.text
    assert await status(session) == ["COOKING"]
    request = await last_request(shop)
    assert request.responded_at and not request.ready_at


@pytest.mark.asyncio
async def test_hidden_service_charge_is_not_charged(shop):
    async with await get_session() as db:
        rest = await db.get(Restaurant, shop.rid)
        rest.theme_config = {"ui_config": {"cart": {"show_service_charge": False}}}
        await db.commit()
    assert float((await shop.order())["service_amount"]) == 0
    await guest_request(shop, request_type="order", cart_items=[
        {"dish_id": shop.dish_id, "name": "Плов", "quantity": 1, "price": 1}])
    assert not (await last_request(shop)).service_charge_amount


@pytest.mark.asyncio
async def test_fired_employee_loses_access_at_once(shop):
    from sqlalchemy import update
    name = f"u-{uuid.uuid4().hex[:8]}"
    headers = await staff(shop, "waiter", ["operate_pos"], name)
    await shop.get("/pos/floor", headers=headers)
    async with await get_session() as db:
        await db.execute(update(AdminUser).where(AdminUser.username == name).values(permissions=["view_menu"]))
        await db.commit()
    await shop.get("/pos/floor", headers=headers, expect=403)      # права сняты
    async with await get_session() as db:
        await db.execute(update(AdminUser).where(AdminUser.username == name).values(is_active=False))
        await db.commit()
    await shop.get("/pos/floor", headers=headers, expect=401)      # уволен


@pytest.mark.asyncio
async def test_waiter_cannot_edit_menu_or_open_a_branch(shop):
    waiter = await staff(shop, "waiter", ["operate_pos"])
    manager = await staff(shop, "manager", ["*"])
    client = shop.client
    assert (await client.post(f"/api/v1/categories?restaurant_slug={shop.slug}", headers=waiter,
                              json={"name_translations": {"ru": "Взлом"}})).status_code in (403, 422)
    assert (await client.get(f"/api/v1/auth/staff?restaurant_slug={shop.slug}", headers=waiter)).status_code == 403
    branch = {"slug": f"x-{uuid.uuid4().hex[:8]}", "name": "Филиал"}
    assert (await client.post("/api/v1/restaurants", headers=manager, json=branch)).status_code == 403


@pytest.mark.asyncio
async def test_telegram_button_changes_only_the_request_of_its_bot(shop, monkeypatch):
    async def ok(*args, **kwargs):
        return True
    for name in [n for n in dir(TelegramService) if n.startswith(("answer_callback", "edit_message"))]:
        monkeypatch.setattr(TelegramService, name, ok)
    async with await get_session() as db:
        (await db.get(Restaurant, shop.rid)).telegram_bot_token = "1:own"
        db.add(ServiceRequest(restaurant_id=shop.rid, table_number="1", request_type="call_waiter", status="PENDING"))
        await db.commit()
    request = await last_request(shop)

    async def press(data, token):
        async with await get_session() as db:
            await TelegramService.handle_callback_query(token, {
                "id": "1", "data": data, "from": {"first_name": "Али"},
                "message": {"message_id": 1, "text": "", "chat": {"id": 1}}}, db)
        return await last_request(shop)

    assert (await press(f"take_#{request.id}", "2:foreign")).status == "PENDING"
    assert (await press("take_1", "2:foreign")).status == "PENDING"
    taken = await press(f"take_#{request.id}", "1:own")
    assert taken.status == "ACKNOWLEDGED" and taken.responded_at
    done = await press(f"done_#{request.id}", "1:own")
    assert done.status == "COMPLETED" and done.responded_at == taken.responded_at


@pytest.mark.asyncio
async def test_request_time_is_marked_as_utc(shop):
    await guest_request(shop, request_type="call_waiter")
    rows = (await shop.client.get(f"/api/v1/restaurants/{shop.slug}/service-requests", headers=shop.headers)).json()
    assert rows[0]["created_at"].endswith("Z")
    assert abs(datetime.utcnow() - datetime.fromisoformat(rows[0]["created_at"][:-1])) < timedelta(minutes=1)
