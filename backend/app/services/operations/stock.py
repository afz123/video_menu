"""Склад: проведение документов, средневзвешенная себестоимость, списание по техкартам."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dish import Dish
from app.models.operations import (
    DishProduction, Ingredient, PurchaseOrder, RecipeLine, StockBalance, StockDocument,
    StockMovement, Warehouse,
)
from app.services.operations.common import ZERO, get_settings, lock_operations, money, qty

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


async def post_document(db: AsyncSession, doc: StockDocument) -> StockDocument:
    """Проводит черновик: меняет остатки, себестоимость и статус связанной заявки."""
    await lock_operations(db, doc.restaurant_id)
    await db.refresh(doc, attribute_names=["status"])
    if doc.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Документ уже проведён или отменён")
    if not doc.lines:
        raise HTTPException(status_code=400, detail="В документе нет строк")

    ledger = Ledger(db, doc.restaurant_id)
    ref = {"document_id": doc.id}
    total = ZERO

    if doc.doc_type == "RECEIPT":
        for line in doc.lines:
            total += await ledger.move(doc.warehouse_id, line.ingredient_id, line.quantity, "RECEIPT", line.price, **ref)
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
    doc.posted_at = datetime.utcnow()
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


async def refresh_stop_list(db: AsyncSession, restaurant_id: int) -> None:
    """
    Автостоп: снимает с продажи блюда, на порцию которых не хватает сырья, и возвращает их после прихода.
    Блюда, снятые вручную, не трогает — их помнит отсутствие флага auto_stopped.
    """
    cfg = await get_settings(db, restaurant_id)
    if not cfg.auto_stop_list:
        return
    await db.flush()
    warehouse = await default_warehouse(db, restaurant_id)
    stock = await load_balances(db, warehouse.id)
    book = await RecipeBook.load(db, restaurant_id)
    production = {p.dish_id: p for p in (await db.execute(
        select(DishProduction).where(DishProduction.restaurant_id == restaurant_id))).scalars().all()}
    dishes = (await db.execute(
        select(Dish).where(Dish.restaurant_id == restaurant_id, Dish.id.in_(list(book.by_dish))))).scalars().all()
    for dish in dishes:
        need = book.dish_consumption(dish.id, 1)
        enough = all(i in stock and stock[i].quantity >= q for i, q in need.items())
        state = production.get(dish.id)
        if not enough and dish.is_available:
            if state is None:
                state = DishProduction(dish_id=dish.id, restaurant_id=restaurant_id)
                db.add(state)
            dish.is_available, state.auto_stopped = False, True
        elif enough and state is not None and state.auto_stopped:
            dish.is_available, state.auto_stopped = True, False
