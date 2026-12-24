"""Доставка и самовывоз: рабочее место сотрудника."""
from decimal import Decimal
from typing import Annotated, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess, require_module
from app.models.operations import DeliveryOrder, SalesOrder
from app.services.operations import delivery as svc
from app.services.operations.common import iso, lock_operations, owned
from app.services.operations.guests import program
from app.services.operations.orders import MAX_LINE_QUANTITY

router = APIRouter(prefix="/delivery", tags=["Back-office: доставка"])
operate = access(ModuleAccess.DELIVERY, "manage_delivery", "operate_pos")
manage = access(ModuleAccess.DELIVERY, "manage_delivery")


class OptionRef(BaseModel):
    """Группа нужна, когда опции с одинаковым именем есть у соуса и у сыра."""
    name: str = Field(max_length=160)
    group: Optional[str] = Field(None, max_length=160)


class DeliveryLine(BaseModel):
    dish_id: Union[int, Annotated[str, Field(pattern=r"^pairing_[0-9]{1,9}_[0-9]+$", max_length=64)]]   # блюдо или рекомендация к нему
    quantity: int = Field(1, ge=1, le=MAX_LINE_QUANTITY)
    options: List[Union[str, OptionRef]] = Field([], max_length=50)
    comment: Optional[str] = Field(None, max_length=300)


class DeliveryIn(BaseModel):
    kind: Literal["DELIVERY", "PICKUP"]
    guest_name: str = Field(min_length=1, max_length=128)
    guest_phone: str = Field(min_length=5, max_length=32)
    address: Optional[str] = Field(None, max_length=256)
    comment: Optional[str] = Field(None, max_length=500)
    due_time: Optional[str] = Field(None, max_length=5)
    items: List[DeliveryLine] = Field(min_length=1, max_length=100)
    client_key: Optional[str] = Field(None, min_length=8, max_length=64)


class DeliveryAction(BaseModel):
    action: Literal["confirm", "on_way", "done", "cancel"]
    courier: Optional[str] = Field(None, max_length=64)
    reason: Optional[str] = Field(None, max_length=160)
    write_off: bool = False


class DeliveryRules(BaseModel):
    delivery_enabled: bool
    pickup_enabled: bool
    delivery_fee: Decimal = Field(ge=0, le=Decimal("9999999"))
    delivery_free_from: Optional[Decimal] = Field(None, ge=0, le=Decimal("999999999"))
    delivery_min_total: Decimal = Field(ge=0, le=Decimal("999999999"))


def delivery_json(row: DeliveryOrder, order: Optional[SalesOrder] = None) -> dict:
    return {**{k: getattr(row, k) for k in (
        "id", "kind", "status", "source", "guest_name", "guest_phone", "address", "comment", "due_time", "cart",
        "items_total", "fee", "courier", "order_id", "cancel_reason")},
        "title": f"{svc.KIND_TITLES[row.kind]} {row.id}", "total": order.total if order else row.items_total + row.fee,
        "paid": bool(order and order.status == "CLOSED"),
        "kitchen_ready": bool(order) and all(i.status in ("READY", "SERVED", "CANCELLED") for i in order.items),
        "created_at": iso(row.created_at), "confirmed_at": iso(row.confirmed_at), "done_at": iso(row.done_at)}


async def with_order(ctx: Context, row: DeliveryOrder) -> dict:
    return delivery_json(row, await ctx.db.get(SalesOrder, row.order_id) if row.order_id else None)


@router.get("/orders")
async def list_orders(history: bool = False, ctx: Context = Depends(operate)):
    """В работе — всё, что не завершено или ещё не оплачено."""
    query = (select(DeliveryOrder, SalesOrder).outerjoin(SalesOrder, SalesOrder.id == DeliveryOrder.order_id)
             .where(DeliveryOrder.restaurant_id == ctx.rid))
    if not history:
        query = query.where(DeliveryOrder.status.in_(["NEW", "CONFIRMED", "ON_WAY"])
                            | ((DeliveryOrder.status == "DONE") & (SalesOrder.status == "OPEN")))
    rows = (await ctx.db.execute(query.order_by(DeliveryOrder.id.desc()).limit(200))).all()
    return {"currency": ctx.restaurant.currency, "orders": [delivery_json(d, o) for d, o in rows]}


@router.post("/orders")
async def create_order(data: DeliveryIn, ctx: Context = Depends(operate)):
    """Заказ по телефону: принял сотрудник, поэтому он сразу подтверждён."""
    require_module(ctx.restaurant, ModuleAccess.POS)
    row = await svc.create(ctx.db, ctx.restaurant, data.model_dump(), "STAFF")
    await svc.confirm(ctx.db, ctx.restaurant, row, ctx.user)
    await ctx.db.commit()
    return await with_order(ctx, row)


@router.post("/orders/{order_id}/action")
async def act(order_id: int, data: DeliveryAction, ctx: Context = Depends(operate)):
    await lock_operations(ctx.db, ctx.rid)
    row = await owned(ctx.db, DeliveryOrder, order_id, ctx.rid, "Заказ")
    if data.action == "confirm":
        require_module(ctx.restaurant, ModuleAccess.POS)
        await svc.confirm(ctx.db, ctx.restaurant, row, ctx.user)
    elif data.action == "cancel":
        if len((data.reason or "").strip()) < 2:
            raise HTTPException(status_code=400, detail="Укажите причину отмены")
        await svc.cancel(ctx.db, row, data.reason.strip(), ctx.user, data.write_off)
    else:
        await svc.hand_over(ctx.db, row, data.action.upper(), data.courier)
    await ctx.db.commit()
    return await with_order(ctx, row)


@router.get("/rules")
async def rules(ctx: Context = Depends(operate)):
    row = await program(ctx.db, ctx.rid)
    await ctx.db.commit()
    return {k: getattr(row, k) for k in DeliveryRules.model_fields}


@router.put("/rules")
async def save_rules(data: DeliveryRules, ctx: Context = Depends(manage)):
    row = await program(ctx.db, ctx.rid)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    await ctx.db.commit()
    return data
