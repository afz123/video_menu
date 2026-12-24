"""Конструктор отчётов: суммы сходятся с выручкой, недоступные показатели отклоняются, отчёты сохраняются."""
from decimal import Decimal

import pytest

from app.services.operations.report_builder import DIMENSIONS, METRICS, level_of, problem
from tests.test_backoffice import shop, staff  # noqa: F401
from tests.test_finance_insight import cooked
from tests.test_money_integrity import PERIOD

DATES = dict(p.split("=") for p in PERIOD.split("&"))


async def report(shop, dimensions, metrics):
    return await shop.post("/analytics/reports/run", {**DATES, "dimensions": dimensions, "metrics": metrics})


async def sold(shop, quantity=2, table=None):
    order = await shop.order(quantity=quantity, **({"table": table} if table else {}))
    await shop.pay(order, order["total"])
    return order


@pytest.mark.asyncio
async def test_every_breakdown_adds_up(shop):
    await cooked(shop)
    first, second = await sold(shop, 2), await sold(shop, 3)
    revenue = Decimal(str(first["total"])) + Decimal(str(second["total"]))
    for dimension, (_, level) in DIMENSIONS.items():
        metrics = [m for m, (_, _, levels) in METRICS.items() if level in levels]
        result = await report(shop, [dimension], metrics)
        at = {m: i for i, m in enumerate(metrics)}
        assert sum(Decimal(r["values"][at["revenue"]]) for r in result["rows"]) == Decimal(result["total"][at["revenue"]]), dimension
        assert result["total"][at["orders"]] == 2 and result["total"][at["quantity"]] == 5, dimension
        assert Decimal(result["total"][at["cost"]]) == 150 and result["total"][at["share"]] == 100, dimension
        if level == "order":
            assert Decimal(result["total"][at["revenue"]]) == revenue, dimension


@pytest.mark.asyncio
async def test_two_breakdowns_and_missing_recipe(shop):
    await shop.post("/pos/shifts/open", {"opening_cash": 0})
    await sold(shop, 2)
    result = await report(shop, ["dish", "weekday"], ["revenue", "cost", "profit"])
    assert result["dimensions"] == ["Блюдо", "День недели"] and len(result["rows"][0]["keys"]) == 2
    assert result["rows"][0]["values"][1:] == [None, None]      # техкарты нет: себестоимость не ноль, а неизвестна


@pytest.mark.asyncio
async def test_empty_period(shop):
    result = await report(shop, ["day"], ["revenue", "avg_check"])
    assert result["rows"] == [] and result["total"] is None


def test_what_cannot_be_built():
    assert level_of(["waiter", "dish"]) == "item"
    assert problem(["waiter"], ["tips"]) is None
    assert "Чаевые" in problem(["dish"], ["revenue", "tips"])
    assert problem(["dish", "dish"], ["revenue"]) and problem(["day"], []) and problem(["pin"], ["revenue"]) and problem(["day"], ["secret"])


@pytest.mark.asyncio
async def test_saved_reports_are_kept_per_restaurant(shop):
    body = {"name": "Официанты", "dimensions": ["waiter"], "metrics": ["revenue"]}
    first = await shop.post("/analytics/reports", body)
    again = await shop.post("/analytics/reports", {**body, "metrics": ["revenue", "tips"]})
    assert first["id"] == again["id"]
    listed = await shop.get("/analytics/reports")
    assert [(r["name"], r["metrics"]) for r in listed["saved"]] == [("Официанты", ["revenue", "tips"])]
    assert {d["id"] for d in listed["dimensions"]} == set(DIMENSIONS)
