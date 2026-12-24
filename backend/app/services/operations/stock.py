"""Склад: проведение документов, средневзвешенная себестоимость, списание по техкартам."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dish import Dish
from app.models.operations import (
    DishProduction, Ingredient, PurchaseOrder, RecipeLine, SalesOrder, SalesOrderItem, StockBalance, StockDocument,
    StockDocumentLine, StockMovement, SupplierPrice, Warehouse,
)
from app.services.operations.common import ZERO, business_date, get_settings, lock_operations, money, noon, qty

DOC_TYPES = {
    "RECEIPT": "Приходная накладная",
    "SUPPLIER_RETURN": "Возврат поставщику",
    "WRITEOFF": "Акт списания",
    "TRANSFER": "Перемещение",
    "INVENTORY": "Инвентаризация",
    "PRODUCTION": "Акт приготовления",
}


class RecipeBook:
    """Все техкарты ресторана в памяти: разворачивает блюдо до сырья и считает себестоимость."""

    def __init__(self, ingredients: dict[int, Ingredient], lines: Iterable[RecipeLine]):
        self.ingredients = ingredients
        self.by_dish: dict[int, list[RecipeLine]] = defaultdict(list)
        self.by_semi: dict[int, list[RecipeLine]] = defaultdict(list)
        for line in lines:
            (self.by_dish[line.dish_id] if line.dish_id else self.by_semi[line.semi_id]).append(line)

    @classmethod
    async def load(cls, db: AsyncSession, restaurant_id: int) -> "RecipeBook":
        ingredients = (await db.execute(
            select(Ingredient).where(Ingredient.restaurant_id == restaurant_id))).scalars().all()
        lines = (await db.execute(
            select(RecipeLine).where(RecipeLine.restaurant_id == restaurant_id))).scalars().all()
        return cls({i.id: i for i in ingredients}, lines)

    def _expand(self, ingredient_id: int, amount: Decimal, out: dict[int, Decimal], path: tuple[int, ...],
                force: bool = False) -> None:
        if ingredient_id in path:
            name = self.ingredients[ingredient_id].name
            raise HTTPException(status_code=409, detail=f"Техкарта «{name}» содержит сама себя")
        item = self.ingredients.get(ingredient_id)
        lines = self.by_semi.get(ingredient_id)
        if item is not None and item.kind == "semi" and lines and (item.auto_expand or force):
            factor = amount / (item.recipe_yield or Decimal(1))
            for line in lines:
                self._expand(line.ingredient_id, line.quantity * factor, out, path + (ingredient_id,))
        else:
            out[ingredient_id] += amount

    def dish_consumption(self, dish_id: Optional[int], portions: int, options: Iterable[str] = ()) -> dict[int, Decimal]:
        chosen = set(options)
        out: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for line in self.by_dish.get(dish_id, []):
            if line.modifier_option is None or line.modifier_option in chosen:
                self._expand(line.ingredient_id, line.quantity * portions, out, ())
        return dict(out)

    def semi_consumption(self, semi_id: int, amount: Decimal) -> dict[int, Decimal]:
        out: dict[int, Decimal] = defaultdict(lambda: ZERO)
        self._expand(semi_id, amount, out, (), force=True)
        return dict(out)


async def default_warehouse(db: AsyncSession, restaurant_id: int) -> Warehouse:
    await get_settings(db, restaurant_id)
    return (await db.execute(
        select(Warehouse).where(Warehouse.restaurant_id == restaurant_id, Warehouse.is_active.is_(True))
        .order_by(Warehouse.is_default.desc(), Warehouse.id)
    )).scalars().first()


class SaleWarehouses:
    """С какого склада списывать продажу: у бара и кухни могут быть свои. Цех без склада берёт с основного."""

    def __init__(self, default_id: int, by_station: dict[str, int]):
        self.default_id, self.by_station = default_id, by_station

    @classmethod
    async def load(cls, db: AsyncSession, restaurant_id: int) -> "SaleWarehouses":
        default = await default_warehouse(db, restaurant_id)
        cfg = await get_settings(db, restaurant_id)
        active = set((await db.execute(select(Warehouse.id).where(
            Warehouse.restaurant_id == restaurant_id, Warehouse.is_active.is_(True)))).scalars().all())
        return cls(default.id, {s["code"]: s["warehouse_id"] for s in cfg.kitchen_stations or []
                                if s.get("code") and s.get("warehouse_id") in active})

    def of(self, station: Optional[str]) -> int:
        return self.by_station.get(station, self.default_id)

    @property
    def ids(self) -> set[int]:
        return {self.default_id, *self.by_station.values()}


async def load_balances(db: AsyncSession, warehouse_id: int) -> dict[int, StockBalance]:
    rows = (await db.execute(
        select(StockBalance).where(StockBalance.warehouse_id == warehouse_id))).scalars().all()
    return {b.ingredient_id: b for b in rows}


async def current_costs(db: AsyncSession, restaurant_id: int) -> dict[int, Decimal]:
    """Себестоимость единицы: средневзвешенная по складам, где товар есть; иначе последняя известная."""
    rows = (await db.execute(
        select(StockBalance).where(StockBalance.restaurant_id == restaurant_id))).scalars().all()
    amount, quantity, last = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO), {}
    for row in rows:
        if row.quantity > 0:
            amount[row.ingredient_id] += row.quantity * row.avg_cost
            quantity[row.ingredient_id] += row.quantity
        if row.avg_cost > 0:
            last[row.ingredient_id] = row.avg_cost
    return {i: (amount[i] / quantity[i]) if quantity.get(i) else last[i] for i in set(quantity) | set(last)}


def recipe_cost(consumption: dict[int, Decimal], costs: dict[int, Decimal]) -> Decimal:
    return sum((q * costs.get(i, ZERO) for i, q in consumption.items()), ZERO)


class Ledger:
    """Проводит движения по складам в рамках одной транзакции. Блокировка берётся вызывающим."""

    def __init__(self, db: AsyncSession, restaurant_id: int):
        self.db = db
        self.restaurant_id = restaurant_id
        self._cache: dict[int, dict[int, StockBalance]] = {}

    async def balance(self, warehouse_id: int, ingredient_id: int) -> StockBalance:
        if warehouse_id not in self._cache:
            self._cache[warehouse_id] = await load_balances(self.db, warehouse_id)
        rows = self._cache[warehouse_id]
        if ingredient_id not in rows:
            rows[ingredient_id] = StockBalance(
                restaurant_id=self.restaurant_id, warehouse_id=warehouse_id,
                ingredient_id=ingredient_id, quantity=ZERO, avg_cost=ZERO)
            self.db.add(rows[ingredient_id])
        return rows[ingredient_id]

    async def move(self, warehouse_id: int, ingredient_id: int, quantity: Decimal, kind: str,
                   unit_cost: Optional[Decimal] = None, document_id: Optional[int] = None,
                   order_id: Optional[int] = None, moment: Optional[datetime] = None) -> Decimal:
        """
        quantity > 0 — приход, пересчитывает среднюю цену; < 0 — расход по средней.
        Уход в минус разрешён: продажу нельзя остановить из-за непроведённой накладной.
        """
        quantity = qty(quantity)
        row = await self.balance(warehouse_id, ingredient_id)
        cost = qty(row.avg_cost if unit_cost is None else unit_cost)
        if quantity > 0 and cost > 0:
            if row.quantity > 0:
                row.avg_cost = qty((row.quantity * row.avg_cost + quantity * cost) / (row.quantity + quantity))
            else:
                row.avg_cost = cost
        row.quantity = qty(row.quantity + quantity)
        amount = money(quantity * cost)
        self.db.add(StockMovement(
            restaurant_id=self.restaurant_id, warehouse_id=warehouse_id, ingredient_id=ingredient_id,
            kind=kind, quantity=quantity, unit_cost=cost, amount=amount,
            document_id=document_id, order_id=order_id, created_at=moment or datetime.utcnow()))
        return amount


async def remember_prices(db: AsyncSession, restaurant_id: int, supplier_id: int, prices: dict[int, Decimal],
                          minimums: Optional[dict[int, Decimal]] = None) -> int:
    """Обновляет прайс-лист поставщика. Возвращает, сколько цен изменилось."""
    known = {p.ingredient_id: p for p in (await db.execute(select(SupplierPrice).where(
        SupplierPrice.supplier_id == supplier_id, SupplierPrice.ingredient_id.in_(prices)))).scalars().all()}
    now, changed = datetime.utcnow(), 0
    for ingredient_id, price in prices.items():
        row = known.get(ingredient_id)
        if row is None:
            row = SupplierPrice(restaurant_id=restaurant_id, supplier_id=supplier_id, ingredient_id=ingredient_id,
                                price=qty(price), min_quantity=ZERO)
            db.add(row)
            changed += 1
        elif row.price != qty(price):
            row.previous_price, row.price, row.changed_at = row.price, qty(price), now
            changed += 1
        row.updated_at = now
        if minimums and minimums.get(ingredient_id) is not None:
            row.min_quantity = qty(minimums[ingredient_id])
    return changed


async def expiring(db: AsyncSession, restaurant_id: int, today: date, days: int) -> list[dict]:
    """
    Что портится. Кухня берёт сначала старое, поэтому текущий остаток — это последние поступления:
    идём от свежих партий к старым, пока остаток не разложен.
    """
    stock = dict((await db.execute(select(StockBalance.ingredient_id, func.sum(StockBalance.quantity)).where(
        StockBalance.restaurant_id == restaurant_id).group_by(StockBalance.ingredient_id))).all())
    dated = select(StockDocumentLine.ingredient_id).join(StockDocument, StockDocument.id == StockDocumentLine.document_id).where(
        StockDocument.restaurant_id == restaurant_id, StockDocument.status == "POSTED",
        StockDocumentLine.expires_at.isnot(None), StockDocumentLine.expires_at <= today + timedelta(days=days))
    rows = (await db.execute(
        select(StockDocumentLine.ingredient_id, StockDocumentLine.quantity, StockDocumentLine.expires_at, StockDocumentLine.price,
               Ingredient.name, Ingredient.unit)
        .join(StockDocument, StockDocument.id == StockDocumentLine.document_id)
        .join(Ingredient, Ingredient.id == StockDocumentLine.ingredient_id)
        .where(StockDocument.restaurant_id == restaurant_id, StockDocument.status == "POSTED",
               StockDocument.doc_type.in_(["RECEIPT", "PRODUCTION"]), StockDocumentLine.ingredient_id.in_(dated))
        .order_by(StockDocument.posted_at.desc(), StockDocumentLine.id.desc()))).all()
    left, out = {i: Decimal(q or 0) for i, q in stock.items()}, []
    for r in rows:
        take = min(left.get(r.ingredient_id, ZERO), r.quantity)
        if take <= 0:
            continue
        left[r.ingredient_id] -= take
        if r.expires_at and r.expires_at <= today + timedelta(days=days):
            out.append({"ingredient_id": r.ingredient_id, "name": r.name, "unit": r.unit, "quantity": qty(take),
                        "expires_at": r.expires_at, "days_left": (r.expires_at - today).days, "amount": money(take * r.price)})
    return sorted(out, key=lambda x: (x["expires_at"], x["name"]))


async def check_backdate(db: AsyncSession, doc: StockDocument) -> None:
    """После инвентаризации дату раньше неё ставить нельзя: товар уже учтён в пересчёте и попал бы на склад дважды."""
    cfg = await get_settings(db, doc.restaurant_id)
    counted = (await db.execute(
        select(Ingredient.name).join(StockDocumentLine, StockDocumentLine.ingredient_id == Ingredient.id)
        .join(StockDocument, StockDocument.id == StockDocumentLine.document_id)
        .where(StockDocument.warehouse_id == doc.warehouse_id, StockDocument.doc_type == "INVENTORY",
               StockDocument.status == "POSTED", StockDocument.posted_at >= noon(cfg, doc.doc_date),
               StockDocumentLine.ingredient_id.in_([l.ingredient_id for l in doc.lines])).limit(1))).scalar()
    if counted:
        raise HTTPException(status_code=409, detail=f"«{counted}» после этой даты уже пересчитали при инвентаризации. "
                                                    "Проведите документ сегодняшним днём")


async def post_document(db: AsyncSession, doc: StockDocument) -> StockDocument:
    """Проводит черновик: меняет остатки, себестоимость и статус связанной заявки."""
    await lock_operations(db, doc.restaurant_id)
    await db.refresh(doc, attribute_names=["status"])
    if doc.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Документ уже проведён или отменён")
    if not doc.lines:
        raise HTTPException(status_code=400, detail="В документе нет строк")

    ledger = Ledger(db, doc.restaurant_id)
    moment = datetime.utcnow()
    if doc.doc_date is not None:
        cfg = await get_settings(db, doc.restaurant_id)
        if doc.doc_date < business_date(cfg, moment):
            await check_backdate(db, doc)
            moment = noon(cfg, doc.doc_date)
    ref = {"document_id": doc.id, "moment": moment}
    total = ZERO

    if doc.doc_type == "RECEIPT":
        for line in doc.lines:
            total += await ledger.move(doc.warehouse_id, line.ingredient_id, line.quantity, "RECEIPT", line.price, **ref)
        await remember_prices(db, doc.restaurant_id, doc.supplier_id, {l.ingredient_id: l.price for l in doc.lines if l.price > 0})
    elif doc.doc_type == "SUPPLIER_RETURN":
        for line in doc.lines:
            total -= await ledger.move(doc.warehouse_id, line.ingredient_id, -line.quantity, "SUPPLIER_RETURN",
                                       line.price or None, **ref)
    elif doc.doc_type == "WRITEOFF":
        for line in doc.lines:
            line.price = (await ledger.balance(doc.warehouse_id, line.ingredient_id)).avg_cost
            total -= await ledger.move(doc.warehouse_id, line.ingredient_id, -line.quantity, "WRITEOFF", **ref)
    elif doc.doc_type == "TRANSFER":
        for line in doc.lines:
            line.price = (await ledger.balance(doc.warehouse_id, line.ingredient_id)).avg_cost
            total -= await ledger.move(doc.warehouse_id, line.ingredient_id, -line.quantity, "TRANSFER", line.price, **ref)
            await ledger.move(doc.target_warehouse_id, line.ingredient_id, line.quantity, "TRANSFER", line.price, **ref)
    elif doc.doc_type == "INVENTORY":
        for line in doc.lines:
            row = await ledger.balance(doc.warehouse_id, line.ingredient_id)
            line.book_quantity, line.price = row.quantity, row.avg_cost
            diff = line.quantity - row.quantity
            if diff:
                total += await ledger.move(doc.warehouse_id, line.ingredient_id, diff, "INVENTORY", row.avg_cost, **ref)
    elif doc.doc_type == "PRODUCTION":
        book = await RecipeBook.load(db, doc.restaurant_id)
        for line in doc.lines:
            if not book.by_semi.get(line.ingredient_id):
                raise HTTPException(status_code=409, detail=f"У полуфабриката «{line.ingredient.name}» нет техкарты")
            spent = ZERO
            for ingredient_id, amount in book.semi_consumption(line.ingredient_id, line.quantity).items():
                spent -= await ledger.move(doc.warehouse_id, ingredient_id, -amount, "PRODUCTION", **ref)
            line.price = qty(spent / line.quantity)
            total += await ledger.move(doc.warehouse_id, line.ingredient_id, line.quantity, "PRODUCTION", line.price, **ref)

    doc.total = money(total)
    doc.status = "POSTED"
    doc.posted_at = moment
    if doc.doc_type == "RECEIPT" and doc.purchase_order_id:
        await _apply_receipt_to_order(db, doc, sign=1)
    await db.flush()
    await refresh_stop_list(db, doc.restaurant_id)
    return doc


async def cancel_document(db: AsyncSession, doc: StockDocument) -> StockDocument:
    """Отменяет документ. Проведённый — обратными движениями по тем же ценам, журнал не переписывается."""
    await lock_operations(db, doc.restaurant_id)
    await db.refresh(doc, attribute_names=["status"])
    if doc.status == "CANCELLED":
        raise HTTPException(status_code=409, detail="Документ уже отменён")
    if doc.status == "POSTED":
        ledger = Ledger(db, doc.restaurant_id)
        moves = (await db.execute(
            select(StockMovement).where(StockMovement.document_id == doc.id).order_by(StockMovement.id.desc())
        )).scalars().all()
        for m in moves:
            row = await ledger.balance(m.warehouse_id, m.ingredient_id)
            if m.quantity > 0 and row.quantity > m.quantity:
                # Убираем из средней цены вклад отменяемого прихода
                rest = (row.quantity * row.avg_cost - m.quantity * m.unit_cost) / (row.quantity - m.quantity)
                if rest > 0:
                    row.avg_cost = qty(rest)
            await ledger.move(m.warehouse_id, m.ingredient_id, -m.quantity, m.kind, m.unit_cost, document_id=doc.id)
        if doc.doc_type == "RECEIPT" and doc.purchase_order_id:
            await _apply_receipt_to_order(db, doc, sign=-1)
    doc.status = "CANCELLED"
    await db.flush()
    await refresh_stop_list(db, doc.restaurant_id)
    return doc


async def _apply_receipt_to_order(db: AsyncSession, doc: StockDocument, sign: int) -> None:
    order = await db.get(PurchaseOrder, doc.purchase_order_id)
    if order is None or order.status == "CANCELLED":
        return
    received: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for line in doc.lines:
        received[line.ingredient_id] += line.quantity * sign
    for line in order.lines:
        line.received_quantity = max(ZERO, qty(line.received_quantity + received.pop(line.ingredient_id, ZERO)))
    if all(line.received_quantity >= line.quantity for line in order.lines):
        order.status = "RECEIVED"
    elif any(line.received_quantity > 0 for line in order.lines):
        order.status = "PARTIAL"
    else:
        order.status = "SENT"


async def available_stock(db: AsyncSession, restaurant_id: int, book: RecipeBook,
                          places: SaleWarehouses) -> dict[tuple[int, int], Decimal]:
    """
    Свободный остаток по паре «склад, товар»: склад минус то, что уже заказано в открытых счетах. Склад списывается только при оплате,
    поэтому без вычета два стола могли бы заказать одну и ту же последнюю порцию.
    """
    rows = (await db.execute(select(StockBalance).where(StockBalance.warehouse_id.in_(places.ids)))).scalars().all()
    free = defaultdict(lambda: ZERO, {(b.warehouse_id, b.ingredient_id): b.quantity for b in rows})
    for dish_id, quantity, options, station in (await db.execute(
            select(SalesOrderItem.dish_id, SalesOrderItem.quantity, SalesOrderItem.options, SalesOrderItem.station)
            .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
            .where(SalesOrder.restaurant_id == restaurant_id, SalesOrder.status == "OPEN",
                   SalesOrderItem.status != "CANCELLED", SalesOrderItem.dish_id.isnot(None)))).all():
        for ingredient_id, amount in book.dish_consumption(dish_id, quantity, options or []).items():
            free[places.of(station), ingredient_id] -= amount
    return free


async def check_stock(db: AsyncSession, restaurant_id: int, cart: list[dict]) -> None:
    """Не даёт заказать больше, чем есть продуктов. Работает вместе с автостопом: он включён, когда учёт ведут точно."""
    if not (await get_settings(db, restaurant_id)).auto_stop_list:
        return
    book = await RecipeBook.load(db, restaurant_id)
    places = await SaleWarehouses.load(db, restaurant_id)
    free, short = await available_stock(db, restaurant_id, book, places), []
    for line in cart:
        place = places.of(line["station"])
        portion = book.dish_consumption(line["dish_id"], 1, line["_options"])
        left = min((int(free[place, i] / q) for i, q in portion.items() if q > 0), default=None)
        if left is not None and left < line["quantity"]:
            short.append(f"«{line['name']}», осталось порций: {max(0, left)}")
        for ingredient_id, amount in portion.items():
            free[place, ingredient_id] -= amount * line["quantity"]
    if short:
        raise HTTPException(status_code=409, detail=f"Не хватает продуктов: {'; '.join(short)}. Измените количество.")


async def refresh_stop_list(db: AsyncSession, restaurant_id: int) -> None:
    """
    Автостоп: снимает с продажи блюда, на порцию которых не хватает сырья, и возвращает их после прихода.
    Блюда, снятые вручную, не трогает — их помнит отсутствие флага auto_stopped.
    """
    cfg = await get_settings(db, restaurant_id)
    if not cfg.auto_stop_list:
        return
    await db.flush()
    book = await RecipeBook.load(db, restaurant_id)
    places = await SaleWarehouses.load(db, restaurant_id)
    stock = await available_stock(db, restaurant_id, book, places)
    production = {p.dish_id: p for p in (await db.execute(
        select(DishProduction).where(DishProduction.restaurant_id == restaurant_id))).scalars().all()}
    dishes = (await db.execute(
        select(Dish).where(Dish.restaurant_id == restaurant_id, Dish.id.in_(list(book.by_dish))))).scalars().all()
    for dish in dishes:
        need = book.dish_consumption(dish.id, 1)
        state = production.get(dish.id)
        place = places.of(state.station if state else None)
        enough = all(stock[place, i] >= q for i, q in need.items())
        if not enough and dish.is_available:
            if state is None:
                state = DishProduction(dish_id=dish.id, restaurant_id=restaurant_id)
                db.add(state)
            dish.is_available, state.auto_stopped = False, True
        elif enough and state is not None and state.auto_stopped:
            dish.is_available, state.auto_stopped = True, False
