"""Поставщики, заявки, складские документы, номенклатура и техкарты."""
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.models.dish import Dish
from app.models.operations import (
    DishProduction, Ingredient, PurchaseOrder, PurchaseOrderLine, RecipeLine, StockBalance, StockDocument,
    StockDocumentLine, StockMovement, Supplier, SupplierClaim, Warehouse,
)
from app.services.operations import stock as svc
from app.services.operations.analytics import price_changes, purchase_plan, recipe_overview, supplier_balances
from app.services.operations.common import (
    ZERO, business_date, iso, lock_operations, money, owned, period_bounds, qty,
)

router = APIRouter(tags=["Back-office: склад и закупки"])
stock_access = access(ModuleAccess.INVENTORY, "manage_inventory")
purchase_access = access(ModuleAccess.INVENTORY, "manage_purchasing")
catalog_access = access(ModuleAccess.INVENTORY, "manage_inventory", "manage_purchasing")

Quantity = Field(gt=0, le=Decimal("9999999"))
Price = Field(ge=0, le=Decimal("99999999"))


class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    contact_person: Optional[str] = Field(None, max_length=128)
    phone: Optional[str] = Field(None, max_length=32)
    email: Optional[str] = Field(None, max_length=128)
    tax_id: Optional[str] = Field(None, max_length=32)
    payment_terms_days: int = Field(0, ge=0, le=365)
    lead_time_days: int = Field(1, ge=0, le=365)
    address: Optional[str] = Field(None, max_length=256)
    bank_details: Optional[str] = Field(None, max_length=2000)
    contract_number: Optional[str] = Field(None, max_length=80)
    contract_until: Optional[date] = None
    notes: Optional[str] = None
    is_active: bool = True


class IngredientIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["raw", "semi"] = "raw"
    unit: str = Field(min_length=1, max_length=16)
    group_name: Optional[str] = Field(None, max_length=64)
    storage_place: Optional[str] = Field(None, max_length=64)
    min_stock: Decimal = Field(Decimal(0), ge=0)
    default_supplier_id: Optional[int] = None
    recipe_yield: Decimal = Field(Decimal(1), gt=0)
    auto_expand: bool = True
    is_active: bool = True


BACKDATED = ("RECEIPT", "SUPPLIER_RETURN", "WRITEOFF")
MAX_BACKDATE_DAYS = 60


class WarehouseIn(BaseModel):
    name: str = Field(min_length=1, max_length=96)
    is_default: bool = False


class PurchaseLineIn(BaseModel):
    ingredient_id: int
    quantity: Decimal = Quantity
    price: Decimal = Price


class PurchaseIn(BaseModel):
    supplier_id: int
    expected_date: Optional[date] = None
    comment: Optional[str] = None
    lines: List[PurchaseLineIn] = Field(min_length=1)


class DocumentLineIn(BaseModel):
    ingredient_id: int
    quantity: Decimal = Field(ge=0, le=Decimal("9999999"))
    price: Decimal = Field(Decimal(0), ge=0, le=Decimal("99999999"))
    expires_at: Optional[date] = None
    defect_quantity: Decimal = Field(Decimal(0), ge=0, le=Decimal("9999999"))   # брак при приёмке, на склад не попадает
    defect_reason: Optional[str] = Field(None, max_length=160)


class DocumentIn(BaseModel):
    doc_type: Literal["RECEIPT", "SUPPLIER_RETURN", "WRITEOFF", "TRANSFER", "INVENTORY", "PRODUCTION"]
    warehouse_id: Optional[int] = None
    target_warehouse_id: Optional[int] = None
    supplier_id: Optional[int] = None
    purchase_order_id: Optional[int] = None
    external_number: Optional[str] = Field(None, max_length=64)
    reason: Optional[str] = Field(None, max_length=160)
    doc_date: Optional[date] = None      # привезли или списали раньше, а проводят сейчас
    lines: List[DocumentLineIn] = Field(min_length=1)
    post: bool = True


