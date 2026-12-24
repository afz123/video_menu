"""Справочник гостей и правила бонусной программы."""
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.models.operations import BonusEntry, LoyaltyGuest, SalesOrder
from app.models.reservation import TableReservation
from app.services.operations import audit, guests as svc
from app.services.operations.common import iso, lock_operations, money, owned

router = APIRouter(prefix="/guests", tags=["Back-office: гости"])
manage = access(ModuleAccess.LOYALTY, "manage_guests")
PAGE = 200


class GuestIn(BaseModel):
    phone: str = Field(min_length=5, max_length=32)
    name: Optional[str] = Field(None, max_length=128)
    birthday: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=1000)


class Adjust(BaseModel):
    amount: Decimal = Field(ge=Decimal("-9999999"), le=Decimal("9999999"))
    comment: str = Field(min_length=2, max_length=160)


class Rules(BaseModel):
    bonus_earn_percent: Decimal = Field(ge=0, le=100)
    bonus_max_spend_percent: Decimal = Field(ge=0, le=100)


def guest_json(g: LoyaltyGuest) -> dict:
    return {"id": g.id, "phone": g.phone, "name": g.name, "birthday": g.birthday, "notes": g.notes,
            "bonus_balance": g.bonus_balance, "created_at": iso(g.created_at)}


@router.get("/rules")
async def rules(ctx: Context = Depends(manage)):
    row = await svc.program(ctx.db, ctx.rid)
    await ctx.db.commit()
    return {k: getattr(row, k) for k in Rules.model_fields}


@router.put("/rules")
async def save_rules(data: Rules, ctx: Context = Depends(manage)):
    row = await svc.program(ctx.db, ctx.rid)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    await ctx.db.commit()
    return data


@router.get("")
async def list_guests(query: str = "", ctx: Context = Depends(manage)):
    visits = (select(SalesOrder.guest_id, func.count(SalesOrder.id).label("visits"),
                     func.sum(SalesOrder.total - SalesOrder.tip_amount).label("spent"),
                     func.max(SalesOrder.closed_at).label("last"))
              .where(SalesOrder.restaurant_id == ctx.rid, SalesOrder.status == "CLOSED", SalesOrder.guest_id.isnot(None))
              .group_by(SalesOrder.guest_id)).subquery()
    q = (select(LoyaltyGuest, visits.c.visits, visits.c.spent, visits.c.last)
         .outerjoin(visits, visits.c.guest_id == LoyaltyGuest.id).where(LoyaltyGuest.restaurant_id == ctx.rid))
    text = query.strip()
    if text:
        digits = "".join(c for c in text if c.isdigit())
        match = [LoyaltyGuest.name.ilike(f"%{text}%")]
        if digits:
            match.append(LoyaltyGuest.phone_key.contains(digits[-svc.PHONE_KEY_DIGITS:]))
        q = q.where(or_(*match))
    rows = (await ctx.db.execute(q.order_by(func.coalesce(visits.c.spent, 0).desc(), LoyaltyGuest.id.desc()).limit(PAGE))).all()
    total = (await ctx.db.execute(select(func.count(LoyaltyGuest.id)).where(LoyaltyGuest.restaurant_id == ctx.rid))).scalar()
    return {"currency": ctx.restaurant.currency, "total": total,
            "guests": [{**guest_json(g), "visits": v or 0, "spent": money(s or 0), "last_visit": iso(last)}
                       for g, v, s, last in rows]}


@router.post("")
async def create_guest(data: GuestIn, ctx: Context = Depends(manage)):
    await lock_operations(ctx.db, ctx.rid)
    key = svc.phone_key(data.phone)
    if key is None:
        raise HTTPException(status_code=400, detail="Укажите полный номер телефона")
    if (await ctx.db.execute(select(LoyaltyGuest.id).where(
            LoyaltyGuest.restaurant_id == ctx.rid, LoyaltyGuest.phone_key == key))).first():
        raise HTTPException(status_code=409, detail="Гость с этим телефоном уже есть")
    guest = await svc.remember(ctx.db, ctx.rid, data.phone, data.name)
    guest.birthday, guest.notes = data.birthday, data.notes
    await ctx.db.commit()
    return guest_json(guest)


