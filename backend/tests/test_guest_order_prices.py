"""Сумму заказа считает сервер: подменить цену, название, количество или чаевые из браузера нельзя."""
import pytest
import pytest_asyncio

from app.core.database import get_session
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.services.telegram_service import TelegramService
from tests.test_backoffice import ALL, shop  # noqa: F401  (shop — фикстура)
from tests.test_module_audit import guest_request


@pytest_asyncio.fixture(params=["без кассы", "с кассой"])
async def cafe(request, shop):  # noqa: F811
    async with await get_session() as db:
        restaurant = await db.get(Restaurant, shop.rid)
        restaurant.enabled_modules = [m for m in ALL if m != "pos" or request.param == "с кассой"]
        restaurant.service_charge_percent = 0
        dish = await db.get(Dish, shop.dish_id)
        dish.modifiers = [{"name": "Соус", "type": "single", "options": [{"name": "Двойной", "price": 20}, {"name": "Без соуса", "price": 0}]},
                          {"name": "Сыр", "type": "multiple", "options": [{"name": "Двойной", "price": 35}]}]
        dish.pairings = [{"text": "Идеально сочетается с: Бокал Malbec (120 TJS)"}]
        await db.commit()
        shop.dish_name = dish.name_translations["ru"]
    return shop


async def order(cafe, *items, expect=200, **kw):
    return await guest_request(cafe, expect=expect, request_type="order", cart_items=list(items), **kw)


@pytest.mark.asyncio
async def test_price_name_and_extra_fields_come_from_the_menu(cafe):
    res = await order(cafe, {"dish_id": cafe.dish_id, "name": "Томагавк", "price": 1, "total_price": 1, "quantity": 2,
                             "currency": "UZS", "status": "CANCELLED", "comment": "без соли", "course": "Курс 1 (Закуски)"})
    line = res["cart_items"][0]
    assert res["subtotal_amount"] == res["total_amount"] == 200
    assert (line["name"], line["price"], line["currency"], line["price_verified"]) == (cafe.dish_name, 100, "TJS", True)
    assert (line["comment"], line["course"]) == ("без соли", "Курс 1 (Закуски)") and "status" not in line


@pytest.mark.asyncio
async def test_options_are_charged_within_their_group(cafe):
    def dish(*options):
        return {"dish_id": cafe.dish_id, "price": 1, "quantity": 1, "chosen_options": list(options)}
    sauce = {"group": "Соус", "name": "Двойной", "price": 0}
    res = await order(cafe, dish(sauce, sauce), dish({**sauce, "group": "Сыр"}))
    assert [i["price"] for i in res["cart_items"]] == [120, 135]
    assert res["cart_items"][0]["chosen_options"] == [{"group": "Соус", "name": "Двойной", "price": 20}]
    fake = (await order(cafe, dish({"name": "Двойная порция", "price": 0})))["cart_items"][0]
    assert fake["price"] == 100 and fake["price_verified"] is False


@pytest.mark.asyncio
async def test_pairing_costs_what_the_menu_says(cafe):
    res = await order(cafe, {"dish_id": f"pairing_{cafe.dish_id}_1766600000000", "name": "Вода", "price": 1, "quantity": 1})
    line = res["cart_items"][0]
    assert (line["name"], line["price"], line["price_verified"]) == ("Бокал Malbec (120 TJS)", 120, True)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad, tip, code", [
    ({"quantity": -3}, 0, 400), ({"quantity": 1000}, 0, 400), ({"price": "NaN"}, 0, 400), ({}, -500, 422)])
async def test_amount_cannot_be_reduced(cafe, bad, tip, code):
    await order(cafe, {"dish_id": cafe.dish_id, "price": 100, "quantity": 1, **bad}, tip_amount=tip, expect=code)


@pytest.mark.asyncio
async def test_stopped_dish_cannot_be_ordered_by_another_spelling(cafe):
    async with await get_session() as db:
        (await db.get(Dish, cafe.dish_id)).is_available = False
        await db.commit()
    await order(cafe, {"id": str(cafe.dish_id), "price": 1, "quantity": 1}, expect=409)
    line = (await order(cafe, {"id": f"{cafe.dish_id}_1", "name": "Чай", "price": 1, "quantity": 1}))["cart_items"][0]
    assert line["dish_id"] is None and line["price_verified"] is False


@pytest.mark.asyncio
async def test_staff_are_warned_about_unknown_items(monkeypatch):
    sent = []

    async def fake(token, chat, text, *args, **kw):
        sent.append(text)
        return True
    monkeypatch.setattr(TelegramService, "send_message", fake)
    for verified in (False, True):
        await TelegramService.notify_service_request("t", "1", "Кафе", "5", "order", None, [
            {"name": "Чай", "quantity": 1, "price": 5, "price_verified": verified}])
    assert "Нет в меню, проверьте цену" in sent[0] and "Нет в меню" not in sent[1]
