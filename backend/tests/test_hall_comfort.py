"""Удобство зала: счёт стола у гостя, оценка, своя бронь, бронь от хостес, часы разделов, своя смена."""
import uuid
from datetime import date, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.core.database import get_session as new_session
from app.core.security import generate_table_signature
from app.models.service_request import ServiceRequest
from app.services.operations.orders import in_hours

SESSION, STRANGER = "gs_" + "a" * 32, "gs_" + "b" * 32
TOMORROW = (date.today() + timedelta(days=2)).isoformat()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def venue(client, admin_headers):
    uid = uuid.uuid4().hex[:8]
    slug = f"hall-{uid}"
    rest = (await client.post("/api/v1/restaurants", headers=admin_headers, json={
        "name": "Зал", "slug": slug, "admin_password": "Manager-pass-1", "service_charge_percent": 10,
        "enabled_modules": ["menu", "ordering", "service_dispatch", "guest_finance", "reservations", "pos", "loyalty", "staff", "finance"]})).json()
    category = (await client.post("/api/v1/categories", headers=admin_headers, json={
        "restaurant_id": rest["id"], "name_translations": {"ru": "Супы"}, "icon": "x", "display_order": 1})).json()
    dish = (await client.post("/api/v1/dishes", headers=admin_headers, json={
        "restaurant_id": rest["id"], "category_id": category["id"], "name_translations": {"ru": "Борщ"}, "price": 40})).json()
    zone = (await client.post("/api/v1/reservations/admin/zones", headers=admin_headers,
                              json={"restaurant_slug": slug, "name": "Зал"})).json()["zone"]
    tables = {}
    for number in ("1", "2"):
        tables[number] = (await client.post("/api/v1/reservations/admin/tables", headers=admin_headers, json={
            "restaurant_slug": slug, "zone_id": zone["id"], "table_number": number, "min_capacity": 1, "max_capacity": 4})).json()["table"]["id"]
    return {"id": rest["id"], "slug": slug, "dish": dish["id"], "category": category["id"], "tables": tables, "uid": uid,
            "url": f"/api/v1/restaurants/{slug}", "guest": f"/api/v1/guest/{slug}", "office": f"/api/v1/backoffice/{slug}"}


async def order(client, venue, table="1", session=SESSION, quantity=1):
    return await client.post(f"{venue['url']}/service-requests", json={
        "table_number": table, "request_type": "order", "guest_session_id": session,
        "cart_items": [{"dish_id": venue["dish"], "quantity": quantity}]})


async def bill(client, venue, **params):
    return (await client.get(f"{venue['guest']}/table-bill", params={"table": "1", **params})).json()["order"]


@pytest.mark.asyncio
async def test_table_bill_is_shared_by_the_table_and_closed_to_others(client, venue):
    await order(client, venue, quantity=2)
    await order(client, venue, session="gs_" + "c" * 32)
    seen = await bill(client, venue, guest_session_id=SESSION)
    assert float(seen["total"]) == 132 and seen["items"][0]["quantity"] == 3
    assert await bill(client, venue, guest_session_id=STRANGER) is None
    assert await bill(client, venue) is None
    assert await bill(client, venue, token="0" * 32) is None
    sign = generate_table_signature(venue["id"], "1")
    assert float((await bill(client, venue, token=sign))["total"]) == 132


@pytest.mark.asyncio
async def test_guest_sees_what_was_ordered(client, venue):
    await order(client, venue, quantity=2)
    rows = (await client.get(f"{venue['url']}/guest-orders", params={"guest_session_id": SESSION})).json()
    assert rows[0]["items"] == [{"name": "Борщ", "quantity": 2}]


@pytest.mark.asyncio
async def test_feedback_needs_a_visit_and_is_kept_once(client, venue, admin_headers):
    send = lambda score: client.post(f"{venue['guest']}/feedback", json={"guest_session_id": SESSION, "score": score})
    assert (await send(5)).status_code == 409
    await order(client, venue)
    assert (await send(5)).status_code == 200 and (await send(2)).status_code == 200
    async with await new_session() as db:
        rows = (await db.execute(select(ServiceRequest).where(
            ServiceRequest.restaurant_id == venue["id"], ServiceRequest.request_type == "feedback"))).scalars().all()
    assert [(r.nps_score, r.status) for r in rows] == [(2, "COMPLETED")]


@pytest.mark.asyncio
async def test_guest_cancels_only_own_booking(client, venue):
    made = (await client.post("/api/v1/reservations", json={
        "restaurant_slug": venue["slug"], "reservation_date": TOMORROW, "start_time": "18:00", "guests_count": 2,
        "guest_name": "Анна", "guest_phone": "+992 90 000 11 22"})).json()
    assert made["reservation_status"] == "PENDING"
    key = {"booking_code": made["booking_code"].lower(), "guest_phone": "900001122"}
    assert (await client.post(f"{venue['guest']}/booking", json={**key, "guest_phone": "900001123"})).status_code == 404
    seen = (await client.post(f"{venue['guest']}/booking", json=key)).json()
    assert seen["can_cancel"] and "guest_name" not in seen
    assert (await client.post(f"{venue['guest']}/booking/cancel", json=key)).json()["status"] == "CANCELLED"
    assert (await client.post(f"{venue['guest']}/booking/cancel", json=key)).status_code == 409


