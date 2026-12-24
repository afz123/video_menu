"""Журнал действий сотрудников."""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select

from app.api.v1.backoffice.deps import Context, access
from app.core.licensing import ModuleAccess
from app.models.operations import AuditLog
from app.services.operations.audit import ACTIONS
from app.services.operations.common import business_date, iso, period_bounds

router = APIRouter(prefix="/audit", tags=["Back Office: Audit"])
view = access(ModuleAccess.MENU, "manage_settings")   # у управляющего есть всегда
PAGE = 100


@router.get("")
async def journal(action: str = "", search: str = "", date_from: Optional[date] = None, date_to: Optional[date] = None,
                  before_id: Optional[int] = None, ctx: Context = Depends(view)):
    from datetime import datetime
    today = business_date(ctx.settings, datetime.utcnow())
    start, end = period_bounds(ctx.settings, date_from or today - timedelta(days=30), date_to or today)
    query = select(AuditLog).where(AuditLog.restaurant_id == ctx.rid, AuditLog.at >= start, AuditLog.at < end)
    if action:
        query = query.where(AuditLog.action == action)
    if search.strip():
        like = f"%{search.strip()}%"
        query = query.where(or_(AuditLog.user.ilike(like), AuditLog.text.ilike(like), AuditLog.reason.ilike(like)))
    if before_id:
        query = query.where(AuditLog.id < before_id)
    rows = (await ctx.db.execute(query.order_by(AuditLog.id.desc()).limit(PAGE + 1))).scalars().all()
    return {
        "actions": [{"id": key, "label": label} for key, label in ACTIONS.items()],
        "rows": [{"id": r.id, "at": iso(r.at), "user": r.user, "action": ACTIONS.get(r.action, r.action), "text": r.text,
                  "amount": r.amount, "reason": r.reason} for r in rows[:PAGE]],
        "has_more": len(rows) > PAGE}
