"""Конструктор отчётов: владелец сам выбирает одну-две разбивки и показатели, сервер считает таблицу за период."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import BackofficeSettings, SalesOrder, SalesOrderItem
from app.models.reservation import DiningTable, TableZone
from app.models.restaurant import Restaurant
from app.services.operations.analytics import _closed_orders, percent, revenue_of
from app.services.operations.common import ZERO, business_date, local_hour, money, period_bounds
from app.services.operations.insight import SOURCES, WEEKDAYS

MAX_ROWS = 3000
MONTHS = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")

# Разбивки по блюду считаются по позициям счёта: гость, чаевые и сбор относятся ко всему счёту и на блюдо не делятся
DIMENSIONS = {
    "day": ("День", "order"), "weekday": ("День недели", "order"), "month": ("Месяц", "order"), "hour": ("Час оплаты", "order"),
    "waiter": ("Официант", "order"), "table": ("Стол", "order"), "zone": ("Зал", "order"), "source": ("Откуда заказ", "order"),
    "dish": ("Блюдо", "item"), "category": ("Раздел меню", "item"), "station": ("Цех", "item"),
}
METRICS = {
    "revenue": ("Выручка", "money", ("order", "item")), "orders": ("Счетов", "number", ("order", "item")),
    "quantity": ("Продано порций", "number", ("order", "item")), "avg_check": ("Средний чек", "money", ("order",)),
    "guests": ("Гостей", "number", ("order",)), "per_guest": ("Выручка на гостя", "money", ("order",)),
    "cost": ("Себестоимость", "money", ("order", "item")), "profit": ("Выручка минус сырьё", "money", ("order", "item")),
    "food_cost": ("Фудкост", "percent", ("order", "item")), "discounts": ("Скидки", "money", ("order", "item")),
    "tips": ("Чаевые", "money", ("order",)), "service": ("Сервисный сбор", "money", ("order",)),
    "minutes": ("Минут за столом", "number", ("order",)), "share": ("Доля выручки", "percent", ("order", "item")),
}


def fields() -> dict:
    return {"dimensions": [{"id": k, "label": label, "level": level} for k, (label, level) in DIMENSIONS.items()],
            "metrics": [{"id": k, "label": label, "kind": kind, "levels": levels} for k, (label, kind, levels) in METRICS.items()]}


def level_of(dimensions: list[str]) -> str:
    return "item" if any(DIMENSIONS[d][1] == "item" for d in dimensions) else "order"


def problem(dimensions: list[str], metrics: list[str]) -> Optional[str]:
    """Почему такой отчёт построить нельзя. None — можно."""
    if not 1 <= len(dimensions) <= 2 or len(set(dimensions)) != len(dimensions) or any(d not in DIMENSIONS for d in dimensions):
        return "Выберите одну или две разные разбивки"
    if not metrics or len(set(metrics)) != len(metrics) or any(m not in METRICS for m in metrics):
        return "Выберите хотя бы один показатель"
    level = level_of(dimensions)
    wrong = [METRICS[m][0] for m in metrics if level not in METRICS[m][2]]
    return f"По блюдам не считается: {', '.join(wrong)}" if wrong else None


class Totals:
    """Копилка одной строки отчёта."""

    def __init__(self) -> None:
        self.orders: set[int] = set()
        self.revenue = self.food = self.cost = self.discounts = self.tips = self.service = ZERO
        self.quantity = self.guests = 0
        self.minutes = 0.0
        self.costed = True

    def add_order(self, o: Any, quantity: int, costed: bool) -> None:
        self.orders.add(o.id)
        self.revenue += revenue_of(o)
        self.food += revenue_of(o) - o.service_amount - o.delivery_fee + o.bonus_amount
        self.cost += o.cost_total
        self.discounts += o.discount_amount
        self.tips += o.tip_amount
        self.service += o.service_amount
        self.guests += o.guests_count
        self.minutes += max(0.0, (o.closed_at - o.opened_at).total_seconds() / 60)
        self.quantity += quantity
        self.costed &= costed

    def add_item(self, i: Any) -> None:
        full = i.unit_price * i.quantity
        net = full * (100 - i.discount_percent) / 100
        self.orders.add(i.order_id)
        self.revenue += net
        self.food += net
        self.discounts += full - net
        self.quantity += i.quantity
        self.cost += (i.unit_cost or ZERO) * i.quantity
        self.costed &= i.unit_cost is not None

    def value(self, metric: str, whole: Decimal) -> Any:
        count = len(self.orders)
        return {
            "revenue": lambda: money(self.revenue), "orders": lambda: count, "quantity": lambda: self.quantity, "guests": lambda: self.guests,
            "avg_check": lambda: money(self.revenue / count) if count else None,
            "per_guest": lambda: money(self.revenue / self.guests) if self.guests else None,
            # Часть блюд без техкарты: сумма была бы занижена, а прибыль завышена
            "cost": lambda: money(self.cost) if self.costed else None,
            "profit": lambda: money(self.revenue - self.cost) if self.costed else None,
            "food_cost": lambda: percent(self.cost, self.food) if self.costed else None,
            "discounts": lambda: money(self.discounts), "tips": lambda: money(self.tips), "service": lambda: money(self.service),
            "minutes": lambda: round(self.minutes / count) if count else None, "share": lambda: percent(self.revenue, whole),
        }[metric]()


def order_keys(cfg: BackofficeSettings, zones: dict[str, str]) -> dict[str, Callable[[Any], tuple]]:
    """Для каждой разбивки — (порядок сортировки, подпись)."""
    def month(day: date) -> tuple:
        return day.year * 12 + day.month, f"{MONTHS[day.month - 1]} {day.year}"
    return {
        "day": lambda o: (business_date(cfg, o.closed_at).toordinal(), f"{business_date(cfg, o.closed_at):%d.%m.%Y}"),
        "weekday": lambda o: (business_date(cfg, o.closed_at).weekday(), WEEKDAYS[business_date(cfg, o.closed_at).weekday()]),
        "month": lambda o: month(business_date(cfg, o.closed_at)),
        "hour": lambda o: (local_hour(cfg, o.closed_at), f"{local_hour(cfg, o.closed_at):02d}:00"),
        "waiter": lambda o: (0, o.waiter or "Не указан"), "table": lambda o: (0, o.table_number),
        "zone": lambda o: (0, zones.get(o.table_number, "Без зала")), "source": lambda o: (0, SOURCES.get(o.source, o.source)),
    }


async def build(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, date_from: date, date_to: date,
                dimensions: list[str], metrics: list[str]) -> dict:
    rid, (start, end) = restaurant.id, period_bounds(cfg, date_from, date_to)
    orders = await _closed_orders(db, rid, start, end)
    items = (await db.execute(
        select(SalesOrderItem.order_id, SalesOrderItem.dish_id, SalesOrderItem.name, SalesOrderItem.category_name, SalesOrderItem.station,
               SalesOrderItem.quantity, SalesOrderItem.unit_price, SalesOrderItem.unit_cost, SalesOrder.discount_percent)
        .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
        .where(SalesOrder.restaurant_id == rid, SalesOrder.status == "CLOSED", SalesOrderItem.status != "CANCELLED",
               SalesOrder.closed_at >= start, SalesOrder.closed_at < end).order_by(SalesOrderItem.id))).all()
    zones = dict((await db.execute(select(DiningTable.table_number, TableZone.name).join(
        TableZone, TableZone.id == DiningTable.zone_id).where(DiningTable.restaurant_id == rid))).all())
    of_order = order_keys(cfg, zones)
    stations = {s["code"]: s["name"] for s in cfg.kitchen_stations or []}
    names = {i.dish_id: i.name for i in items if i.dish_id}      # блюдо переименовали — подпись последняя
    of_item = {
        "dish": lambda i: (i.dish_id or 0, names[i.dish_id] if i.dish_id else "Позиции не из меню"),
        "category": lambda i: (0, i.category_name or "Без раздела"),
        "station": lambda i: (0, stations.get(i.station) or "Цех не указан"),
    }

    rows: dict[tuple, Totals] = defaultdict(Totals)
    total = Totals()
    if level_of(dimensions) == "item":
        by_id = {o.id: o for o in orders}
        for i in items:
            o = by_id.get(i.order_id)
            if o is None:
                continue
            rows[tuple(of_item[d](i) if d in of_item else of_order[d](o) for d in dimensions)].add_item(i)
            total.add_item(i)
    else:
        portions, costed = defaultdict(int), defaultdict(lambda: True)
        for i in items:
            portions[i.order_id] += i.quantity
            costed[i.order_id] &= i.unit_cost is not None
        for o in orders:
            rows[tuple(of_order[d](o) for d in dimensions)].add_order(o, portions[o.id], costed[o.id])
            total.add_order(o, portions[o.id], costed[o.id])

    # Время идёт по порядку, остальное — от большей выручки. Вторая разбивка сортируется внутри первой
    first: dict[tuple, Decimal] = defaultdict(lambda: ZERO)
    for key, row in rows.items():
        first[key[0]] += row.revenue
    timely = [d in ("day", "weekday", "month", "hour") for d in dimensions]

    def place(entry: tuple) -> tuple:
        key, row = entry
        head = (key[0][0], ZERO) if timely[0] else (0, -first[key[0]])
        return (*head, key[0], *((key[1][0], ZERO) if timely[-1] else (0, -row.revenue)), key[-1]) if len(key) == 2 else (*head, key[0])

    ordered = sorted(rows.items(), key=place)
    return {
        "currency": restaurant.currency, "dimensions": [DIMENSIONS[d][0] for d in dimensions],
        "metrics": [{"id": m, "label": METRICS[m][0], "kind": METRICS[m][1]} for m in metrics],
        "rows": [{"keys": [label for _, label in key], "values": [row.value(m, total.revenue) for m in metrics]} for key, row in ordered[:MAX_ROWS]],
        "total": [total.value(m, total.revenue) for m in metrics] if rows else None, "row_count": len(ordered)}