@router.get("/{guest_id}")
async def get_guest(guest_id: int, ctx: Context = Depends(manage)):
    guest = await owned(ctx.db, LoyaltyGuest, guest_id, ctx.rid, "Гость")
    orders = (await ctx.db.execute(select(SalesOrder).where(SalesOrder.guest_id == guest.id)
                                   .order_by(SalesOrder.id.desc()).limit(50))).scalars().all()
    entries = (await ctx.db.execute(select(BonusEntry).where(BonusEntry.guest_id == guest.id)
                                    .order_by(BonusEntry.id.desc()).limit(100))).scalars().all()
    bookings = [b for b in (await ctx.db.execute(select(TableReservation).where(
        TableReservation.restaurant_id == ctx.rid, TableReservation.guest_phone.contains(guest.phone_key[-4:]))
        .order_by(TableReservation.id.desc()).limit(500))).scalars().all() if svc.phone_key(b.guest_phone) == guest.phone_key]
    favourites: dict[str, int] = {}
    for order in orders:
        for item in order.items:
            if order.status == "CLOSED" and item.status != "CANCELLED":
                favourites[item.name] = favourites.get(item.name, 0) + item.quantity
    return {**guest_json(guest), "currency": ctx.restaurant.currency,
            "favourites": sorted(favourites.items(), key=lambda kv: -kv[1])[:5],
            "orders": [{"id": o.id, "table_number": o.table_number, "status": o.status, "total": o.total,
                        "bonus_amount": o.bonus_amount, "opened_at": iso(o.opened_at)} for o in orders],
            "entries": [{"id": e.id, "kind": e.kind, "amount": e.amount, "order_id": e.order_id, "comment": e.comment,
                         "created_by": e.created_by, "created_at": iso(e.created_at)} for e in entries],
            "reservations": [{"id": b.id, "date": b.reservation_date, "time": b.start_time, "guests": b.guests_count,
                              "status": b.status} for b in bookings[:20]]}


@router.put("/{guest_id}")
async def update_guest(guest_id: int, data: GuestIn, ctx: Context = Depends(manage)):
    await lock_operations(ctx.db, ctx.rid)
    guest = await owned(ctx.db, LoyaltyGuest, guest_id, ctx.rid, "Гость")
    key = svc.phone_key(data.phone)
    if key is None:
        raise HTTPException(status_code=400, detail="Укажите полный номер телефона")
    if (await ctx.db.execute(select(LoyaltyGuest.id).where(
            LoyaltyGuest.restaurant_id == ctx.rid, LoyaltyGuest.phone_key == key, LoyaltyGuest.id != guest.id))).first():
        raise HTTPException(status_code=409, detail="Этот телефон записан у другого гостя")
    guest.phone, guest.phone_key = data.phone.strip(), key
    guest.name, guest.birthday, guest.notes = (data.name or "").strip() or None, data.birthday, data.notes
    await ctx.db.commit()
    return guest_json(guest)


@router.post("/{guest_id}/adjust")
async def adjust(guest_id: int, data: Adjust, ctx: Context = Depends(manage)):
    """Ручное начисление или списание с причиной: подарок, компенсация, исправление."""
    await lock_operations(ctx.db, ctx.rid)
    await owned(ctx.db, LoyaltyGuest, guest_id, ctx.rid, "Гость")
    guest = await svc.locked_guest(ctx.db, guest_id)
    if guest.bonus_balance + data.amount < 0:
        raise HTTPException(status_code=400, detail="Бонусов меньше, чем вы списываете")
    await svc.record(ctx.db, guest, "ADJUST", data.amount, ctx.user, comment=data.comment)
    audit.record(ctx.db, ctx.rid, ctx.user, "bonus", f"Бонусы гостя {guest.name or guest.phone}", data.amount, data.comment)
    await ctx.db.commit()
    return guest_json(guest)
