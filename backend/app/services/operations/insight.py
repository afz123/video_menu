"""Глубокая аналитика: дни недели, посадка, источники, модификаторы, возвращаемость гостей, расход сырья."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dish import Dish
from app.models.operations import (
    BackofficeSettings, Ingredient, SalesOrder, SalesOrderItem, StockDocument, StockDocumentLine, StockMovement,
)
from app.models.reservation import DiningTable, TableZone
from app.models.restaurant import Restaurant
from app.services.operations.analytics import _closed_orders, percent, revenue_of
from app.services.operations.common import ZERO, business_date, money, period_bounds, qty, zone
from app.services.operations.orders import OFF_PREMISE, localized

WEEKDAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")
SOURCES = {"STAFF": "Официант или касса", "QR": "Гость с телефона", "DELIVERY": "Доставка", "PICKUP": "Самовывоз"}
LOST_GUEST_DAYS = 60
TREND_MONTHS = 6


def opening_minutes(restaurant: Restaurant) -> Optional[int]:
    """Сколько минут в день работает зал. None — часы работы не указаны в настройках."""
    hours = ((restaurant.theme_config or {}).get("contact_info") or {}).get("hours")
    found = re.findall(r"([01]?\d|2[0-3]):([0-5]\d)", hours or "")
    if len(found) != 2:
        return None
    opened, closed = (int(h) * 60 + int(m) for h, m in found)
    return closed - opened if closed > opened else closed - opened + 24 * 60


def weekdays(orders: list, cfg: BackofficeSettings, days: list[date]) -> list[dict]:
    """Средний понедельник, вторник и так далее. Делим на число таких дней в периоде, а не на дни с продажами."""
    rows = [[ZERO, 0, 0] for _ in WEEKDAYS]
    for o in orders:
        row = rows[business_date(cfg, o.closed_at).weekday()]
        row[0] += revenue_of(o); row[1] += 1; row[2] += o.guests_count
    count = [sum(d.weekday() == w for d in days) for w in range(7)]
    return [{"weekday": WEEKDAYS[w], "days": count[w], "revenue": money(r[0] / count[w]),
             "orders": round(r[1] / count[w], 1), "guests": round(r[2] / count[w], 1),
             "avg_check": money(r[0] / r[1]) if r[1] else ZERO} for w, r in enumerate(rows) if count[w]]


def sources(orders: list) -> list[dict]:
    rows: dict[str, list] = defaultdict(lambda: [ZERO, 0])
    for o in orders:
        rows[o.source][0] += revenue_of(o)
        rows[o.source][1] += 1
    total = sum((r[0] for r in rows.values()), ZERO)
    return sorted(({"source": SOURCES.get(s, s), "revenue": r[0], "orders": r[1], "avg_check": money(r[0] / r[1]),
                    "share": percent(r[0], total)} for s, r in rows.items()), key=lambda x: -x["revenue"])


async def seating(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, orders: list, days: int) -> dict:
    """
    Оборот столов и загрузка мест. RevPASH — выручка зала на одно место за час работы:
    показывает, зарабатывает ли зал, когда средний чек и число гостей тянут в разные стороны.
    """
    tables = (await db.execute(
        select(DiningTable.table_number, DiningTable.max_capacity, TableZone.name)
        .join(TableZone, TableZone.id == DiningTable.zone_id)
        .where(DiningTable.restaurant_id == restaurant.id, DiningTable.is_active.is_(True))
        .order_by(DiningTable.id))).all()
    seats, minutes_open = sum(t.max_capacity or 0 for t in tables), opening_minutes(restaurant)
    hall = [o for o in orders if o.source not in OFF_PREMISE]
    limit = minutes_open or 24 * 60
    tz, by_hour, by_table, guest_minutes, stayed = zone(cfg), defaultdict(float), defaultdict(lambda: [ZERO, 0, 0, 0.0]), 0.0, 0.0
    for o in hall:
        # Забытый на ночь счёт не должен «занимать» стол сутки
        length = min(max(0.0, (o.closed_at - o.opened_at).total_seconds() / 60), limit)
        stayed += length
        guest_minutes += length * o.guests_count
        row = by_table[o.table_number]
        row[0] += revenue_of(o); row[1] += 1; row[2] += o.guests_count; row[3] += length
        moment, left = o.opened_at.replace(tzinfo=timezone.utc).astimezone(tz), length
        while left > 0:
            part = min(left, 60 - moment.minute - moment.second / 60)
            by_hour[moment.hour] += part * o.guests_count
            left -= part
            moment += timedelta(minutes=part, seconds=0.001)
    revenue = sum((revenue_of(o) for o in hall), ZERO)
    known = {t.table_number: t for t in tables}
    rows = [{"table": n, "zone": known[n].name if n in known else None, "seats": known[n].max_capacity if n in known else None,
             "orders": r[1], "turnover": round(r[1] / days, 2), "guests": r[2], "revenue": r[0],
             "revenue_per_seat": money(r[0] / known[n].max_capacity) if n in known and known[n].max_capacity else None,
             "avg_minutes": round(r[3] / r[1])} for n, r in by_table.items()]
    rows += [{"table": t.table_number, "zone": t.name, "seats": t.max_capacity, "orders": 0, "turnover": 0, "guests": 0,
              "revenue": ZERO, "revenue_per_seat": ZERO, "avg_minutes": None} for t in tables if t.table_number not in by_table]
    capacity = seats * (minutes_open or 0) * days
    return {"tables": len(tables), "seats": seats, "hours": round(minutes_open / 60, 1) if minutes_open else None,
            "orders": len(hall), "revenue": revenue,
            "turnover": round(len(hall) / len(tables) / days, 2) if tables else None,
            "avg_minutes": round(stayed / len(hall)) if hall else None,
            "occupancy_percent": round(guest_minutes / capacity * 100, 1) if capacity else None,
            "revpash": money(revenue / (Decimal(capacity) / 60)) if capacity else None,
            "by_hour": [{"hour": h, "percent": round(by_hour[h] / (seats * 60 * days) * 100, 1)} for h in sorted(by_hour)] if seats else [],
            "by_table": sorted(rows, key=lambda x: -x["revenue"])}


async def modifiers(db: AsyncSession, restaurant: Restaurant, start: datetime, end: datetime) -> list[dict]:
    """Что добавляют к блюдам. В счёте хранятся только названия опций, поэтому сумма — по сегодняшней цене меню."""
    rows = (await db.execute(
        select(SalesOrderItem.dish_id, SalesOrderItem.quantity, SalesOrderItem.options)
        .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
        .where(SalesOrder.restaurant_id == restaurant.id, SalesOrder.status == "CLOSED", SalesOrderItem.status != "CANCELLED",
               SalesOrderItem.dish_id.isnot(None), SalesOrder.closed_at >= start, SalesOrder.closed_at < end))).all()
    sold, chosen = defaultdict(int), defaultdict(int)
    for dish_id, quantity, options in rows:
        sold[dish_id] += quantity
        for name in options or []:
            chosen[dish_id, name] += quantity
    dishes = {d.id: d for d in (await db.execute(select(Dish).where(Dish.id.in_({k[0] for k in chosen})))).scalars().all()}
    out = []
    for (dish_id, name), quantity in chosen.items():
        dish = dishes[dish_id]
        price = next((money(o.get("price") or 0) for g in dish.modifiers or [] if isinstance(g, dict)
                      for o in g.get("options") or [] if o.get("name") == name), None)
        out.append({"dish": localized(dish.name_translations, restaurant.default_locale), "option": name, "quantity": quantity,
                    "share": percent(Decimal(quantity), Decimal(sold[dish_id])), "price": price,
                    "revenue": money(price * quantity) if price is not None else None})
    return sorted(out, key=lambda x: (-(x["revenue"] or ZERO), -x["quantity"]))


async def retention(db: AsyncSession, rid: int, start: datetime, end: datetime) -> dict:
    """Возвращаемость гостей из базы: кто пришёл впервые, кто вернулся и кого давно не было."""
    visits: dict[int, list] = defaultdict(list)
    for guest_id, closed, total, tip in (await db.execute(
            select(SalesOrder.guest_id, SalesOrder.closed_at, SalesOrder.total, SalesOrder.tip_amount).where(
                SalesOrder.restaurant_id == rid, SalesOrder.status == "CLOSED", SalesOrder.guest_id.isnot(None),
                SalesOrder.closed_at < end).order_by(SalesOrder.closed_at))).all():
        visits[guest_id].append((closed, total - tip))
    new, back = [ZERO, 0, 0], [ZERO, 0, 0]
    for own in visits.values():
        inside = [v for v in own if v[0] >= start]
        if inside:
            group = back if own[0][0] < start else new
            group[0] += sum((v[1] for v in inside), ZERO); group[1] += 1; group[2] += len(inside)
    lost = sum(own[-1][0] < end - timedelta(days=LOST_GUEST_DAYS) for own in visits.values())
    active = new[1] + back[1]
    return {"guests": active, "new": new[1], "returning": back[1], "returning_percent": percent(Decimal(back[1]), Decimal(active)),
            "visits_per_guest": round((new[2] + back[2]) / active, 1) if active else None,
            "revenue_new": new[0], "revenue_returning": back[0], "lost": lost, "lost_days": LOST_GUEST_DAYS,
            "known": len(visits), "repeat_ever_percent": percent(Decimal(sum(len(v) > 1 for v in visits.values())), Decimal(len(visits)))}


async def consumption(db: AsyncSession, rid: int, start: datetime, end: datetime) -> list[dict]:
    """
    Сколько сырья ушло по техкартам и сколько на самом деле. Факт = продажи + списания + расхождение инвентаризации.
    Без инвентаризации за период факт неполный: об этом говорит counted.
    """
    kinds: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: [ZERO, ZERO]))
    for ingredient_id, kind, quantity, amount in (await db.execute(
            select(StockMovement.ingredient_id, StockMovement.kind, func.sum(StockMovement.quantity), func.sum(StockMovement.amount))
            .where(StockMovement.restaurant_id == rid, StockMovement.created_at >= start, StockMovement.created_at < end,
                   StockMovement.kind.in_(["SALE", "WASTE", "WRITEOFF", "INVENTORY"]))
            .group_by(StockMovement.ingredient_id, StockMovement.kind))).all():
        kinds[ingredient_id][kind] = [-Decimal(quantity), -money(amount)]
    counted = set((await db.execute(
        select(StockDocumentLine.ingredient_id).join(StockDocument, StockDocument.id == StockDocumentLine.document_id).where(
            StockDocument.restaurant_id == rid, StockDocument.doc_type == "INVENTORY", StockDocument.status == "POSTED",
            StockDocument.posted_at >= start, StockDocument.posted_at < end))).scalars().all())
    items = {i.id: i for i in (await db.execute(select(Ingredient).where(Ingredient.id.in_(set(kinds) | counted)))).scalars().all()}
    out = []
    for ingredient_id, k in kinds.items():
        plan, lost = k["SALE"][0], sum((k[x][0] for x in ("WASTE", "WRITEOFF", "INVENTORY")), ZERO)
        out.append({"ingredient_id": ingredient_id, "name": items[ingredient_id].name, "unit": items[ingredient_id].unit,
                    "planned": qty(plan), "written_off": qty(k["WASTE"][0] + k["WRITEOFF"][0]), "difference": qty(k["INVENTORY"][0]),
                    "actual": qty(plan + lost), "deviation_percent": percent(lost, plan) if plan > 0 else None,
                    "amount": sum((k[x][1] for x in ("WASTE", "WRITEOFF", "INVENTORY")), ZERO), "counted": ingredient_id in counted})
    # Продали и полностью вернули: по товару ничего не ушло, строка только мешала бы
    return sorted((x for x in out if x["planned"] or x["actual"] or x["amount"]), key=lambda x: -x["amount"])


async def loss_trend(db: AsyncSession, rid: int, cfg: BackofficeSettings, last: date) -> dict:
    """Потери по причинам за шесть месяцев: видно, что растёт, а что удалось сократить."""
    months = [last.replace(day=1)]
    while len(months) < TREND_MONTHS:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    start, end = period_bounds(cfg, months[0], last)
    rows: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for reason, moment, total in (await db.execute(select(StockDocument.reason, StockDocument.posted_at, StockDocument.total).where(
            StockDocument.restaurant_id == rid, StockDocument.doc_type == "WRITEOFF", StockDocument.status == "POSTED",
            StockDocument.posted_at >= start, StockDocument.posted_at < end))).all():
        rows[(reason or "Без причины").strip()][business_date(cfg, moment).replace(day=1)] += total
    titles = {"WASTE": "Готовое блюдо отменили или вернули", "INVENTORY": "Недостача при инвентаризации"}
    for kind, moment, amount in (await db.execute(select(StockMovement.kind, StockMovement.created_at, StockMovement.amount).where(
            StockMovement.restaurant_id == rid, StockMovement.kind.in_(titles),
            StockMovement.created_at >= start, StockMovement.created_at < end))).all():
        rows[titles[kind]][business_date(cfg, moment).replace(day=1)] -= amount
    out = [{"reason": reason, "amounts": [own[m] for m in months], "total": sum(own.values(), ZERO)} for reason, own in rows.items()]
    return {"months": [m.isoformat() for m in months], "rows": sorted(out, key=lambda x: -x["total"])}


async def deep_report(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, date_from: date, date_to: date) -> dict:
    start, end = period_bounds(cfg, date_from, date_to)
    # Ещё не наступившие дни занизили бы среднее
    last = max(date_from, min(date_to, business_date(cfg, datetime.utcnow())))
    days = [date_from + timedelta(days=i) for i in range((last - date_from).days + 1)]
    orders = await _closed_orders(db, restaurant.id, start, end)
    return {"currency": restaurant.currency, "days": len(days), "weekdays": weekdays(orders, cfg, days), "sources": sources(orders),
            "seating": await seating(db, restaurant, cfg, orders, len(days)),
            "modifiers": await modifiers(db, restaurant, start, end), "retention": await retention(db, restaurant.id, start, end),
            "consumption": await consumption(db, restaurant.id, start, end),
            "losses": await loss_trend(db, restaurant.id, cfg, last)}