class RecipeLineIn(BaseModel):
    ingredient_id: int
    quantity: Decimal = Quantity
    net_quantity: Optional[Decimal] = Field(None, ge=0)
    modifier_option: Optional[str] = Field(None, max_length=160)


class RecipeIn(BaseModel):
    lines: List[RecipeLineIn]
    station: Optional[str] = Field(None, max_length=32)
    cook_minutes: Optional[int] = Field(None, ge=1, le=600)
    instructions: Optional[str] = None


async def check_ingredients(ctx: Context, ids: set) -> None:
    found = set((await ctx.db.execute(select(Ingredient.id).where(
        Ingredient.restaurant_id == ctx.rid, Ingredient.id.in_(ids)))).scalars().all())
    if ids - found:
        raise HTTPException(status_code=404, detail="Ингредиент не найден")


async def unique_name(ctx: Context, name: str, own_id: Optional[int] = None) -> str:
    name = name.strip()
    twin = (await ctx.db.execute(select(Ingredient.id).where(
        Ingredient.restaurant_id == ctx.rid, Ingredient.name == name))).scalar_one_or_none()
    if twin is not None and twin != own_id:
        raise HTTPException(status_code=409, detail=f"«{name}» уже есть в номенклатуре")
    return name


# ---------------------------------------------------------------- Поставщики

@router.get("/suppliers")
async def list_suppliers(ctx: Context = Depends(purchase_access)):
    rows = (await ctx.db.execute(select(Supplier).where(Supplier.restaurant_id == ctx.rid).order_by(Supplier.name))).scalars().all()
    balances = await supplier_balances(ctx.db, ctx.rid)
    return [{**{k: getattr(s, k) for k in SupplierIn.model_fields}, "id": s.id,
             **{k: balances[s.id][k] for k in ("received", "returned", "paid", "debt", "overdue")}} for s in rows]


@router.post("/suppliers")
async def create_supplier(data: SupplierIn, ctx: Context = Depends(purchase_access)):
    row = Supplier(restaurant_id=ctx.rid, **data.model_dump())
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.put("/suppliers/{supplier_id}")
async def update_supplier(supplier_id: int, data: SupplierIn, ctx: Context = Depends(purchase_access)):
    row = await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик")
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    await ctx.db.commit()
    return {"id": row.id}


# ---------------------------------------------------------------- Заявки поставщикам

def purchase_json(p: PurchaseOrder) -> dict:
    return {"id": p.id, "supplier_id": p.supplier_id, "supplier": p.supplier.name, "status": p.status,
            "expected_date": p.expected_date.isoformat() if p.expected_date else None, "comment": p.comment,
            "total": p.total, "created_by": p.created_by, "created_at": iso(p.created_at), "sent_at": iso(p.sent_at),
            "lines": [{"ingredient_id": l.ingredient_id, "name": l.ingredient.name, "unit": l.ingredient.unit,
                       "quantity": l.quantity, "price": l.price, "received_quantity": l.received_quantity} for l in p.lines]}


@router.get("/purchase-plan")
async def plan(ctx: Context = Depends(purchase_access)):
    return await purchase_plan(ctx.db, ctx.rid, ctx.settings)


@router.get("/purchase-orders")
async def list_purchases(ctx: Context = Depends(purchase_access)):
    rows = (await ctx.db.execute(select(PurchaseOrder).where(PurchaseOrder.restaurant_id == ctx.rid)
                                 .order_by(PurchaseOrder.id.desc()).limit(200))).scalars().all()
    return [purchase_json(p) for p in rows]


