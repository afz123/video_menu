"""Аналитика: показатели, P&L, движение денег, инжиниринг меню, план закупок и подсказки."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.licensing import ModuleAccess, module_enabled
from app.models.dish import Dish
from app.models.operations import (
    BackofficeSettings, CashShift, FinanceAccount, FinanceCategory, FinanceTransaction, Ingredient,
    OrderPayment, PayrollEntry, PurchaseOrder, PurchaseOrderLine, SalesOrder, SalesOrderItem, StockBalance,
    StockDocument, StockDocumentLine, StockMovement, Supplier, SupplierPrice,
)
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services.operations.common import ZERO, business_date, get_settings, iso, local_hour, money, period_bounds, qty
from app.services.operations import team
from app.services.operations.orders import localized
from app.services.operations.stock import RecipeBook, SaleWarehouses, current_costs, recipe_cost

CONSUMPTION_WINDOW_DAYS = 14


def percent(part: Decimal, whole: Decimal) -> Optional[float]:
    return round(float(part / whole * 100), 1) if whole else None


PNL_KINDS = ("opex", "payroll", "tax", "other_income", "cash_diff", "bank_fee")


def revenue_of(order) -> Decimal:
    """Выручка без чаевых: они принадлежат персоналу."""
    return order.total - order.tip_amount


def comparison_shift(days: int) -> int:
    """На сколько дней назад сравнивать: короткий период — с теми же днями прошлой недели, иначе пятница спорит с четвергом."""
    return days if days >= 7 else 7


async def _closed_orders(db: AsyncSession, rid: int, start: datetime, end: datetime):
    return (await db.execute(
        select(SalesOrder.id, SalesOrder.closed_at, SalesOrder.opened_at, SalesOrder.total, SalesOrder.tip_amount,
               SalesOrder.guests_count, SalesOrder.waiter, SalesOrder.discount_amount, SalesOrder.service_amount,
               SalesOrder.cost_total, SalesOrder.source, SalesOrder.delivery_fee, SalesOrder.bonus_amount,
               SalesOrder.table_number, SalesOrder.guest_id)
        .where(SalesOrder.restaurant_id == rid, SalesOrder.status == "CLOSED",
               SalesOrder.closed_at >= start, SalesOrder.closed_at < end))).all()


async def _movement_sums(db: AsyncSession, rid: int, start: datetime, end: datetime) -> dict[str, Decimal]:
    rows = (await db.execute(
        select(StockMovement.kind, func.sum(StockMovement.amount))
        .where(StockMovement.restaurant_id == rid, StockMovement.created_at >= start, StockMovement.created_at < end)
        .group_by(StockMovement.kind))).all()
    return {kind: money(total) for kind, total in rows}


async def _dish_sales(db: AsyncSession, rid: int, start: datetime, end: datetime) -> list[dict]:
    """Продажи по блюдам. Скидка счёта распределяется на позиции пропорционально."""
    net = SalesOrderItem.unit_price * SalesOrderItem.quantity * (100 - SalesOrder.discount_percent) / 100
    rows = (await db.execute(
        select(SalesOrderItem.dish_id, func.max(SalesOrderItem.name), func.max(SalesOrderItem.category_name),
               func.sum(SalesOrderItem.quantity), func.sum(net),
               func.sum(SalesOrderItem.unit_cost * SalesOrderItem.quantity),
               func.count(SalesOrderItem.id), func.count(SalesOrderItem.unit_cost))
        .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
        .where(SalesOrder.restaurant_id == rid, SalesOrder.status == "CLOSED", SalesOrderItem.status != "CANCELLED",
               SalesOrder.closed_at >= start, SalesOrder.closed_at < end)
        .group_by(SalesOrderItem.dish_id))).all()
    out = []
    for dish_id, name, category, sold, revenue, cost, lines, costed in rows:
        complete = costed == lines   # себестоимость известна по всем продажам
        revenue, cost = money(revenue), money(cost or 0)
        out.append({
            "dish_id": dish_id, "name": name if dish_id else "Позиции не из меню", "category": category or "Без раздела",
            "quantity": int(sold), "revenue": revenue, "cost": cost if complete else None,
            "profit": revenue - cost if complete else None,
            "food_cost_percent": percent(cost, revenue) if complete else None,
        })
    return sorted(out, key=lambda r: r["revenue"], reverse=True)


def _classify(dishes: list[dict]) -> None:
    """ABC по выручке (80/95) и матрица меню «популярность × маржа с порции»."""
    total = sum((d["revenue"] for d in dishes), ZERO)
    running = ZERO
    for d in dishes:
        share_before = running / total if total else ZERO
        d["abc"] = "A" if share_before < Decimal("0.8") else "B" if share_before < Decimal("0.95") else "C"
        running += d["revenue"]
    rated = [d for d in dishes if d["dish_id"] and d["profit"] is not None]
    for d in dishes:
        d["menu_class"] = None
    if len(rated) < 2:
        return
    sold = sum(d["quantity"] for d in rated)
    popular_from = Decimal("0.7") * sold / len(rated)          # правило 70 % Касаваны — Смита
    margin_avg = sum((d["profit"] for d in rated), ZERO) / sold
    for d in rated:
        popular, profitable = d["quantity"] >= popular_from, d["profit"] / d["quantity"] >= margin_avg
        d["menu_class"] = ("star" if profitable else "workhorse") if popular else ("puzzle" if profitable else "dog")


async def _kitchen(db: AsyncSession, rid: int, start: datetime, end: datetime) -> list[dict]:
    rows = (await db.execute(
        select(SalesOrderItem.station, SalesOrderItem.created_at, SalesOrderItem.ready_at, SalesOrderItem.cook_minutes)
        .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
        .where(SalesOrder.restaurant_id == rid, SalesOrderItem.ready_at.isnot(None),
               SalesOrderItem.status != "CANCELLED",
               SalesOrderItem.created_at >= start, SalesOrderItem.created_at < end))).all()
    groups: dict[Optional[str], list] = defaultdict(list)
    for station, created, ready, norm in rows:
        minutes = (ready - created).total_seconds() / 60
        groups[station].append((minutes, norm is not None and minutes > norm))
    return [{"station": s, "items": len(v), "avg_minutes": round(sum(m for m, _ in v) / len(v), 1),
             "late_items": sum(late for _, late in v), "late_percent": round(sum(late for _, late in v) / len(v) * 100, 1)}
            for s, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))]


async def supplier_balances(db: AsyncSession, rid: int) -> dict[int, dict]:
    """Долг = поступления − возвраты − оплаты. Просрочка считается по принципу «сначала старые накладные»."""
    suppliers = (await db.execute(select(Supplier).where(Supplier.restaurant_id == rid))).scalars().all()
    docs = (await db.execute(
        select(StockDocument.supplier_id, StockDocument.doc_type, StockDocument.total, StockDocument.posted_at)
        .where(StockDocument.restaurant_id == rid, StockDocument.status == "POSTED",
               StockDocument.supplier_id.isnot(None),
               StockDocument.doc_type.in_(["RECEIPT", "SUPPLIER_RETURN"]))
        .order_by(StockDocument.posted_at))).all()
    paid = dict((await db.execute(
        select(FinanceTransaction.supplier_id, func.sum(FinanceTransaction.amount))
        .where(FinanceTransaction.restaurant_id == rid, FinanceTransaction.supplier_id.isnot(None))
        .group_by(FinanceTransaction.supplier_id))).all())
    now = datetime.utcnow()
    out = {}
    for s in suppliers:
        own = [d for d in docs if d.supplier_id == s.id]
        received = sum((d.total for d in own if d.doc_type == "RECEIPT"), ZERO)
        returned = sum((d.total for d in own if d.doc_type == "SUPPLIER_RETURN"), ZERO)
        payments = -money(paid.get(s.id) or 0)
        due = sum((d.total for d in own if d.doc_type == "RECEIPT"
                   and d.posted_at + timedelta(days=s.payment_terms_days) < now), ZERO)
        out[s.id] = {"name": s.name, "received": received, "returned": returned, "paid": payments,
                     "debt": received - returned - payments, "overdue": max(ZERO, due - returned - payments)}
    return out


async def price_changes(db: AsyncSession, rid: int, start: datetime) -> list[dict]:
    """Последняя закупочная цена против предыдущей накладной того же товара."""
    rows = (await db.execute(
        select(StockDocumentLine.ingredient_id, StockDocumentLine.price, StockDocument.posted_at, Supplier.name)
        .join(StockDocument, StockDocument.id == StockDocumentLine.document_id)
        .outerjoin(Supplier, Supplier.id == StockDocument.supplier_id)
        .where(StockDocument.restaurant_id == rid, StockDocument.doc_type == "RECEIPT",
               StockDocument.status == "POSTED", StockDocumentLine.price > 0)
        .order_by(StockDocument.posted_at, StockDocumentLine.id))).all()
    history = defaultdict(list)
    for ingredient_id, price, posted, supplier in rows:
        history[ingredient_id].append((price, posted, supplier))
    names = dict((await db.execute(select(Ingredient.id, Ingredient.name).where(Ingredient.restaurant_id == rid))).all())
    out = []
    for ingredient_id, items in history.items():
        if len(items) > 1 and items[-1][1] >= start and items[-1][0] != items[-2][0]:
            old, new = items[-2][0], items[-1][0]
            out.append({"ingredient_id": ingredient_id, "name": names[ingredient_id], "old_price": old, "new_price": new,
                        "change_percent": round(float((new - old) / old * 100), 1), "supplier": items[-1][2]})
    return sorted(out, key=lambda r: -r["change_percent"])


async def purchase_plan(db: AsyncSession, rid: int, cfg: BackofficeSettings) -> list[dict]:
    """
    Сколько закупить: расход в день × (срок поставки + дни запаса) или минимальный остаток, что больше,
    минус остаток на всех складах и минус уже заказанное.
    """
    since = datetime.utcnow() - timedelta(days=CONSUMPTION_WINDOW_DAYS)
    ingredients = (await db.execute(select(Ingredient).where(
        Ingredient.restaurant_id == rid, Ingredient.is_active.is_(True), Ingredient.kind == "raw")
        .order_by(Ingredient.name))).scalars().all()
    suppliers = {s.id: s for s in (await db.execute(select(Supplier).where(Supplier.restaurant_id == rid))).scalars().all()}
    stock = dict((await db.execute(select(StockBalance.ingredient_id, func.sum(StockBalance.quantity))
                                   .where(StockBalance.restaurant_id == rid).group_by(StockBalance.ingredient_id))).all())
    used = {i: (total, first) for i, total, first in (await db.execute(
        select(StockMovement.ingredient_id, func.sum(StockMovement.quantity), func.min(StockMovement.created_at))
        .where(StockMovement.restaurant_id == rid, StockMovement.created_at >= since,
               StockMovement.kind.in_(["SALE", "WASTE", "WRITEOFF", "PRODUCTION"]))
        .group_by(StockMovement.ingredient_id))).all()}
    ordered = dict((await db.execute(
        select(PurchaseOrderLine.ingredient_id, func.sum(PurchaseOrderLine.quantity - PurchaseOrderLine.received_quantity))
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
        .where(PurchaseOrder.restaurant_id == rid, PurchaseOrder.status.in_(["SENT", "PARTIAL"]),
               PurchaseOrderLine.quantity > PurchaseOrderLine.received_quantity)
        .group_by(PurchaseOrderLine.ingredient_id))).all())
    costs = await current_costs(db, rid)
    offers: dict[int, list] = defaultdict(list)
    for p in (await db.execute(select(SupplierPrice).where(
            SupplierPrice.restaurant_id == rid, SupplierPrice.price > 0).order_by(SupplierPrice.price))).scalars().all():
        if suppliers[p.supplier_id].is_active:
            offers[p.ingredient_id].append(p)
    out = []
    for item in ingredients:
        have = Decimal(stock.get(item.id) or 0)
        total, first = used.get(item.id, (ZERO, None))
        # Для нового ресторана делим на фактическое число дней с расходом, а не на всё окно
        days = max(1, min(CONSUMPTION_WINDOW_DAYS, (datetime.utcnow() - first).days + 1)) if first else 1
        daily = max(ZERO, -Decimal(total or 0) / days)
        # Основной поставщик выбран человеком. Не выбран — берём самого дешёвого из прайсов
        best = offers[item.id][0] if offers[item.id] else None
        supplier = suppliers.get(item.default_supplier_id) or (suppliers[best.supplier_id] if best else None)
        offer = next((p for p in offers[item.id] if supplier and p.supplier_id == supplier.id), None)
        horizon = cfg.purchase_cover_days + (supplier.lead_time_days if supplier else 1)
        need = max(daily * horizon, item.min_stock) - have - Decimal(ordered.get(item.id) or 0)
        if need <= 0:
            continue
        price = offer.price if offer else costs.get(item.id, ZERO)
        if offer:
            need = max(need, offer.min_quantity)
        cheaper = None
        if best and offer and best.price < offer.price:
            cheaper = {"supplier_id": best.supplier_id, "supplier": suppliers[best.supplier_id].name, "price": best.price,
                       "saving": money(need * (offer.price - best.price))}
        out.append({"ingredient_id": item.id, "name": item.name, "unit": item.unit, "stock": have,
                    "daily_usage": qty(daily), "days_left": round(float(have / daily), 1) if daily else None,
                    "suggested": qty(need), "price": price, "amount": money(need * price),
                    "supplier_id": supplier.id if supplier else None, "supplier": supplier.name if supplier else None,
                    "cheaper": cheaper})
    return sorted(out, key=lambda r: (r["days_left"] is None, r["days_left"] or 0))


async def accrued_payroll(db: AsyncSession, rid: int, start: datetime, end: datetime) -> Optional[tuple[Decimal, Decimal]]:
    """
    Сколько зарплаты сотрудники заработали за период и какая её часть — процент с продаж.
    None — модуль «Персонал» выключен или сотрудников нет.
    """
    restaurant = await db.get(Restaurant, rid)
    if restaurant is None or not module_enabled(restaurant, ModuleAccess.STAFF):
        return None
    cfg = await get_settings(db, rid)
    first = business_date(cfg, start)
    # Оклад за дни, которые ещё не наступили, не заработан
    last = min(business_date(cfg, end - timedelta(seconds=1)), business_date(cfg, datetime.utcnow()))
    if last < first:
        return ZERO, ZERO
    rows = await team.payroll(db, rid, cfg, first, last)
    return (sum((r["accrued"] for r in rows), ZERO), sum((r["percent"] for r in rows), ZERO)) if rows else None


def break_even(revenue: Decimal, variable: Decimal, fixed: Decimal) -> Optional[Decimal]:
    """Выручка, при которой прибыль равна нулю. None — считать не из чего или с каждой продажи теряете."""
    if revenue <= 0 or fixed <= 0 or variable >= revenue:
        return None
    return money(fixed / (1 - variable / revenue))


async def profit_and_loss(db: AsyncSession, rid: int, start: datetime, end: datetime) -> dict:
    """
    Управленческий P&L: себестоимость по списанию сырья, зарплата по начислению, прочие расходы — по дате операции.
    Выплаты из раздела «Персонал» в расход не идут: они гасят уже начисленное.
    """
    orders = await _closed_orders(db, rid, start, end)
    moves = await _movement_sums(db, rid, start, end)
    revenue = sum((revenue_of(o) for o in orders), ZERO)
    cogs = -moves.get("SALE", ZERO)
    losses = -(moves.get("WRITEOFF", ZERO) + moves.get("WASTE", ZERO) + moves.get("INVENTORY", ZERO))
    labour = await accrued_payroll(db, rid, start, end)
    service, delivery = sum((o.service_amount for o in orders), ZERO), sum((o.delivery_fee for o in orders), ZERO)
    dishes = revenue - service - delivery
    paid_out = [] if labour is None else [FinanceTransaction.id.notin_(select(PayrollEntry.transaction_id).where(
        PayrollEntry.restaurant_id == rid, PayrollEntry.kind == "PAYMENT", PayrollEntry.transaction_id.isnot(None)))]
    rows = (await db.execute(
        select(FinanceCategory.kind, FinanceCategory.name, FinanceCategory.id, FinanceCategory.is_variable,
               func.sum(FinanceTransaction.amount))
        .join(FinanceTransaction, FinanceTransaction.category_id == FinanceCategory.id)
        .where(FinanceTransaction.restaurant_id == rid, FinanceTransaction.occurred_at >= start,
               FinanceTransaction.occurred_at < end, FinanceCategory.kind.in_(PNL_KINDS), *paid_out)
        .group_by(FinanceCategory.kind, FinanceCategory.name, FinanceCategory.id, FinanceCategory.is_variable)
        .order_by(FinanceCategory.kind, FinanceCategory.name))).all()
    lines = [{"kind": k, "name": n, "category_id": i, "is_variable": v or k == "bank_fee", "amount": money(a)}
             for k, n, i, v, a in rows if money(a)]
    accrued, from_sales = labour or (ZERO, ZERO)
    if accrued:
        lines.insert(0, {"kind": "payroll", "name": "Зарплата, начислено", "category_id": None, "is_variable": False,
                         "amount": -money(accrued)})
    gross = revenue - cogs - losses
    net = gross + sum((line["amount"] for line in lines), ZERO)
    payroll = -sum((line["amount"] for line in lines if line["kind"] == "payroll"), ZERO)
    prime = cogs + losses + payroll
    # Прочие доходы и расхождения кассы от продаж не зависят и в постоянные расходы не входят
    costs = [line for line in lines if line["kind"] in ("opex", "payroll", "tax", "bank_fee")]
    variable = cogs + losses + from_sales - sum((x["amount"] for x in costs if x["is_variable"]), ZERO)
    fixed = -sum((x["amount"] for x in costs if not x["is_variable"]), ZERO) - from_sales
    return {"revenue": revenue, "cogs": cogs, "losses": losses, "gross_profit": gross, "lines": lines,
            "revenue_parts": {"dishes": dishes, "service": service, "delivery": delivery},
            "net_profit": net, "food_cost_percent": percent(cogs, dishes), "net_margin_percent": percent(net, revenue),
            "payroll": payroll, "labour_percent": percent(payroll, revenue),
            "prime_cost": prime, "prime_cost_percent": percent(prime, revenue),
            "variable_costs": variable, "fixed_costs": fixed, "break_even": break_even(revenue, variable, fixed)}


async def account_balances(db: AsyncSession, rid: int) -> list[dict]:
    moved = dict((await db.execute(
        select(FinanceTransaction.account_id, func.sum(FinanceTransaction.amount))
        .where(FinanceTransaction.restaurant_id == rid).group_by(FinanceTransaction.account_id))).all())
    accounts = (await db.execute(select(FinanceAccount).where(FinanceAccount.restaurant_id == rid)
                                 .order_by(FinanceAccount.id))).scalars().all()
    return [{"id": a.id, "name": a.name, "kind": a.kind, "is_active": a.is_active,
             "opening_balance": a.opening_balance,
             "balance": money(a.opening_balance + money(moved.get(a.id) or 0))} for a in accounts]


async def cash_flow(db: AsyncSession, rid: int, start: datetime, end: datetime) -> list[dict]:
    rows = (await db.execute(
        select(FinanceCategory.kind, FinanceCategory.name, func.sum(FinanceTransaction.amount))
        .join(FinanceTransaction, FinanceTransaction.category_id == FinanceCategory.id)
        .where(FinanceTransaction.restaurant_id == rid, FinanceTransaction.occurred_at >= start,
               FinanceTransaction.occurred_at < end, FinanceCategory.kind != "transfer")
        .group_by(FinanceCategory.kind, FinanceCategory.name))).all()
    return sorted(({"kind": k, "name": n, "amount": money(a)} for k, n, a in rows), key=lambda r: -r["amount"])


async def recipe_overview(db: AsyncSession, restaurant: Restaurant) -> list[dict]:
    """Плановая себестоимость каждого блюда меню по текущим ценам склада."""
    book = await RecipeBook.load(db, restaurant.id)
    costs = await current_costs(db, restaurant.id)
    dishes = (await db.execute(select(Dish).where(Dish.restaurant_id == restaurant.id)
                               .order_by(Dish.category_id, Dish.display_order, Dish.id))).scalars().all()
    cfg = await get_settings(db, restaurant.id)
    share = Decimal(cfg.target_food_cost_percent) / 100
    out = []
    for dish in dishes:
        need = book.dish_consumption(dish.id, 1)
        cost = recipe_cost(need, costs) if need else None
        price = money(dish.price)
        out.append({"dish_id": dish.id, "name": localized(dish.name_translations, restaurant.default_locale),
                    "category_id": dish.category_id, "price": price, "has_recipe": bool(need),
                    "cost": money(cost) if cost is not None else None,
                    "margin": price - money(cost) if cost is not None else None,
                    "food_cost_percent": percent(money(cost), price) if cost is not None else None,
                    "target_price": money(cost / share) if cost is not None else None,   # цена, при которой фудкост равен цели
                    "missing_costs": [book.ingredients[i].name for i in need if not costs.get(i)],
                    "is_available": dish.is_available})
    return out


def revenue_parts(orders: list, dishes: list[dict]) -> list[dict]:
    """Почему сумма разделов меню не равна выручке: сбор, доставка, бонусы и округление по копейке."""
    sold = sum((d["revenue"] for d in dishes), ZERO)
    parts = [("Блюда со скидками", sold), ("Сервисный сбор", sum((o.service_amount for o in orders), ZERO)),
             ("Доставка", sum((o.delivery_fee for o in orders), ZERO)),
             ("Оплачено бонусами", -sum((o.bonus_amount for o in orders), ZERO))]
    rest = sum((revenue_of(o) for o in orders), ZERO) - sum((v for _, v in parts), ZERO)
    return [{"name": n, "amount": v} for n, v in [*parts, ("Округление", rest)] if v]


async def dashboard(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings,
                    date_from: date, date_to: date) -> dict:
    rid = restaurant.id
    start, end = period_bounds(cfg, date_from, date_to)
    length = (date_to - date_from).days + 1
    shift = timedelta(days=comparison_shift(length))
    prev_start, prev_end = period_bounds(cfg, date_from - shift, date_to - shift)

    orders = await _closed_orders(db, rid, start, end)
    prev = await _closed_orders(db, rid, prev_start, prev_end)
    pnl = await profit_and_loss(db, rid, start, end)
    dishes = await _dish_sales(db, rid, start, end)
    _classify(dishes)

    def totals(rows) -> dict:
        revenue = sum((revenue_of(o) for o in rows), ZERO)
        guests = sum(o.guests_count for o in rows)
        return {"revenue": revenue, "orders": len(rows), "guests": guests,
                "avg_check": money(revenue / len(rows)) if rows else ZERO,
                "revenue_per_guest": money(revenue / guests) if guests else ZERO,
                "tips": sum((o.tip_amount for o in rows), ZERO),
                "discounts": sum((o.discount_amount for o in rows), ZERO),
                "avg_table_minutes": round(sum((o.closed_at - o.opened_at).total_seconds() for o in rows) / 60 / len(rows))
                if rows else None}

    now_totals, prev_totals = totals(orders), totals(prev)
    by_day = {date_from + timedelta(days=i): [ZERO, 0, ZERO] for i in range(length)}
    by_hour: dict[int, list] = defaultdict(lambda: [ZERO, 0])
    by_waiter: dict[str, list] = defaultdict(lambda: [ZERO, 0, ZERO])
    for o in orders:
        value = revenue_of(o)
        day = by_day[business_date(cfg, o.closed_at)]
        day[0] += value; day[1] += 1; day[2] += o.cost_total
        hour = by_hour[local_hour(cfg, o.opened_at)]
        hour[0] += value; hour[1] += 1
        w = by_waiter[o.waiter or "Не указан"]
        w[0] += value; w[1] += 1; w[2] += o.tip_amount

    categories: dict[str, list] = defaultdict(lambda: [ZERO, 0])
    for d in dishes:
        categories[d["category"]][0] += d["revenue"]
        categories[d["category"]][1] += d["quantity"]

    methods = (await db.execute(
        select(OrderPayment.method_name, func.sum(OrderPayment.amount))
        .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
        .where(SalesOrder.restaurant_id == rid, OrderPayment.created_at >= start, OrderPayment.created_at < end)
        .group_by(OrderPayment.method_name))).all()

    cancelled = (await db.execute(
        select(SalesOrderItem.name, SalesOrderItem.quantity, SalesOrderItem.unit_price, SalesOrderItem.cancel_reason,
               SalesOrderItem.cancelled_by, SalesOrder.id, SalesOrderItem.created_at)
        .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
        .where(SalesOrder.restaurant_id == rid, SalesOrderItem.status == "CANCELLED",
               SalesOrderItem.created_at >= start, SalesOrderItem.created_at < end)
        .order_by(SalesOrderItem.id.desc()))).all()
    cancelled_sum = sum((c.unit_price * c.quantity for c in cancelled), ZERO)

    result = {
        "period": {"from": date_from.isoformat(), "to": date_to.isoformat(), "days": length},
        "currency": restaurant.currency, "totals": now_totals, "previous": prev_totals, "pnl": pnl,
        "by_day": [{"date": d.isoformat(), "revenue": v[0], "orders": v[1], "cost": v[2]} for d, v in by_day.items()],
        "by_hour": [{"hour": h, "revenue": by_hour[h][0], "orders": by_hour[h][1]} for h in sorted(by_hour)],
        "by_waiter": sorted(({"waiter": w, "revenue": v[0], "orders": v[1], "avg_check": money(v[0] / v[1]), "tips": v[2]}
                             for w, v in by_waiter.items()), key=lambda r: -r["revenue"]),
        "by_category": sorted(({"category": c, "revenue": v[0], "quantity": v[1]} for c, v in categories.items()),
                              key=lambda r: -r["revenue"]),
        "revenue_parts": revenue_parts(orders, dishes),
        "payments": [{"method": m, "amount": money(a)} for m, a in methods],
        "dishes": dishes, "kitchen": await _kitchen(db, rid, start, end),
        "cancellations": {"count": len(cancelled), "amount": cancelled_sum,
                          "items": [{"order_id": c.id, "name": c.name, "quantity": c.quantity,
                                     "amount": c.unit_price * c.quantity, "reason": c.cancel_reason,
                                     "user": c.cancelled_by, "created_at": iso(c.created_at)} for c in cancelled[:50]]},
    }
    result["insights"] = await _insights(db, restaurant, cfg, result, start, end)
    return result


async def _insights(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, report: dict,
                    start: datetime, end: datetime) -> list[dict]:
    """Подсказки по правилам. Каждая опирается на цифру из учёта и называет действие."""
    rid, cur = restaurant.id, restaurant.currency or ""
    out: list[dict] = []

    def add(severity: str, area: str, title: str, action: str, impact: Optional[Decimal] = None, items: list = ()):
        out.append({"severity": severity, "area": area, "title": title, "action": action, "impact": impact, "items": [r["name"] for r in items]})

    def names(rows: list, key: str = "name", limit: int = 3) -> str:
        shown = ", ".join(str(r[key]) for r in rows[:limit])
        return shown + (f" и ещё {len(rows) - limit}" if len(rows) > limit else "")

    totals, previous = report["totals"], report["previous"]
    unfinished = report["period"]["days"] < 7 and end > datetime.utcnow()   # день не кончился: «упала» было бы ложной тревогой
    if previous["revenue"]:
        change = percent(totals["revenue"] - previous["revenue"], previous["revenue"])
        if abs(change) >= 10 and not (unfinished and change < 0):
            orders_change = percent(Decimal(totals["orders"] - previous["orders"]), Decimal(previous["orders"]))
            check_change = percent(totals["avg_check"] - previous["avg_check"], previous["avg_check"])
            cause = "числа чеков" if abs(orders_change) >= abs(check_change) else "среднего чека"
            add("good" if change > 0 else "critical", "Продажи",
                f"Выручка {'выросла' if change > 0 else 'упала'} на {abs(change)}% к прошлому периоду",
                f"Главная причина — изменение {cause}: чеки {orders_change:+}%, средний чек {check_change:+}%",
                totals["revenue"] - previous["revenue"])

    target = Decimal(cfg.target_food_cost_percent)
    pnl = report["pnl"]
    if pnl["food_cost_percent"] is not None and pnl["cogs"] and Decimal(str(pnl["food_cost_percent"])) > target:
        add("critical", "Себестоимость", f"Фудкост {pnl['food_cost_percent']}% при цели {target.normalize():f}%",
            "Проверьте блюда с высоким фудкостом, граммовки и последние закупочные цены",
            pnl["cogs"] - money(pnl["revenue"] * target / 100))
    labour_target = Decimal(cfg.target_labour_percent)
    # Зарплату, записанную одной суммой раз в месяц, с неделей выручки сравнивать нельзя
    accrued = any(x["kind"] == "payroll" and x["category_id"] is None for x in pnl["lines"])
    if report["period"]["days"] >= (7 if accrued else 28) and pnl["labour_percent"] and Decimal(str(pnl["labour_percent"])) > labour_target:
        add("warning", "Персонал", f"Зарплата — {pnl['labour_percent']}% выручки при цели {labour_target.normalize():f}%",
            "Сверьте график с часами, когда приходят гости: они видны в разделе «Зал и гости»",
            pnl["payroll"] - money(pnl["revenue"] * labour_target / 100))
    costly = [d for d in report["dishes"] if d["food_cost_percent"] is not None
              and Decimal(str(d["food_cost_percent"])) > target]
    if costly:
        excess = sum((d["cost"] - money(d["revenue"] * target / 100) for d in costly), ZERO)
        add("warning", "Меню", f"Дорогие в производстве блюда: {names(costly)}",
            "Поднимите цену, уменьшите граммовку или замените сырьё", excess)
    unknown = [d for d in report["dishes"] if d["dish_id"] and d["cost"] is None]
    if unknown:
        add("warning", "Техкарты", f"Проданы блюда без полной техкарты: {names(unknown)}",
            "Заполните техкарты: пока их нет, прибыль завышена, а склад не списывается",
            sum((d["revenue"] for d in unknown), ZERO))
    dogs = [d for d in report["dishes"] if d["menu_class"] == "dog"]
    if dogs:
        add("info", "Меню", f"Слабые позиции: {names(dogs)}", "Мало заказывают и мало зарабатываете: кандидаты на вывод из меню")
    puzzles = [d for d in report["dishes"] if d["menu_class"] == "puzzle"]
    if puzzles:
        add("info", "Меню", f"Выгодные, но незаметные: {names(puzzles)}",
            "Поднимите их выше в видеоленте и добавьте в рекомендации")
    unverified = next((d for d in report["dishes"] if d["dish_id"] is None), None)
    if unverified:
        add("warning", "Контроль", "Есть продажи позиций, которых нет в меню",
            "Заведите их блюдами, чтобы цену проверял сервер", unverified["revenue"])

    balances = (await db.execute(select(StockBalance.ingredient_id, func.min(StockBalance.quantity)).where(
        StockBalance.warehouse_id.in_((await SaleWarehouses.load(db, rid)).ids)).group_by(StockBalance.ingredient_id))).all()
    ingredients = {i.id: i for i in (await db.execute(select(Ingredient).where(
        Ingredient.restaurant_id == rid, Ingredient.is_active.is_(True)))).scalars().all()}
    negative = [{"name": ingredients[i].name} for i, least in balances if i in ingredients and least < 0]
    if negative:
        add("critical", "Склад", f"Отрицательный остаток: {names(negative)}",
            "Проведите недостающие накладные или инвентаризацию: себестоимость сейчас неточная", items=negative)
    plan = await purchase_plan(db, rid, cfg)
    urgent = [p for p in plan if (p["days_left"] is not None and p["days_left"] < 2) or p["stock"] <= 0]
    if urgent:
        add("critical", "Закупки", f"Закончится за 2 дня или уже закончилось: {names(urgent)}",
            "Создайте заявки из плана закупок", sum((p["amount"] for p in urgent), ZERO), urgent)
    grown = [p for p in await price_changes(db, rid, start)
             if p["change_percent"] >= float(cfg.price_growth_alert_percent)]
    if grown:
        shown = [{"name": f"{p['name']} +{p['change_percent']}%"} for p in grown]
        add("warning", "Закупки", f"Выросли закупочные цены: {names(shown)}",
            "Запросите цены у других поставщиков или пересчитайте меню")
    overdue = [s for s in (await supplier_balances(db, rid)).values() if s["overdue"] > 0]
    if overdue:
        add("critical", "Финансы", f"Просрочена оплата поставщикам: {names(overdue)}",
            "Погасите долг или согласуйте отсрочку", sum((s["overdue"] for s in overdue), ZERO), overdue)

    late = sum(k["late_items"] for k in report["kitchen"])
    cooked = sum(k["items"] for k in report["kitchen"])
    if cooked and late / cooked >= 0.15:
        stations = {s.get("code"): s.get("name") for s in cfg.kitchen_stations or []}
        worst = max(report["kitchen"], key=lambda k: k["late_items"])
        add("warning", "Кухня", f"{round(late / cooked * 100)}% блюд готовятся дольше норматива",
            f"Больше всего задержек: {stations.get(worst['station'], 'цех не указан')}, в среднем {worst['avg_minutes']} мин")
    cancelled = report["cancellations"]
    turnover = totals["revenue"] + cancelled["amount"]
    share = percent(cancelled["amount"], turnover)
    if share is not None and share >= float(cfg.cancel_alert_percent):
        add("warning", "Контроль", f"Отмены позиций — {share}% оборота", "Проверьте причины и сотрудников в списке отмен",
            cancelled["amount"])
    shortage = (await db.execute(select(func.sum(CashShift.difference)).where(
        CashShift.restaurant_id == rid, CashShift.closed_at >= start, CashShift.closed_at < end,
        CashShift.difference < 0))).scalar()
    if shortage:
        add("critical", "Касса", "Недостача наличных при закрытии смен", "Сверьте смены и ответственных кассиров", -money(shortage))
    if pnl["losses"] > 0 and pnl["revenue"] and pnl["losses"] / pnl["revenue"] >= Decimal("0.02"):
        add("warning", "Склад", f"Потери сырья — {percent(pnl['losses'], pnl['revenue'])}% выручки",
            "Разберите акты списания и результаты инвентаризации", pnl["losses"])
    votes, low = (await db.execute(
        select(func.count(ServiceRequest.id), func.count(ServiceRequest.id).filter(ServiceRequest.nps_score <= 3))
        .where(ServiceRequest.restaurant_id == rid, ServiceRequest.nps_score.isnot(None),
               ServiceRequest.created_at >= start, ServiceRequest.created_at < end))).one()
    if votes >= 5 and low / votes >= 0.2:
        add("warning", "Сервис", f"{low} из {votes} гостей поставили 3 звезды или ниже", "Прочитайте комментарии во вкладке вызовов")

    rank = {"critical": 0, "warning": 1, "good": 2, "info": 3}
    return sorted(out, key=lambda i: (rank[i["severity"]], -(i["impact"] or ZERO)))
