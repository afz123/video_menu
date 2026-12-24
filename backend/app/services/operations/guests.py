"""Гости, которых узнают по телефону, и бонусы: начисление, списание, возврат."""
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.licensing import ModuleAccess, module_enabled
from app.models.operations import BonusEntry, GuestProgramSettings, LoyaltyGuest, SalesOrder
from app.models.restaurant import Restaurant
from app.services.operations.common import ZERO, lock_operations, money

PHONE_KEY_DIGITS = 9


def phone_key(phone: Optional[str]) -> Optional[str]:
    """Последние 9 цифр: «+992 90 123 45 67» и «90 123 45 67» — один гость. Короткий номер не ключ."""
    digits = "".join(c for c in phone or "" if c.isdigit())
    return digits[-PHONE_KEY_DIGITS:] if len(digits) >= PHONE_KEY_DIGITS else None


async def program(db: AsyncSession, restaurant_id: int) -> GuestProgramSettings:
    found = await db.get(GuestProgramSettings, restaurant_id)
    if found is None:
        await lock_operations(db, restaurant_id)
        found = await db.get(GuestProgramSettings, restaurant_id, populate_existing=True)
    if found is None:
        found = GuestProgramSettings(
            restaurant_id=restaurant_id, bonus_earn_percent=Decimal(5), bonus_max_spend_percent=Decimal(30),
            delivery_enabled=True, pickup_enabled=True, delivery_fee=ZERO, delivery_min_total=ZERO)
        db.add(found)
        await db.flush()
    return found


async def remember(db: AsyncSession, restaurant_id: int, phone: str, name: Optional[str] = None) -> Optional[LoyaltyGuest]:
    """Находит гостя по телефону или заводит нового. Вызывать под lock_operations: телефон уникален."""
    key = phone_key(phone)
    if key is None:
        return None
    guest = (await db.execute(select(LoyaltyGuest).where(
        LoyaltyGuest.restaurant_id == restaurant_id, LoyaltyGuest.phone_key == key))).scalar_one_or_none()
    if guest is None:
        guest = LoyaltyGuest(restaurant_id=restaurant_id, phone=phone.strip()[:32], phone_key=key,
                             name=(name or "").strip()[:128] or None, bonus_balance=ZERO)
        db.add(guest)
        await db.flush()
    elif name and not guest.name:
        guest.name = name.strip()[:128]
    return guest


async def locked_guest(db: AsyncSession, guest_id: int) -> LoyaltyGuest:
    return await db.get(LoyaltyGuest, guest_id, populate_existing=True)


async def bonus_limit(db: AsyncSession, order: SalesOrder) -> Decimal:
    """Сколько бонусов можно списать: не больше баланса и разрешённой доли счёта."""
    if order.guest_id is None:
        return ZERO
    rules, guest = await program(db, order.restaurant_id), await locked_guest(db, order.guest_id)
    share = money((order.subtotal - order.discount_amount) * rules.bonus_max_spend_percent / 100)
    return max(ZERO, min(share, guest.bonus_balance if guest else ZERO))


async def check_bonus(db: AsyncSession, order: SalesOrder) -> None:
    """Между списанием и оплатой счёт мог уменьшиться, а бонусы — уйти на другой счёт."""
    if order.bonus_amount and order.bonus_amount > await bonus_limit(db, order):
        raise HTTPException(status_code=409, detail="Бонусов к списанию стало больше, чем можно. Укажите сумму заново.")


async def record(db: AsyncSession, guest: LoyaltyGuest, kind: str, amount: Decimal, user: str,
                 order_id: Optional[int] = None, comment: Optional[str] = None) -> None:
    if amount:
        guest.bonus_balance = money(guest.bonus_balance + amount)
        db.add(BonusEntry(restaurant_id=guest.restaurant_id, guest_id=guest.id, order_id=order_id, kind=kind,
                          amount=money(amount), comment=comment, created_by=user))


async def settle(db: AsyncSession, order: SalesOrder, user: str) -> None:
    """Списывает использованные бонусы и начисляет новые с денег за блюда: без чаевых и доставки."""
    restaurant = await db.get(Restaurant, order.restaurant_id)
    if order.guest_id is None or not module_enabled(restaurant, ModuleAccess.LOYALTY):
        return
    guest = await locked_guest(db, order.guest_id)
    if guest is None:
        return
    rules = await program(db, order.restaurant_id)
    await record(db, guest, "SPEND", -order.bonus_amount, user, order.id)
    paid = order.total - order.tip_amount - order.delivery_fee
    await record(db, guest, "EARN", money(max(ZERO, paid) * rules.bonus_earn_percent / 100), user, order.id)


async def revert_part(db: AsyncSession, order: SalesOrder, user: str, unspent: Decimal, paid_before: Decimal,
                      paid_after: Decimal) -> None:
    """Возврат части счёта: лишнее списание возвращается, начисление уменьшается вместе с оплатой."""
    guest = await locked_guest(db, order.guest_id) if order.guest_id else None
    if guest is None:
        return
    earned = money((await db.execute(select(func.coalesce(func.sum(BonusEntry.amount), 0)).where(
        BonusEntry.order_id == order.id, BonusEntry.kind == "EARN"))).scalar())
    kept = money(earned * max(ZERO, paid_after) / paid_before) if paid_before > 0 else ZERO
    await record(db, guest, "SPEND", unspent, user, order.id, "Возврат части счёта")
    await record(db, guest, "EARN", kept - earned, user, order.id, "Возврат части счёта")


async def revert(db: AsyncSession, order: SalesOrder, user: str) -> None:
    """Возврат счёта возвращает списанное и забирает начисленное."""
    if order.guest_id is None:
        return
    moved = (await db.execute(select(func.coalesce(func.sum(BonusEntry.amount), 0))
                              .where(BonusEntry.order_id == order.id))).scalar()
    guest = await locked_guest(db, order.guest_id)
    if guest is not None:
        await record(db, guest, "REVERT", -money(moved), user, order.id, "Возврат счёта")
