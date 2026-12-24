"""API операционного контура: /backoffice/{slug}/..."""
from fastapi import APIRouter

from app.api.v1.backoffice.analytics import router as analytics_router
from app.api.v1.backoffice.finance import router as finance_router
from app.api.v1.backoffice.inventory import router as inventory_router
from app.api.v1.backoffice.pos import router as pos_router

router = APIRouter(prefix="/backoffice/{slug}")
router.include_router(pos_router)
router.include_router(inventory_router)
router.include_router(finance_router)
router.include_router(analytics_router)