async def host(client, venue, admin_headers, **data):
    return await client.post(f"/api/v1/reservations/admin?restaurant_slug={venue['slug']}", headers=admin_headers, json={
        "guest_name": "Борис", "guest_phone": "+992900003344", "guests_count": 2, "reservation_date": TOMORROW,
        "start_time": "19:10", **data})


@pytest.mark.asyncio
async def test_host_books_by_phone_without_double_booking(client, venue, admin_headers):
    first = await host(client, venue, admin_headers, table_id=venue["tables"]["1"], admin_notes="Торт в 20:00", guests_count=6)
    assert first.status_code == 200 and first.json()["status"] == "CONFIRMED"
    assert (await host(client, venue, admin_headers, table_id=venue["tables"]["1"], start_time="20:00")).status_code == 409
    second = (await host(client, venue, admin_headers, start_time="20:00")).json()
    assert second["table_number"] == "2"
    assert (await host(client, venue, admin_headers, start_time="20:30")).status_code == 409
    assert (await host(client, venue, admin_headers, guest_phone="")).status_code == 400
    assert (await client.post(f"/api/v1/reservations/admin?restaurant_slug={venue['slug']}", json={})).status_code in (401, 403)


@pytest.mark.asyncio
async def test_booking_moves_only_to_a_free_time(client, venue, admin_headers):
    one = (await host(client, venue, admin_headers, table_id=venue["tables"]["1"], start_time="18:00")).json()
    two = (await host(client, venue, admin_headers, table_id=venue["tables"]["1"], start_time="21:00")).json()
    change = lambda row, **data: client.patch(f"/api/v1/reservations/{row['id']}/status", headers=admin_headers, json=data)
    assert (await change(two, start_time="19:00")).status_code == 409
    assert (await change(two, start_time="19:30")).status_code == 200
    assert (await change(one, status="CANCELLED")).status_code == 200
    assert (await change(two, start_time="18:00")).status_code == 200
    # Пока бронь была отменена, её время заняли
    assert (await change(one, status="CONFIRMED")).status_code == 409


def test_serving_hours():
    assert in_hours(None, None, "03:00") and in_hours("08:00", "08:00", "03:00")
    assert in_hours("08:00", "12:00", "12:00") and not in_hours("08:00", "12:00", "12:01")
    assert in_hours("16:00", "03:00", "01:00") and not in_hours("16:00", "03:00", "10:00")


@pytest.mark.asyncio
async def test_closed_section_does_not_take_orders(client, venue, admin_headers):
    menu = (await client.get(f"{venue['url']}/full-menu")).json()["restaurant"]
    now = datetime.utcnow() + timedelta(minutes=menu["utc_offset_minutes"])
    start, end = ((now + timedelta(hours=h)).strftime("%H:%M") for h in (2, 4))
    await client.put(f"/api/v1/categories/{venue['category']}", headers=admin_headers,
                     json={"schedule_start": start, "schedule_end": end})
    answer = await order(client, venue)
    assert answer.status_code == 409 and start in answer.json()["detail"]


@pytest.mark.asyncio
async def test_switched_off_call_is_refused(client, venue, admin_headers):
    await client.put(venue["url"], headers=admin_headers, json={"call_types_enabled": ["waiter"]})
    call = lambda kind: client.post(f"{venue['url']}/service-requests", json={"table_number": "1", "request_type": kind})
    assert (await call("call_hookah")).status_code == 403
    assert (await call("request_bill_card")).status_code == 403
    assert (await call("call_waiter")).status_code == 200


@pytest.mark.asyncio
async def test_waiter_sees_only_own_shift_and_clocks_in(client, venue, admin_headers):
    logins = [f"w{i}_{venue['uid']}" for i in (1, 2)]
    for login in logins:
        await client.post("/api/v1/auth/staff", headers=admin_headers, json={
            "username": login, "password": "Waiter-pass-1", "role": "waiter", "restaurant_slug": venue["slug"],
            "permissions": ["resolve_requests"]})
    token = (await client.post("/api/v1/auth/login", json={"username": logins[0], "password": "Waiter-pass-1"})).json()["token"]
    period = {"date_from": date.today().replace(day=1).isoformat(), "date_to": date.today().isoformat()}
    mine = lambda: client.get(f"{venue['office']}/team/me", headers=bearer(token), params=period)
    assert (await mine()).status_code == 404
    for login in logins:
        await client.post(f"{venue['office']}/team/members", headers=admin_headers, json={"name": login, "login": login, "rate": 100})
    clock = lambda action: client.post(f"{venue['office']}/team/me/clock", headers=bearer(token), json={"action": action})
    assert (await clock("in")).status_code == 200
    seen = (await mine()).json()
    assert seen["name"] == logins[0] and seen["working_since"] and seen["pay"]["name"] == logins[0]
    assert (await clock("in")).status_code == 409 and (await clock("out")).status_code == 200
    assert (await client.get(f"{venue['office']}/team/payroll", headers=bearer(token), params=period)).status_code == 403
