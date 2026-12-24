from datetime import datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import update

from app.api.v1.restaurants import waiter_call_cooldown_seconds
from app.core.database import get_session
from app.models.service_request import ServiceRequest

BASE = "/api/v1/restaurants/asr-royale"


@pytest.mark.parametrize("pacing, expected", [
    (None, 45),
    ({}, 45),
    ({"cooldown_seconds": 120}, 120),
    ({"cooldown_seconds": "90"}, 90),
    ({"cooldown_seconds": None}, 45),
    ({"cooldown_seconds": "abc"}, 45),
    ({"cooldown_seconds": -5}, 45),
    ({"cooldown_seconds": 10 ** 9}, 3600),
    ({"cooldown_seconds": 120, "enable_waiter_call_cooldown": False}, 0),
])
def test_cooldown_value(pacing, expected):
    assert waiter_call_cooldown_seconds({"kitchen_pacing": pacing}) == expected


@pytest_asyncio.fixture
async def set_pacing(client, admin_headers):
    """Меняет kitchen_pacing через админский API и возвращает прежний конфиг после теста."""
    original = (await client.get(f"{BASE}/full-menu")).json()["restaurant"]["ui_config"]

    async def save(config):
        res = await client.put(f"{BASE}/ui-config", json=config, headers=admin_headers)
        assert res.status_code == 200

    async def apply(**pacing):
        await save({**original, "kitchen_pacing": {**original.get("kitchen_pacing", {}), **pacing}})

    yield apply
    await save(original)


async def _call(client, table):
    res = await client.post(f"{BASE}/service-requests", json={"table_number": table, "request_type": "call_waiter"})
    return res.status_code


async def _age_calls(table, seconds):
    async with (await get_session()) as db:
        await db.execute(
            update(ServiceRequest)
            .where(ServiceRequest.table_number == table)
            .values(created_at=datetime.utcnow() - timedelta(seconds=seconds))
        )
        await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("cooldown, age, expected", [
    (120, 60, 429),  # дольше прежних 45 секунд
    (120, 130, 200),
    (10, 20, 200),   # короче прежних 45 секунд
])
async def test_server_uses_configured_cooldown(client, set_pacing, cooldown, age, expected):
    await set_pacing(enable_waiter_call_cooldown=True, cooldown_seconds=cooldown)
    table = f"CD-{uuid4().hex[:8]}"
    assert await _call(client, table) == 200
    await _age_calls(table, age)
    assert await _call(client, table) == expected


@pytest.mark.asyncio
async def test_disabled_cooldown_allows_repeat_call(client, set_pacing):
    await set_pacing(enable_waiter_call_cooldown=False)
    table = f"CD-{uuid4().hex[:8]}"
    assert await _call(client, table) == 200
    assert await _call(client, table) == 200
