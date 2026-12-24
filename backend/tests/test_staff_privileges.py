"""Сотрудник не может получить права управляющего или владельца сети через пароли, роли и настройки."""
import uuid

import pytest
import pytest_asyncio

from app.core.security import create_admin_token, hash_password
from app.models.admin_user import AdminUser
from app.models.restaurant import Restaurant

LOGIN = "/api/v1/auth/login"
STAFF = "/api/v1/auth/staff"
CHANGE = "/api/v1/auth/change-password"


async def new_session():
    from app.core import database
    await database.init_engine()
    return database.AsyncSessionLocal()


class Venue:
    def __init__(self, client, rest, users):
        self.client, self.id, self.slug, self.users = client, rest.id, rest.slug, users
        self.url = f"/api/v1/restaurants/{rest.slug}"

    def token(self, role, *permissions):
        return {"Authorization": "Bearer " + create_admin_token(role, list(permissions), self.id, self.slug)}

    async def can_login(self, role, password=None):
        user = self.users[role]
        res = await self.client.post(LOGIN, json={"username": user["name"], "password": password or user["password"]})
        return res.status_code == 200


async def make_venue(client):
    async with await new_session() as db:
        rest = Restaurant(slug=f"priv-{uuid.uuid4().hex[:10]}", name="Права")
        db.add(rest)
        await db.flush()
        users = {}
        # Официант заведён раньше управляющего: «первый сотрудник ресторана» — это он
        for role in ("waiter", "manager"):
            password = uuid.uuid4().hex
            user = AdminUser(username=f"{role}-{uuid.uuid4().hex[:8]}", password_hash=hash_password(password),
                             role=role, permissions=["view_menu"], restaurant_id=rest.id, is_active=True)
            db.add(user)
            await db.flush()
            users[role] = {"id": user.id, "name": user.username, "password": password}
        rest.admin_password_hash = hash_password(users["manager"]["password"])
        await db.commit()
        return Venue(client, rest, users)


@pytest_asyncio.fixture
async def venue(client):
    return await make_venue(client)


@pytest.mark.asyncio
async def test_waiter_cannot_change_restaurant_settings_or_manager_password(venue, client):
    waiter = venue.token("waiter", "view_menu", "toggle_stop_list", "resolve_requests")
    before = (await client.get(venue.url)).json()
    for url, body in ((venue.url, {"admin_password": "Hijack-123"}), (venue.url, {"service_charge_percent": 0}),
                      (venue.url + "/theme", {}), (venue.url + "/ui-config", {})):
        assert (await client.put(url, json=body, headers=waiter)).status_code == 403, url
    assert (await client.post(venue.url + "/test-telegram", headers=waiter)).status_code == 403
    assert (await client.post("/api/v1/restaurants", headers=waiter, json={
        "name": "x", "slug": f"x-{uuid.uuid4().hex[:8]}", "admin_password": "Hijack-123"})).status_code == 403
    assert (await client.get(venue.url)).json() == before
    assert await venue.can_login("manager")


@pytest.mark.asyncio
async def test_staff_cannot_reset_passwords_of_any_restaurant(venue, client):
    other = await make_venue(client)
    for role in ("waiter", "chef", "hostess"):
        for target in (venue, other):
            res = await client.post(CHANGE, headers=venue.token(role, "view_menu"), json={
                "current_password": "x", "new_password": "Hijack-123", "restaurant_slug": target.slug})
            assert res.status_code == 403, (role, target.slug)
    assert await venue.can_login("manager") and await other.can_login("manager")


@pytest.mark.asyncio
async def test_nobody_in_restaurant_can_grant_network_owner_role(venue, client):
    for headers in (venue.token("manager", "*"), venue.token("hostess", "manage_staff")):
        created = await client.post(STAFF, headers=headers, json={
            "username": f"boss-{uuid.uuid4().hex[:8]}", "password": "Hijack-123", "role": "superadmin",
            "permissions": ["*"], "restaurant_slug": venue.slug})
        assert created.status_code == 403
        url = f"{STAFF}/{venue.users['waiter']['id']}"
        assert (await client.put(url, headers=headers, json={"role": "superadmin"})).status_code == 403


@pytest.mark.asyncio
async def test_staff_permission_does_not_reach_manager_or_unowned_rights(venue, client):
    hostess = venue.token("hostess", "manage_staff", "view_menu", "manage_reservations")
    boss, waiter = (f"{STAFF}/{venue.users[r]['id']}" for r in ("manager", "waiter"))
    assert (await client.put(boss, headers=hostess, json={"password": "Hijack-123"})).status_code == 403
    assert (await client.delete(boss, headers=hostess)).status_code == 403
    for change in ({"role": "manager"}, {"permissions": ["*"]}, {"permissions": ["edit_dish"]}):
        assert (await client.put(waiter, headers=hostess, json=change)).status_code == 403, change
    assert await venue.can_login("manager")
    # Обычная работа с персоналом сохраняется
    assert (await client.put(waiter, headers=hostess, json={"password": "New-pass-1"})).status_code == 200
    assert (await client.put(waiter, headers=hostess, json={"permissions": ["view_menu", "manage_reservations"]})).status_code == 200
    created = await client.post(STAFF, headers=hostess, json={
        "username": f"w-{uuid.uuid4().hex[:8]}", "password": "Pass-1234", "role": "waiter",
        "permissions": ["view_menu"], "restaurant_slug": venue.slug})
    assert created.status_code == 200


@pytest.mark.asyncio
async def test_login_without_username_never_promotes_waiter(venue, client):
    res = await client.post(LOGIN, json={"password": venue.users["waiter"]["password"], "slug": venue.slug})
    assert res.status_code == 401
    res = await client.post(LOGIN, json={"password": venue.users["manager"]["password"], "slug": venue.slug})
    assert res.status_code == 200 and res.json()["role"] == "manager"


@pytest.mark.asyncio
async def test_manager_password_change_touches_only_manager(venue, client):
    manager = venue.token("manager", "*")
    assert (await client.put(venue.url, json={"service_charge_percent": 5}, headers=manager)).status_code == 200
    res = await client.post(CHANGE, headers=manager, json={
        "current_password": venue.users["manager"]["password"], "new_password": "Fresh-pass-1"})
    assert res.status_code == 200
    assert await venue.can_login("manager", "Fresh-pass-1") and not await venue.can_login("manager")
    assert await venue.can_login("waiter")

    assert (await client.put(venue.url, json={"admin_password": "Fresh-pass-2"}, headers=manager)).status_code == 200
    assert await venue.can_login("waiter")
    async with await new_session() as db:
        venue.users["manager"]["name"] = (await db.get(AdminUser, venue.users["manager"]["id"])).username
    assert await venue.can_login("manager", "Fresh-pass-2")
