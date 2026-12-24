"""Контроль поставщиков: дела, прайс-листы, рекламации, журнал звонков."""
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.api.v1.backoffice.inventory import check_ingredients
from app.core.licensing import ModuleAccess
from app.models.operations import Supplier, SupplierClaim, SupplierNote, SupplierPrice
from app.services.operations import suppliers as svc
from app.services.operations.common import lock_operations, owned
from app.services.operations.stock import remember_prices

router = APIRouter(tags=["Back-office: поставщики"])
purchase = access(ModuleAccess.INVENTORY, "manage_purchasing")


class PriceRow(BaseModel):
    ingredient_id: int
    price: Decimal = Field(gt=0, le=Decimal("99999999"))
    min_quantity: Optional[Decimal] = Field(None, ge=0, le=Decimal("9999999"))


class PricesIn(BaseModel):
    rows: List[PriceRow] = Field(min_length=1, max_length=2000)


class PriceListIn(BaseModel):
    text: str = Field(min_length=1, max_length=500_000)


class ClaimIn(BaseModel):
    ingredient_id: int
    quantity: Decimal = Field(gt=0, le=Decimal("9999999"))
    price: Decimal = Field(Decimal(0), ge=0, le=Decimal("99999999"))
    reason: str = Field(min_length=2, max_length=160)


class ClaimAction(BaseModel):
    status: Literal["SENT", "CLOSED"]
    resolution: Optional[Literal["REPLACED", "DISCOUNT", "REJECTED"]] = None
    note: Optional[str] = Field(None, max_length=256)


class NoteIn(BaseModel):
    kind: Literal["CALL", "NOTE", "TASK"]
    text: str = Field(min_length=2, max_length=500)
    due_date: Optional[date] = None


@router.get("/supplier-control")
async def control(ctx: Context = Depends(purchase)):
    names = dict((await ctx.db.execute(select(Supplier.id, Supplier.name).where(Supplier.restaurant_id == ctx.rid))).all())
    claims = (await ctx.db.execute(select(SupplierClaim).where(SupplierClaim.restaurant_id == ctx.rid)
                                   .order_by(SupplierClaim.status != "OPEN", SupplierClaim.id.desc()).limit(200))).scalars().all()
    return {"alerts": await svc.alerts(ctx.db, ctx.restaurant, ctx.settings),
            "claims": [svc.claim_json(c, names[c.supplier_id]) for c in claims],
            "scores": [{"supplier_id": i, **row} for i, row in (await svc.scores(ctx.db, ctx.rid, ctx.settings)).items()]}


@router.get("/supplier-prices")
async def all_prices(ctx: Context = Depends(purchase)):
    """Все предложения рядом: где товар дешевле."""
    names = dict((await ctx.db.execute(select(Supplier.id, Supplier.name).where(
        Supplier.restaurant_id == ctx.rid, Supplier.is_active.is_(True)))).all())
    rows = (await ctx.db.execute(select(SupplierPrice).where(SupplierPrice.restaurant_id == ctx.rid))).scalars().all()
    return sorted(({**svc.price_json(p), "supplier_id": p.supplier_id, "supplier": names[p.supplier_id]} for p in rows if p.supplier_id in names),
                  key=lambda r: (r["name"], r["price"]))


@router.get("/suppliers/{supplier_id}/card")
async def supplier_card(supplier_id: int, ctx: Context = Depends(purchase)):
    return await svc.card(ctx.db, ctx.restaurant, ctx.settings, await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик"))


@router.post("/suppliers/{supplier_id}/price-list")
async def read_price_list(supplier_id: int, data: PriceListIn, ctx: Context = Depends(purchase)):
    """Разбирает прайс и показывает, что нашлось. Сохраняет его отдельный запрос с проверенными строками."""
    await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик")
    return await svc.match_price_list(ctx.db, ctx.rid, data.text)


@router.put("/suppliers/{supplier_id}/prices")
async def save_prices(supplier_id: int, data: PricesIn, ctx: Context = Depends(purchase)):
    await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик")
    await check_ingredients(ctx, {r.ingredient_id for r in data.rows})
    await lock_operations(ctx.db, ctx.rid)
    changed = await remember_prices(ctx.db, ctx.rid, supplier_id, {r.ingredient_id: r.price for r in data.rows},
                                    {r.ingredient_id: r.min_quantity for r in data.rows})
    await ctx.db.commit()
    return {"saved": len({r.ingredient_id for r in data.rows}), "changed": changed}


@router.delete("/supplier-prices/{price_id}")
async def delete_price(price_id: int, ctx: Context = Depends(purchase)):
    await ctx.db.delete(await owned(ctx.db, SupplierPrice, price_id, ctx.rid, "Цена"))
    await ctx.db.commit()
    return {"status": "ok"}


@router.post("/suppliers/{supplier_id}/claims")
async def create_claim(supplier_id: int, data: ClaimIn, ctx: Context = Depends(purchase)):
    await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик")
    await check_ingredients(ctx, {data.ingredient_id})
    row = SupplierClaim(restaurant_id=ctx.rid, supplier_id=supplier_id, created_by=ctx.user, **data.model_dump())
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/supplier-claims/{claim_id}")
async def claim_action(claim_id: int, data: ClaimAction, ctx: Context = Depends(purchase)):
    row = await owned(ctx.db, SupplierClaim, claim_id, ctx.rid, "Рекламация")
    if row.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Рекламация уже закрыта")
    if data.status == "CLOSED" and not data.resolution:
        raise HTTPException(status_code=400, detail="Укажите, чем закончилось")
    row.status, row.note = data.status, data.note or row.note
    if data.status == "CLOSED":
        row.resolution, row.closed_at = data.resolution, datetime.utcnow()
    await ctx.db.commit()
    return {"id": row.id, "status": row.status}


@router.post("/suppliers/{supplier_id}/notes")
async def create_note(supplier_id: int, data: NoteIn, ctx: Context = Depends(purchase)):
    await owned(ctx.db, Supplier, supplier_id, ctx.rid, "Поставщик")
    if data.kind == "TASK" and data.due_date is None:
        raise HTTPException(status_code=400, detail="Укажите срок задачи")
    row = SupplierNote(restaurant_id=ctx.rid, supplier_id=supplier_id, created_by=ctx.user, **data.model_dump())
    ctx.db.add(row)
    await ctx.db.commit()
    return {"id": row.id}


@router.post("/supplier-notes/{note_id}/done")
async def finish_note(note_id: int, ctx: Context = Depends(purchase)):
    row = await owned(ctx.db, SupplierNote, note_id, ctx.rid, "Запись")
    row.is_done = not row.is_done
    await ctx.db.commit()
    return {"id": row.id, "is_done": row.is_done}
