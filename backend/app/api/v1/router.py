from fastapi import APIRouter
from app.api.v1.restaurants import router as restaurants_router
from app.api.v1.categories import router as categories_router
from app.api.v1.dishes import router as dishes_router
from app.api.v1.media import router as media_router
from app.api.v1.kiosk import router as kiosk_router
from app.api.v1.translate import router as translate_router
from app.api.v1.auth import router as auth_router
from app.api.v1.delivery import router as delivery_router
from app.api.v1.reservations import router as reservations_router
from app.api.v1.backoffice import router as backoffice_router
from app.api.v1.guest import router as guest_router

api_router = APIRouter()
api_router.include_router(restaurants_router)
api_router.include_router(categories_router)
api_router.include_router(dishes_router)
api_router.include_router(media_router)
api_router.include_router(kiosk_router)
api_router.include_router(translate_router)
api_router.include_router(auth_router)
api_router.include_router(reservations_router)
api_router.include_router(backoffice_router)
api_router.include_router(delivery_router)
api_router.include_router(guest_router)
