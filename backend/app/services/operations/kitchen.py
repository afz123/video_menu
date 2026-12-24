"""Сводка кухни: что готовить впрок, что портится, чего не хватает и что привезут. Без цен — её видят повара."""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.licensing import ModuleAccess, module_enabled
from app.models.dish import Dish
from app.models.operations import BackofficeSettings, Ingredient, PurchaseOrder, StockBalance
from app.models.restaurant import Restaurant
from app.services.operations.analytics import purchase_plan
from app.services.operations.common import business_date
from app.services.operations.orders import localized
from app.services.operations.stock import expiring

URGENT_DAYS = 2


async def board(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings) -> dict:
    rid, today = restaurant.id, business_date(cfg, datetime.utcnow())
    stopped = (await db.execute(select(Dish).where(Dish.restaurant_id == rid, Dish.is_available.is_(False)).order_by(Dish.id))).scalars().all()
    out = {"stopped": [{"dish_id": d.id, "name": localized(d.name_translations, restaurant.default_locale)} for d in stopped],
           "prepare": [], "expiring": [], "running_out": [], "arriving": [], "has_stock": module_enabled(restaurant, ModuleAccess.INVENTORY)}
    if not out["has_stock"]:
        return out
    # Заготовки, которые ведут остатком. Полуфабрикат «списывать сразу» на складе не лежит
    for name, unit, minimum, have in (await db.execute(
            select(Ingredient.name, Ingredient.unit, Ingredient.min_stock, func.coalesce(func.sum(StockBalance.quantity), 0))
            .outerjoin(StockBalance, StockBalance.ingredient_id == Ingredient.id)
            .where(Ingredient.restaurant_id == rid, Ingredient.kind == "semi", Ingredient.is_active.is_(True),
                   Ingredient.auto_expand.is_(False), Ingredient.min_stock > 0)
            .group_by(Ingredient.id, Ingredient.name, Ingredient.unit, Ingredient.min_stock).order_by(Ingredient.name))).all():
        if have < minimum:
            out["prepare"].append({"name": name, "unit": unit, "stock": have, "quantity": minimum - have})
    out["expiring"] = [{k: x[k] for k in ("name", "unit", "quantity", "days_left")} | {"expires_at": x["expires_at"].isoformat()}
                       for x in await expiring(db, rid, today, cfg.expiry_alert_days)]
    out["running_out"] = [{"name": p["name"], "unit": p["unit"], "stock": p["stock"], "days_left": p["days_left"]}
                          for p in await purchase_plan(db, rid, cfg)
                          if p["stock"] <= 0 or (p["days_left"] is not None and p["days_left"] < URGENT_DAYS)]
    for p in (await db.execute(select(PurchaseOrder).where(
            PurchaseOrder.restaurant_id == rid, PurchaseOrder.status.in_(["SENT", "PARTIAL"]), PurchaseOrder.expected_date <= today)
            .order_by(PurchaseOrder.expected_date))).scalars().all():
        out["arriving"].append({"supplier": p.supplier.name, "late_days": (today - p.expected_date).days,
                                "items": [f"{l.ingredient.name} {(l.quantity - l.received_quantity).normalize():f} {l.ingredient.unit}"
                                          for l in p.lines if l.quantity > l.received_quantity]})
    return out