@router.post("/purchase-orders")
async def create_purchase(data: PurchaseIn, ctx: Context = Depends(purchase_access)):
    await owned(ctx.db, Supplier, data.supplier_id, ctx.rid, "Поставщик")
    await check_ingredients(ctx, {l.ingredient_id for l in data.lines})
    if len({l.ingredient_id for l in data.lines}) != len(data.lines):
        raise HTTPException(status_code=400, detail="Товар указан в заявке дважды")
    row = PurchaseOrder(
        restaurant_id=ctx.rid, supplier_id=data.supplier_id, status="DRAFT", expected_date=data.expected_date,
        comment=data.comment, created_by=ctx.user, total=money(sum((l.quantity * l.price for l in data.lines), ZERO)),
        lines=[PurchaseOrderLine(ingredient_id=l.ingredient_id, quantity=qty(l.quantity), price=qty(l.price),
                                 received_quantity=ZERO) for l in data.lines])
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/purchase-orders/{order_id}/{action}")
async def purchase_action(order_id: int, action: Literal["send", "cancel"], ctx: Context = Depends(purchase_access)):
    await lock_operations(ctx.db, ctx.rid)
    row = await owned(ctx.db, PurchaseOrder, order_id, ctx.rid, "Заявка")
    if action == "send":
        if row.status != "DRAFT":
            raise HTTPException(status_code=409, detail="Отправить можно только черновик")
        row.status, row.sent_at = "SENT", datetime.utcnow()
    else:
        if row.status not in ("DRAFT", "SENT", "PARTIAL"):
            raise HTTPException(status_code=409, detail="Заявка уже завершена")
        row.status = "CANCELLED"
    await ctx.db.commit()
    return {"id": row.id, "status": row.status}


# ---------------------------------------------------------------- Номенклатура и остатки

@router.get("/ingredients")
async def list_ingredients(ctx: Context = Depends(catalog_access)):
    rows = (await ctx.db.execute(select(Ingredient).where(Ingredient.restaurant_id == ctx.rid)
                                 .order_by(Ingredient.name))).scalars().all()
    balances = (await ctx.db.execute(select(StockBalance).where(StockBalance.restaurant_id == ctx.rid))).scalars().all()
    costs = await svc.current_costs(ctx.db, ctx.rid)
    book = await svc.RecipeBook.load(ctx.db, ctx.rid)
    out = []
    for i in rows:
        own = [b for b in balances if b.ingredient_id == i.id]
        total = sum((b.quantity for b in own), ZERO)
        lines = book.by_semi.get(i.id, [])
        cost = costs.get(i.id)
        if cost is None and lines:
            cost = svc.recipe_cost(book.semi_consumption(i.id, Decimal(1)), costs)
        out.append({**{k: getattr(i, k) for k in IngredientIn.model_fields}, "id": i.id, "quantity": total,
                    "avg_cost": cost, "value": money(sum((b.quantity * b.avg_cost for b in own), ZERO)),
                    "is_low": i.is_active and i.min_stock > 0 and total < i.min_stock,
                    "by_warehouse": {str(b.warehouse_id): b.quantity for b in own},
                    "recipe": [{"ingredient_id": l.ingredient_id, "quantity": l.quantity} for l in lines]})
    return out


@router.post("/ingredients")
async def create_ingredient(data: IngredientIn, ctx: Context = Depends(stock_access)):
    name = await unique_name(ctx, data.name)
    if data.default_supplier_id is not None:
        await owned(ctx.db, Supplier, data.default_supplier_id, ctx.rid, "Поставщик")
    row = Ingredient(restaurant_id=ctx.rid, **{**data.model_dump(), "name": name})
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.put("/ingredients/{ingredient_id}")
async def update_ingredient(ingredient_id: int, data: IngredientIn, ctx: Context = Depends(stock_access)):
    row = await owned(ctx.db, Ingredient, ingredient_id, ctx.rid, "Ингредиент")
    name = await unique_name(ctx, data.name, row.id)
    if data.default_supplier_id is not None:
        await owned(ctx.db, Supplier, data.default_supplier_id, ctx.rid, "Поставщик")
    if data.unit != row.unit:
        used = (await ctx.db.execute(select(StockMovement.id).where(StockMovement.ingredient_id == row.id).limit(1))).first()
        if used:
            raise HTTPException(status_code=409, detail="Единицу нельзя сменить: по товару уже есть движения")
    for key, value in {**data.model_dump(), "name": name}.items():
        setattr(row, key, value)
    await ctx.db.commit()
    return {"id": row.id}


