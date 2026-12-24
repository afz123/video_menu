"""API операционного контура: /backoffice/{slug}/..."""
from fastapi import APIRouter

from app.api.v1.backoffice.analytics import router as analytics_router
from app.api.v1.backoffice.audit import router as audit_router
from app.api.v1.backoffice.delivery import router as delivery_router
from app.api.v1.backoffice.finance import router as finance_router
from app.api.v1.backoffice.guests import router as guests_router
from app.api.v1.backoffice.inventory import router as inventory_router
from app.api.v1.backoffice.overview import router as overview_router
from app.api.v1.backoffice.pos import router as pos_router
from app.api.v1.backoffice.reports import router as reports_router
from app.api.v1.backoffice.suppliers import router as suppliers_router
from app.api.v1.backoffice.team import router as team_router

router = APIRouter(prefix="/backoffice/{slug}")
router.include_router(overview_router)
router.include_router(pos_router)
router.include_router(inventory_router)
router.include_router(finance_router)
router.include_router(analytics_router)
router.include_router(team_router)
router.include_router(suppliers_router)
router.include_router(reports_router)
router.include_router(guests_router)
router.include_router(delivery_router)
router.include_router(audit_router)
