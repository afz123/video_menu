import pytest

from app.core.config import settings
from app.core.security import create_admin_token, generate_table_signature

BASE = "/api/v1/restaurants/asr-royale"


def _auth(restaurant_id):
    token = create_admin_token(role="manager", restaurant_id=restaurant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/table-signature?table=5", "/table-signatures?count=3"])
async def test_signatures_only_for_own_admin(client, path):
    assert (await client.get(BASE + path)).status_code == 401
    assert (await client.get(BASE + path, headers=_auth(999999))).status_code == 403

    restaurant_id = (await client.get(f"{BASE}/full-menu")).json()["restaurant"]["id"]
    assert (await client.get(BASE + path, headers=_auth(restaurant_id))).status_code == 200


@pytest.mark.asyncio
async def test_public_menu_does_not_leak_signature(client):
    res = await client.get(f"{BASE}/full-menu?table=5")
    restaurant = res.json()["restaurant"]
    assert restaurant["table_number"] == "5"
    assert generate_table_signature(restaurant["id"], "5") not in res.text


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id", [None, "kiosk_internal_fake"])
async def test_enforced_signature_cannot_be_bypassed(client, monkeypatch, session_id):
    monkeypatch.setattr(settings, "ENFORCE_TABLE_SIGNATURE", True)
    res = await client.post(f"{BASE}/service-requests", json={
        "table_number": "5", "request_type": "call_waiter", "guest_session_id": session_id
    })
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_batch_signs_named_tables(client, admin_headers):
    res = await client.get(f"{BASE}/table-signatures", params={"tables": "VIP-1,Терраса-2"}, headers=admin_headers)
    assert [item["table_number"] for item in res.json()] == ["VIP-1", "Терраса-2"]