@router.get("/warehouses")
async def list_warehouses(ctx: Context = Depends(stock_access)):
    rows = (await ctx.db.execute(select(Warehouse).where(Warehouse.restaurant_id == ctx.rid).order_by(Warehouse.id))).scalars().all()
    return [{"id": w.id, "name": w.name, "is_default": w.is_default, "is_active": w.is_active} for w in rows]


@router.post("/warehouses")
async def create_warehouse(data: WarehouseIn, ctx: Context = Depends(stock_access)):
    if data.is_default:
        for w in (await ctx.db.execute(select(Warehouse).where(Warehouse.restaurant_id == ctx.rid))).scalars().all():
            w.is_default = False
    row = Warehouse(restaurant_id=ctx.rid, name=data.name.strip(), is_default=data.is_default)
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.get("/price-changes")
async def prices(date_from: date, ctx: Context = Depends(stock_access)):
    start, _ = period_bounds(ctx.settings, date_from, date_from)
    return await price_changes(ctx.db, ctx.rid, start)


@router.get("/ingredients/{ingredient_id}/movements")
async def movements(ingredient_id: int, ctx: Context = Depends(stock_access)):
    await owned(ctx.db, Ingredient, ingredient_id, ctx.rid, "Ингредиент")
    rows = (await ctx.db.execute(select(StockMovement).where(StockMovement.ingredient_id == ingredient_id)
                                 .order_by(StockMovement.id.desc()).limit(200))).scalars().all()
    return [{"id": m.id, "kind": m.kind, "quantity": m.quantity, "unit_cost": m.unit_cost, "amount": m.amount,
             "document_id": m.document_id, "order_id": m.order_id, "warehouse_id": m.warehouse_id,
             "created_at": iso(m.created_at)} for m in rows]


# ---------------------------------------------------------------- Складские документы

def document_json(d: StockDocument) -> dict:
    return {"id": d.id, "doc_type": d.doc_type, "title": svc.DOC_TYPES[d.doc_type], "status": d.status,
            "warehouse_id": d.warehouse_id, "target_warehouse_id": d.target_warehouse_id, "supplier_id": d.supplier_id,
            "supplier": d.supplier.name if d.supplier else None, "purchase_order_id": d.purchase_order_id,
            "external_number": d.external_number, "reason": d.reason, "total": d.total, "created_by": d.created_by,
            "created_at": iso(d.created_at), "posted_at": iso(d.posted_at),
            "doc_date": d.doc_date.isoformat() if d.doc_date else None,
            "lines": [{"ingredient_id": l.ingredient_id, "name": l.ingredient.name, "unit": l.ingredient.unit,
                       "quantity": l.quantity, "price": l.price, "book_quantity": l.book_quantity,
                       "expires_at": l.expires_at.isoformat() if l.expires_at else None} for l in d.lines]}


@router.get("/documents")
async def list_documents(doc_type: Optional[str] = None, ctx: Context = Depends(stock_access)):
    query = select(StockDocument).where(StockDocument.restaurant_id == ctx.rid)
    if doc_type:
        query = query.where(StockDocument.doc_type == doc_type)
    rows = (await ctx.db.execute(query.order_by(StockDocument.id.desc()).limit(200))).scalars().all()
    return [document_json(d) for d in rows]


@router.post("/documents")
async def create_document(data: DocumentIn, ctx: Context = Depends(stock_access)):
    if data.warehouse_id is not None:
        warehouse = await owned(ctx.db, Warehouse, data.warehouse_id, ctx.rid, "Склад")
    else:
        warehouse = await svc.default_warehouse(ctx.db, ctx.rid)
    if data.doc_type in ("RECEIPT", "SUPPLIER_RETURN"):
        await owned(ctx.db, Supplier, data.supplier_id, ctx.rid, "Поставщик")
    if data.purchase_order_id is not None:
        purchase = await owned(ctx.db, PurchaseOrder, data.purchase_order_id, ctx.rid, "Заявка")
        if data.doc_type != "RECEIPT" or purchase.supplier_id != data.supplier_id or purchase.status not in ("SENT", "PARTIAL"):
            raise HTTPException(status_code=409, detail="Принять можно только отправленную заявку этого поставщика")
    if data.doc_type == "TRANSFER":
        await owned(ctx.db, Warehouse, data.target_warehouse_id, ctx.rid, "Склад получатель")
        if data.target_warehouse_id == warehouse.id:
            raise HTTPException(status_code=400, detail="Склады отправления и получения совпадают")
    if data.doc_type == "WRITEOFF" and not (data.reason or "").strip():
        raise HTTPException(status_code=400, detail="Укажите причину списания")
    defects = [l for l in data.lines if l.defect_quantity > 0]
    # Привезли только брак: принято ноль, но рекламация нужна
    if data.doc_type != "INVENTORY" and any(l.quantity <= 0 for l in data.lines if l.defect_quantity <= 0):
        raise HTTPException(status_code=400, detail="Количество должно быть больше нуля")
    if defects and data.doc_type != "RECEIPT":
        raise HTTPException(status_code=400, detail="Брак отмечают только в приходной накладной")
    if any(not (l.defect_reason or "").strip() for l in defects):
        raise HTTPException(status_code=400, detail="Опишите, что не так с бракованным товаром")
    if data.doc_date is not None:
        today = business_date(ctx.settings, datetime.utcnow())
        if data.doc_type not in BACKDATED:
            raise HTTPException(status_code=400, detail="Задним числом проводят только накладные, возвраты и списания")
        if not 0 <= (today - data.doc_date).days <= MAX_BACKDATE_DAYS:
            raise HTTPException(status_code=400, detail=f"Дата документа — от сегодня до {MAX_BACKDATE_DAYS} дней назад")
    ids = [l.ingredient_id for l in data.lines]
    if data.doc_type == "INVENTORY" and len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail="Товар указан в инвентаризации дважды")
    await check_ingredients(ctx, set(ids))

    doc = StockDocument(
        restaurant_id=ctx.rid, doc_type=data.doc_type, status="DRAFT", warehouse_id=warehouse.id,
        target_warehouse_id=data.target_warehouse_id if data.doc_type == "TRANSFER" else None,
        supplier_id=data.supplier_id, purchase_order_id=data.purchase_order_id, external_number=data.external_number,
        reason=data.reason, doc_date=data.doc_date, created_by=ctx.user, total=money(sum((l.quantity * l.price for l in data.lines), ZERO)))
    ctx.db.add(doc)
    await ctx.db.flush()
    ctx.db.add_all([StockDocumentLine(document_id=doc.id, ingredient_id=l.ingredient_id, quantity=qty(l.quantity),
                                      price=qty(l.price), expires_at=l.expires_at) for l in data.lines])
    ctx.db.add_all([SupplierClaim(restaurant_id=ctx.rid, supplier_id=doc.supplier_id, ingredient_id=l.ingredient_id, document_id=doc.id,
                                  quantity=qty(l.defect_quantity), price=qty(l.price), reason=l.defect_reason.strip(),
                                  created_by=ctx.user) for l in defects])
    await ctx.db.flush()
    await ctx.db.refresh(doc)
    if data.post:
        await svc.post_document(ctx.db, doc)
    await ctx.db.commit()
    return document_json(doc)


@router.post("/documents/{document_id}/{action}")
async def document_action(document_id: int, action: Literal["post", "cancel"], ctx: Context = Depends(stock_access)):
    doc = await owned(ctx.db, StockDocument, document_id, ctx.rid, "Документ")
    await (svc.post_document if action == "post" else svc.cancel_document)(ctx.db, doc)
    if action == "cancel":   # накладной больше нет — и предъявлять по ней нечего
        await ctx.db.execute(delete(SupplierClaim).where(SupplierClaim.document_id == doc.id, SupplierClaim.status != "CLOSED"))
    await ctx.db.commit()
    return document_json(doc)


# ---------------------------------------------------------------- Техкарты

@router.get("/recipes")
async def list_recipes(ctx: Context = Depends(stock_access)):
    return {"stations": ctx.settings.kitchen_stations or [], "currency": ctx.restaurant.currency,
            "target_food_cost_percent": ctx.settings.target_food_cost_percent,
            "dishes": await recipe_overview(ctx.db, ctx.restaurant)}


@router.get("/recipes/{dish_id}")
async def get_recipe(dish_id: int, ctx: Context = Depends(stock_access)):
    dish = await owned(ctx.db, Dish, dish_id, ctx.rid, "Блюдо")
    lines = (await ctx.db.execute(select(RecipeLine).where(RecipeLine.dish_id == dish_id).order_by(RecipeLine.id))).scalars().all()
    production = await ctx.db.get(DishProduction, dish_id)
    return {"dish_id": dish_id, "price": dish.price,
            "modifier_options": [o["name"] for g in dish.modifiers or [] for o in g.get("options") or [] if o.get("name")],
            "station": production.station if production else None,
            "cook_minutes": production.cook_minutes if production else None,
            "instructions": production.instructions if production else None,
            "lines": [{"ingredient_id": l.ingredient_id, "quantity": l.quantity, "net_quantity": l.net_quantity,
                       "modifier_option": l.modifier_option} for l in lines]}


async def replace_lines(ctx: Context, lines: List[RecipeLineIn], **owner) -> None:
    await check_ingredients(ctx, {l.ingredient_id for l in lines})
    column = RecipeLine.dish_id if "dish_id" in owner else RecipeLine.semi_id
    await ctx.db.execute(delete(RecipeLine).where(column == next(iter(owner.values()))))
    ctx.db.add_all([RecipeLine(restaurant_id=ctx.rid, ingredient_id=l.ingredient_id, quantity=qty(l.quantity),
                               net_quantity=l.net_quantity, modifier_option=l.modifier_option or None, **owner) for l in lines])
    await ctx.db.flush()


@router.put("/recipes/{dish_id}")
async def save_recipe(dish_id: int, data: RecipeIn, ctx: Context = Depends(stock_access)):
    await owned(ctx.db, Dish, dish_id, ctx.rid, "Блюдо")
    if data.station and data.station not in {s.get("code") for s in ctx.settings.kitchen_stations or []}:
        raise HTTPException(status_code=400, detail="Неизвестный цех")
    await lock_operations(ctx.db, ctx.rid)
    await replace_lines(ctx, data.lines, dish_id=dish_id)
    production = await ctx.db.get(DishProduction, dish_id)
    if production is None:
        production = DishProduction(dish_id=dish_id, restaurant_id=ctx.rid)
        ctx.db.add(production)
    production.station, production.cook_minutes = data.station, data.cook_minutes
    production.instructions = data.instructions
    await svc.refresh_stop_list(ctx.db, ctx.rid)
    await ctx.db.commit()
    return next(r for r in await recipe_overview(ctx.db, ctx.restaurant) if r["dish_id"] == dish_id)


@router.put("/ingredients/{ingredient_id}/recipe")
async def save_semi_recipe(ingredient_id: int, data: RecipeIn, ctx: Context = Depends(stock_access)):
    row = await owned(ctx.db, Ingredient, ingredient_id, ctx.rid, "Полуфабрикат")
    if row.kind != "semi":
        raise HTTPException(status_code=400, detail="Техкарта бывает только у полуфабриката")
    await lock_operations(ctx.db, ctx.rid)
    await replace_lines(ctx, data.lines, semi_id=ingredient_id)
    # Разворачиваем сразу: цикл должен всплыть при сохранении, а не при оплате счёта
    book = await svc.RecipeBook.load(ctx.db, ctx.rid)
    for semi_id in list(book.by_semi):
        book.semi_consumption(semi_id, Decimal(1))
    await ctx.db.commit()
    return {"id": ingredient_id}
