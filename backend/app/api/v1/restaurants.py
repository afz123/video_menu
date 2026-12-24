import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException, Body, BackgroundTasks, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload
from datetime import datetime
from typing import List, Dict, Any, Literal, Optional
from pydantic import BaseModel

logger = logging.getLogger("video_menu.restaurants")

from app.core.config import settings, DEFAULT_UI_CONFIG
from sqlalchemy.orm.attributes import flag_modified
from app.core import rate_limit
from app.core.database import get_db
from app.core.security import (
    get_current_admin,
    check_permission,
    check_restaurant_access,
    check_new_password,
    hash_password_async,
    generate_table_signature,
    verify_table_signature
)
from app.core.business_engine import resolve_restaurant_engine_config
from app.models.restaurant import Restaurant
from app.models.category import Category
from app.models.dish import Dish
from app.models.media import MediaAsset
from app.models.service_request import ServiceRequest
from app.models.admin_user import AdminUser
from app.models.reservation import DiningTable
from app.models.operations import BackofficeSettings, DishProduction, Ingredient, RecipeLine, UsageCounter
from app.schemas.restaurant import RestaurantCreate, RestaurantUpdate, RestaurantResponse, TelegramSettingsResponse
from sqlalchemy import text
from app.services import table_cart
from app.services.telegram_service import TelegramService, is_table
from app.schemas.service_request import (
    KitchenStatusUpdate,
    ServiceRequestCreate,
    ServiceRequestResponse,
    ServiceRequestStatusUpdate
)
from app.core.licensing import require_module, module_enabled, ModuleAccess, DEFAULT_MODULES
from app.services.operations import kitchen, orders as order_service
from app.services.operations.common import business_date, get_settings, iso, lock_operations, restaurant_now

from app.api.v1.auth import set_manager_password
from app.services.operations import audit

router = APIRouter(prefix="/restaurants", tags=["Restaurants"])

async def find_restaurant_by_slug(slug: str, db: AsyncSession, options=None) -> Optional[Restaurant]:
    """Find restaurant by active slug or historic alias (preserves printed table QRs)"""
    query = select(Restaurant).where(Restaurant.slug == slug)
    if options:
        query = query.options(*options)
    res = await db.execute(query)
    rest = res.scalar_one_or_none()
    if rest:
        return rest

    # Fast indexed search in historic old_slugs JSON array without full-table LIKE scan
    bind = db.bind
    is_postgres = bind and "postgresql" in bind.dialect.name
    try:
        if is_postgres:
            from sqlalchemy import cast
            from sqlalchemy.dialects.postgresql import JSONB
            alias_query = select(Restaurant).where(cast(Restaurant.old_slugs, JSONB).contains([slug]))
        else:
            alias_query = select(Restaurant).where(
                text("EXISTS (SELECT 1 FROM json_each(restaurants.old_slugs) WHERE json_each.value = :slug)")
            ).params(slug=slug)

        if options:
            alias_query = alias_query.options(*options)
        alias_res = await db.execute(alias_query)
        r = alias_res.scalars().first()
        if r:
            return r
    except Exception:
        pass

    # Safety fallback
    fallback_query = select(Restaurant)
    if options:
        fallback_query = fallback_query.options(*options)
    all_res = await db.execute(fallback_query)
    for r in all_res.scalars().all():
        if r.old_slugs and isinstance(r.old_slugs, list) and slug in r.old_slugs:
            return r

    return None

@router.get("", response_model=List[RestaurantResponse])
async def list_restaurants(current_admin: Any = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    """Владелец сети видит все заведения, сотрудник — только своё."""
    query = select(Restaurant).order_by(Restaurant.id)
    if current_admin.role != "superadmin":
        query = query.where(Restaurant.id == current_admin.restaurant_id)
    return (await db.execute(query)).scalars().all()

@router.post("", response_model=RestaurantResponse)
async def create_restaurant(
    data: RestaurantCreate,
    current_admin: Any = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    # Филиал создаёт владелец сети: управляющий привязан к своему ресторану и новым управлять не сможет
    if getattr(current_admin, "role", None) != "superadmin":
        raise HTTPException(status_code=403, detail="Новое заведение создаёт только владелец сети")
    existing = await db.execute(select(Restaurant).where(Restaurant.slug == data.slug))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ресторан с таким slug уже существует")

    rest_dict = data.model_dump(exclude={"admin_password", "admin_username"})
    ui_cfg = rest_dict.pop("ui_config", None)
    if ui_cfg:
        theme = rest_dict.get("theme_config") or {}
        theme["ui_config"] = ui_cfg
        rest_dict["theme_config"] = theme

    # У нового заведения QR-коды сразу подписаны, поэтому придуманный номер стола не принимаем
    theme = dict(rest_dict.get("theme_config") or {})
    ui = {**DEFAULT_UI_CONFIG, **(theme.get("ui_config") or {})}
    ui["service_bar"] = {**DEFAULT_UI_CONFIG["service_bar"], "table_check": "known", **((theme.get("ui_config") or {}).get("service_bar") or {})}
    rest_dict["theme_config"] = {**theme, "ui_config": ui}

    password_hash = await hash_password_async(check_new_password(data.admin_password)) if data.admin_password else None
    restaurant = Restaurant(**rest_dict)

    db.add(restaurant)
    await db.commit()
    await db.refresh(restaurant)

    if data.admin_password:
        mgr_username = data.admin_username.strip() if data.admin_username and data.admin_username.strip() else f"manager_{restaurant.slug}"
        # Проверяем уникальность логина управляющего
        existing_user = await db.execute(select(AdminUser).where(AdminUser.username == mgr_username))
        if existing_user.scalar_one_or_none():
            mgr_username = f"{mgr_username}_{restaurant.id}"

        mgr_user = AdminUser(
            username=mgr_username,
            password_hash=password_hash,
            role="manager",
            restaurant_id=restaurant.id,
            is_active=True
        )
        db.add(mgr_user)
        await db.commit()

    return restaurant

@router.get("/{slug}", response_model=RestaurantResponse)
async def get_restaurant(slug: str, db: AsyncSession = Depends(get_db)):
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    return restaurant

@router.put("/{slug}", response_model=RestaurantResponse)
async def update_restaurant(
    slug: str,
    data: RestaurantUpdate,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")

    # If updating slug, preserve old slug in old_slugs to avoid 404 on printed QRs
    if data.slug and data.slug != restaurant.slug:
        existing = await db.execute(select(Restaurant).where(Restaurant.slug == data.slug))
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Ресторан с таким URL-slug уже существует")
        
        old_slugs_list = list(restaurant.old_slugs or [])
        if restaurant.slug not in old_slugs_list:
            old_slugs_list.append(restaurant.slug)
        restaurant.old_slugs = old_slugs_list
        restaurant.slug = data.slug

    update_dict = data.model_dump(exclude_unset=True)
    update_dict.pop("slug", None) # already handled above
    if "admin_password" in update_dict:
        raw_pwd = update_dict.pop("admin_password")
        if raw_pwd and raw_pwd.strip():
            if getattr(current_admin, "role", None) not in ("superadmin", "manager"):
                raise HTTPException(status_code=403, detail="Пароль управляющего меняет только управляющий")
            await set_manager_password(db, restaurant, check_new_password(raw_pwd))
            audit.record(db, restaurant.id, audit.user_name(current_admin), "staff", "Сменил пароль управляющего")

    # Форма не знает сохранённый токен и присылает пустое поле: это «не менять». Удаление — явный null
    for secret in ("telegram_bot_token", "telegram_chat_id"):
        value = update_dict.get(secret)
        if isinstance(value, str):
            update_dict[secret] = value.strip()
            if not update_dict[secret]:
                update_dict.pop(secret)

    if "ui_config" in update_dict:
        ui_cfg = update_dict.pop("ui_config")
        current_theme = dict(restaurant.theme_config or {})
        current_theme["ui_config"] = ui_cfg
        restaurant.theme_config = current_theme
        flag_modified(restaurant, "theme_config")

    # Коммерческие модули разрешено переключать ТОЛЬКО владельцу платформы (superadmin)
    admin_role = getattr(current_admin, "role", "manager")
    if "enabled_modules" in update_dict:
        if admin_role != "superadmin":
            update_dict.pop("enabled_modules", None)
            logger.warning(
                f"IDOR SECURITY: Manager of restaurant {restaurant.id} "
                f"attempted unauthorized mutation of enabled_modules!"
            )

    changed = [key for key, value in update_dict.items() if getattr(restaurant, key, None) != value]
    for key, value in update_dict.items():
        if key in changed and key in ("service_charge_percent", "currency"):
            changed[changed.index(key)] = f"{key}: {getattr(restaurant, key)} → {value}"
        setattr(restaurant, key, value)
    if changed:
        audit.record(db, restaurant.id, audit.user_name(current_admin), "settings", f"Заведение: {', '.join(changed)}")

    if admin_role == "superadmin" and "enabled_modules" in update_dict:
        flag_modified(restaurant, "enabled_modules")

    if "call_types_enabled" in update_dict:
        flag_modified(restaurant, "call_types_enabled")

    await db.commit()
    await db.refresh(restaurant)
    return restaurant

@router.put("/{slug}/theme")
async def update_restaurant_theme(
    slug: str,
    theme_config: Dict[str, Any] = Body(...),
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")
    
    restaurant.theme_config = theme_config
    flag_modified(restaurant, "theme_config")
    await db.commit()
    return {"status": "success", "theme_config": restaurant.theme_config}

@router.put("/{slug}/ui-config")
async def update_restaurant_ui_config(
    slug: str,
    ui_config: Dict[str, Any] = Body(...),
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")
    
    current_theme = dict(restaurant.theme_config or {})
    current_theme["ui_config"] = ui_config
    restaurant.theme_config = current_theme
    flag_modified(restaurant, "theme_config")
    await db.commit()
    await db.refresh(restaurant)
    return {
        "status": "success",
        "ui_config": (restaurant.theme_config or {}).get("ui_config", DEFAULT_UI_CONFIG)
    }

@router.get("/{slug}/full-menu")
async def get_restaurant_full_menu(
    slug: str,
    include_unavailable: bool = False,
    table: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Optimized single-query tree endpoint delivering the complete localized menu.
    Includes badges, modifiers, pairings, dayparting schedules, and white-label business engine.
    """
    options = [
        selectinload(Restaurant.categories)
        .selectinload(Category.dishes)
        .selectinload(Dish.media),
        selectinload(Restaurant.dining_tables)
    ]
    restaurant = await find_restaurant_by_slug(slug, db, options=options)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    
    categories_data = []
    for cat in sorted(restaurant.categories, key=lambda c: c.display_order):
        if not include_unavailable and not cat.is_active:
            continue
        
        dishes_list = []
        for dish in sorted(cat.dishes, key=lambda d: d.display_order):
            if not include_unavailable and not dish.is_available:
                continue

            media_info = None
            if dish.media:
                media_info = {
                    "id": dish.media.id,
                    "status": dish.media.status,
                    "lqip": dish.media.poster_lqip_url,
                    "poster": dish.media.poster_hd_url,
                    "video_mobile": dish.media.video_mobile_url,
                    "video_kiosk": dish.media.video_kiosk_url,
                    "duration": dish.media.duration_seconds
                }

            dishes_list.append({
                "id": dish.id,
                "name": dish.name_translations,
                "description": dish.description_translations or {},
                "price": float(dish.price),
                "currency": dish.currency or restaurant.currency or "TJS",
                "weight": dish.weight_info,
                "calories": dish.calories_info,
                "allergens": dish.allergens or [],
                "badges": dish.badges or [],
                "modifiers": dish.modifiers or [],
                "pairings": dish.pairings or [],
                "is_available": dish.is_available,
                "display_order": dish.display_order,
                "category_id": dish.category_id,
                "media": media_info
            })

        categories_data.append({
            "id": cat.id,
            "name": cat.name_translations,
            "icon": cat.icon,
            "display_order": cat.display_order,
            "is_active": cat.is_active,
            "schedule_start": cat.schedule_start,
            "schedule_end": cat.schedule_end,
            "daypart": cat.daypart or "all",
            "dishes": dishes_list
        })

    # Местное время нужно телефону гостя: по нему раздел открыт или закрыт, даже когда меню взято из кеша
    local_now = await restaurant_now(db, restaurant.id)

    # White-Label engine config resolution
    engine_config = resolve_restaurant_engine_config(restaurant.theme_config)

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "slug": restaurant.slug,
            "old_slugs": restaurant.old_slugs or [],
            "tagline": restaurant.tagline,
            "description": restaurant.description,
            "currency": restaurant.currency or "TJS",
            "call_types_enabled": restaurant.call_types_enabled or ["waiter", "bill", "sommelier", "hookah", "admin"],
            "enabled_modules": restaurant.enabled_modules or DEFAULT_MODULES,
            "service_charge_percent": restaurant.service_charge_percent if restaurant.service_charge_percent is not None else 10.0,
            "telegram_enabled": bool(restaurant.telegram_enabled),
            "theme": restaurant.theme_config or {},
            "ui_config": (restaurant.theme_config or {}).get("ui_config", DEFAULT_UI_CONFIG),
            "engine_config": engine_config,
            "supported_locales": restaurant.supported_locales or ["ru", "en", "tj"],
            "default_locale": restaurant.default_locale or "ru",
            "utc_offset_minutes": round((local_now - datetime.utcnow()).total_seconds() / 60),
            "table_number": table.strip() if table else None,
            "available_tables": [t.table_number for t in getattr(restaurant, "dining_tables", []) if t.is_active]
        },
        "categories": categories_data
    }

# -------------------------------------------------------------
# Table Cryptographic Verification & White-Label Config
# -------------------------------------------------------------

@router.get("/{slug}/table-signature")
async def get_table_signature(
    slug: str,
    table: str,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """Generates an HMAC-SHA256 signature for a specific table (restaurant admin only)."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    check_restaurant_access(current_admin, restaurant.id)
    sig = generate_table_signature(restaurant.id, table.strip())
    return {
        "restaurant_id": restaurant.id,
        "table_number": table.strip(),
        "signature": sig,
        "signed_url": f"/menu/{slug}?table={table.strip()}&sign={sig}"
    }

@router.get("/{slug}/table-signatures")
async def get_table_signatures(
    slug: str,
    count: Optional[int] = 50,
    tables: Optional[str] = None,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """Batch-generates HMAC signatures for QR printing (restaurant admin only)."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    check_restaurant_access(current_admin, restaurant.id)

    table_list = []
    if tables:
        table_list = [t.strip() for t in tables.split(",") if t.strip()]
    else:
        table_list = [str(i) for i in range(1, max(1, min(100, count or 50)) + 1)]

    results = []
    for t in table_list:
        sig = generate_table_signature(restaurant.id, t)
        results.append({
            "table_number": t,
            "signature": sig,
            "signed_url": f"/menu/{slug}?table={t}&sign={sig}"
        })
    return results

@router.get("/{slug}/engine-config")
async def get_restaurant_engine_config(
    slug: str,
    db: AsyncSession = Depends(get_db)
):
    """Returns resolved White-Label configuration for dynamic UI rendering."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    return resolve_restaurant_engine_config(restaurant.theme_config)

# -------------------------------------------------------------
# Smart Table Service (Call Waiter, Request Bill, Guest Orders)
# -------------------------------------------------------------

def waiter_call_cooldown_seconds(ui_config: Dict[str, Any]) -> int:
    """Пауза между повторными вызовами из ui_config.kitchen_pacing; 0 — защита выключена."""
    pacing = ui_config.get("kitchen_pacing") or {}
    if pacing.get("enable_waiter_call_cooldown") is False:
        return 0
    default = DEFAULT_UI_CONFIG["kitchen_pacing"]["cooldown_seconds"]
    try:
        seconds = int(pacing.get("cooldown_seconds") or default)
    except (TypeError, ValueError):
        return default
    return min(seconds, 3600) if seconds > 0 else default


async def is_known_table(db: AsyncSession, restaurant_id: int, table: str) -> bool:
    """Стол есть на схеме. Пустая схема ничего не доказывает, поэтому номер принимаем."""
    tables = set((await db.execute(select(DiningTable.table_number).where(DiningTable.restaurant_id == restaurant_id))).scalars().all())
    return not tables or table in tables


async def refuse_closed_categories(db: AsyncSession, restaurant: Restaurant, cart: List[Dict[str, Any]]) -> None:
    ids = {dish_id for dish_id, _ in map(order_service.cart_ref, cart) if dish_id}
    if not ids:
        return
    now = (await restaurant_now(db, restaurant.id)).strftime("%H:%M")
    rows = (await db.execute(select(Dish.name_translations, Category.schedule_start, Category.schedule_end)
                             .join(Category, Category.id == Dish.category_id)
                             .where(Dish.restaurant_id == restaurant.id, Dish.id.in_(ids)))).all()
    for names, start, end in rows:
        if not order_service.in_hours(start, end, now):
            raise HTTPException(status_code=409, detail=f"«{order_service.localized(names, restaurant.default_locale)}» подают с {start} до {end}. Уберите блюдо из заказа.")


CALL_KINDS = {"call_waiter": "waiter", "call_sommelier": "sommelier", "call_hookah": "hookah", "call_admin": "admin",
              "request_bill_card": "bill", "request_bill_cash": "bill"}


@router.post("/{slug}/service-requests", response_model=ServiceRequestResponse)
async def create_service_request(
    slug: str,
    data: ServiceRequestCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    # Commercial License Feature-Gating & UI Config Validation
    ui_cfg = restaurant.ui_config or {}
    cart_cfg = ui_cfg.get("cart", {})

    if data.request_type in ("order", "repeat_order"):
        require_module(restaurant, ModuleAccess.ORDERING)
        if cart_cfg.get("wishlist_only_mode") is True or cart_cfg.get("allow_self_ordering") is False:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Прямой заказ отключен ресторатором. Корзина работает в режиме просмотра и выбора."
            )
    else:
        require_module(restaurant, ModuleAccess.SERVICE_DISPATCH)
        kind = CALL_KINDS.get(data.request_type)
        if kind and restaurant.call_types_enabled is not None and kind not in restaurant.call_types_enabled:
            raise HTTPException(status_code=403, detail="Этот вызов ресторан не принимает. Позовите официанта.")

    normalized_table = data.table_number.strip()

    # Гость не может завалить кухню и смену заявками. Предел на адрес высокий: весь зал сидит за одним Wi-Fi
    too_many = "Слишком много запросов подряд. Подождите несколько минут или позовите официанта."
    rate_limit.limit(f"guest:{rate_limit.client_address(request)}", rate_limit.ADDRESS_REQUESTS, rate_limit.GUEST_WINDOW, too_many)
    rate_limit.limit(f"table:{restaurant.id}:{normalized_table}", rate_limit.TABLE_REQUESTS, rate_limit.GUEST_WINDOW, too_many)

    table_check = (ui_cfg.get("service_bar") or {}).get("table_check") or DEFAULT_UI_CONFIG["service_bar"]["table_check"]
    if table_check == "known" and not data.table_token and not await is_known_table(db, restaurant.id, normalized_table):
        raise HTTPException(status_code=404, detail=f"Стола {normalized_table} нет. Проверьте номер или отсканируйте QR-код на столе.")

    # Anti-spoofing table signature verification: enforce when configured or when token is passed
    if settings.ENFORCE_TABLE_SIGNATURE or table_check == "signed" or data.table_token:
        if not data.table_token or not verify_table_signature(restaurant.id, normalized_table, data.table_token):
            logger.warning(
                f"SECURITY ALERT: Spoofing attempt blocked for restaurant {restaurant.id}, "
                f"table {normalized_table}, provided token: {data.table_token}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Вызов заблокирован: недействительная цифровая подпись стола. Требуется скан оригинального QR-кода столика заведения."
            )

    # Anti-spam: пауза между повторными вызовами настраивается рестораном
    cooldown = waiter_call_cooldown_seconds(ui_cfg)
    if data.request_type not in ("order", "repeat_order") and cooldown > 0:
        from datetime import datetime, timedelta
        cutoff = datetime.utcnow() - timedelta(seconds=cooldown)
        recent_req = await db.execute(
            select(ServiceRequest).where(
                ServiceRequest.restaurant_id == restaurant.id,
                ServiceRequest.table_number == normalized_table,
                ServiceRequest.request_type == data.request_type,
                ServiceRequest.status == "PENDING",
                ServiceRequest.created_at >= cutoff
            )
        )
        if recent_req.scalars().first():
            raise HTTPException(
                status_code=429,
                detail="Официант уже уведомлен о вашем вызове и направляется к вашему столу!"
            )

    is_order = data.request_type in ("order", "repeat_order") and bool(data.cart_items)
    use_pos = is_order and order_service.module_enabled(restaurant, ModuleAccess.POS)
    if use_pos or data.client_key or data.whole_table:
        # Общий порядок блокировок «учёт, затем блюда» — такой же, как при оплате счёта
        await lock_operations(db, restaurant.id)
    if data.client_key:
        # Двойное нажатие или повтор после обрыва связи: гость получает уже принятый заказ
        sent = (await db.execute(select(ServiceRequest).where(
            ServiceRequest.restaurant_id == restaurant.id, ServiceRequest.client_key == data.client_key))).scalar_one_or_none()
        if sent:
            return sent

    cart, taken = data.cart_items or [], []
    if is_order:
        if data.whole_table and (not data.table_token or cart_cfg.get("show_table_cart") is False):
            raise HTTPException(status_code=403, detail="Заказ всего стола отправляют после скана QR-кода на столе")
        cart, taken = await table_cart.collect(db, restaurant.id, normalized_table, data.guest_session_id, cart, data.whole_table)

    # Завтрак вечером кухня не приготовит, даже если гость открыл меню утром
    if is_order and (ui_cfg.get("header") or {}).get("apply_category_schedule") is not False:
        await refuse_closed_categories(db, restaurant, cart)

    # Stop-list validation with row-level locking (P0: 1.2 Race Condition fix)
    if data.request_type in ("order", "repeat_order") and data.cart_items:
        dish_ids = [dish_id for dish_id, is_pairing in map(order_service.cart_ref, cart) if dish_id and not is_pairing]
        if dish_ids:
            query = select(Dish).where(
                Dish.restaurant_id == restaurant.id,
                Dish.id.in_(dish_ids)
            )
            # Use transactional row-level lock on PostgreSQL
            bind = db.bind
            if bind and "postgresql" in bind.dialect.name:
                query = query.with_for_update()

            res = await db.execute(query)
            locked_dishes = {d.id: d for d in res.scalars().all()}
            stopped_names = [
                d.name_translations.get("ru", str(d.id))
                for d_id, d in locked_dishes.items()
                if not d.is_available
            ]
            if stopped_names:
                raise HTTPException(
                    status_code=409,
                    detail=f"Позиция только что встала на стоп: {', '.join(stopped_names)}. Пожалуйста, обновите выбор."
                )

    # Цены и названия берутся из меню, а не из запроса гостя, даже когда модуль кассы выключен
    priced_cart = await order_service.price_cart(db, restaurant, cart)
    cart_items = order_service.public_cart(priced_cart)
    subtotal = float(sum(line["_price"] * line["quantity"] for line in priced_cart))

    # Проверка активности финансового модуля
    modules = restaurant.enabled_modules if restaurant.enabled_modules is not None else DEFAULT_MODULES
    has_finance = ModuleAccess.GUEST_FINANCE in modules

    svc_percent = float(order_service.service_percent(restaurant))
    svc_charge = subtotal * (svc_percent / 100.0) if subtotal > 0 else 0.0
    
    tip_pct = float(data.tip_percent or 0.0) if has_finance else 0.0
    tip_amt = float(data.tip_amount or 0.0) if has_finance else 0.0
    if has_finance and not tip_amt and tip_pct > 0 and subtotal > 0:
        tip_amt = subtotal * (tip_pct / 100.0)
    elif has_finance and tip_amt > 0 and not tip_pct and subtotal > 0:
        tip_pct = round((tip_amt / subtotal) * 100.0, 1)
    if tip_amt and tip_amt > subtotal * float(order_service.MAX_GUEST_TIP_PERCENT) / 100 + 0.01:
        raise HTTPException(status_code=400, detail="Чаевые больше суммы заказа. Проверьте сумму.")
        
    grand_total = subtotal + svc_charge + tip_amt

    req = ServiceRequest(
        restaurant_id=restaurant.id,
        table_number=normalized_table,
        request_type=data.request_type,
        guest_session_id=data.guest_session_id,
        table_signature=data.table_token,
        client_key=data.client_key,
        guest_comment="; ".join(filter(None, [data.guest_comment, f"Заказ стола с телефонов: {len(taken) + 1}" if taken else None])) or None,
        cart_items=cart_items,
        subtotal_amount=round(subtotal, 2),
        service_charge_amount=round(svc_charge, 2),
        tip_percent=round(tip_pct, 1),
        tip_amount=round(tip_amt, 2),
        total_amount=round(grand_total, 2),
        currency=restaurant.currency or "TJS",
        nps_score=data.nps_score,
        status="PENDING"
    )
    db.add(req)
    if use_pos or taken:
        await db.flush()
        table_cart.remember_request(taken, req.id)
    if use_pos:
        await order_service.add_ticket(db, restaurant, req, priced_cart, "QR")
    await db.commit()
    await db.refresh(req)

    # Telegram alerts dispatch via FastAPI BackgroundTasks
    if restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        try:
            # High-priority alert if low NPS rating (1-3 stars)
            if data.nps_score is not None and int(data.nps_score) <= 3:
                background_tasks.add_task(
                    TelegramService.notify_low_nps_alert,
                    bot_token=restaurant.telegram_bot_token,
                    chat_id=restaurant.telegram_chat_id,
                    restaurant_name=restaurant.name,
                    table_number=req.table_number,
                    nps_score=int(data.nps_score),
                    guest_comment=data.guest_comment
                )

            background_tasks.add_task(
                TelegramService.notify_service_request,
                bot_token=restaurant.telegram_bot_token,
                chat_id=restaurant.telegram_chat_id,
                restaurant_name=restaurant.name,
                table_number=req.table_number,
                request_type=req.request_type,
                guest_comment=req.guest_comment,
                cart_items=req.cart_items,
                service_charge_percent=svc_percent,
                restaurant_currency=restaurant.currency or "TJS",
                tip_amount=tip_amt,
                request_id=req.id
            )
        except Exception as e:
            logger.error(f"Failed to queue telegram notification: {e}")

    return req

class UsageEvent(BaseModel):
    event: Literal["menu_open", "kiosk_session", "kiosk_qr"]


@router.post("/{slug}/usage", status_code=204)
async def count_usage(slug: str, data: UsageEvent, request: Request, db: AsyncSession = Depends(get_db)):
    """Счётчик открытий меню и касаний киоска для обзора. Кто открыл — не сохраняется."""
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    if data.event != "menu_open":
        require_module(restaurant, ModuleAccess.KIOSK)
    rate_limit.limit(f"usage:{rate_limit.client_address(request)}", rate_limit.ADDRESS_REQUESTS, rate_limit.GUEST_WINDOW,
                     "Слишком много запросов подряд")
    rid = restaurant.id
    cfg = (await db.execute(select(BackofficeSettings).where(BackofficeSettings.restaurant_id == rid))).scalar_one_or_none()
    day = business_date(cfg, datetime.utcnow()) if cfg else (await restaurant_now(db, rid)).date()
    bump = update(UsageCounter).where(UsageCounter.restaurant_id == rid, UsageCounter.day == day,
                                      UsageCounter.event == data.event).values(count=UsageCounter.count + 1)
    if not (await db.execute(bump)).rowcount:
        try:
            async with db.begin_nested():
                db.add(UsageCounter(restaurant_id=rid, day=day, event=data.event, count=1))
        except IntegrityError:   # первое событие дня пришло одновременно
            await db.execute(bump)
    await db.commit()


@router.get("/{slug}/guest-orders")
async def guest_orders(slug: str, guest_session_id: str, db: AsyncSession = Depends(get_db)):
    """Статусы заказов этого гостя за последние сутки. Доступ — по случайному ключу его сессии."""
    from datetime import datetime, timedelta
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    require_module(restaurant, ModuleAccess.ORDERING)
    if len(guest_session_id) < 12:
        return []
    shared = await table_cart.request_ids(db, restaurant.id, guest_session_id)
    rows = (await db.execute(select(ServiceRequest).where(
        ServiceRequest.restaurant_id == restaurant.id,
        (ServiceRequest.guest_session_id == guest_session_id) | ServiceRequest.id.in_(shared),
        ServiceRequest.request_type.in_(["order", "repeat_order"]),
        ServiceRequest.created_at >= datetime.utcnow() - timedelta(days=1)
    ).order_by(ServiceRequest.id.desc()).limit(10))).scalars().all()
    return [{"id": r.id, "status": r.status, "table_number": r.table_number, "total_amount": r.total_amount,
             "items": [{"name": i.get("name"), "quantity": i.get("quantity") or 1} for i in r.cart_items or [] if isinstance(i, dict)],
             "currency": r.currency, "created_at": iso(r.created_at)} for r in rows]


@router.get("/{slug}/service-requests", response_model=List[ServiceRequestResponse])
async def list_service_requests(
    slug: str,
    status: Optional[str] = None,
    limit: int = Query(300, ge=1, le=1000),
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """Незавершённые все, завершённые — последние. Список опрашивается каждые секунды и не должен расти годами."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)

    query = select(ServiceRequest).where(ServiceRequest.restaurant_id == restaurant.id, ServiceRequest.hidden_at.is_(None))
    if status:
        rows = (await db.execute(query.where(ServiceRequest.status == status)
                                 .order_by(ServiceRequest.created_at.desc()).limit(limit))).scalars().all()
    else:
        done = ServiceRequest.status.in_(["COMPLETED", "CANCELLED"])
        rows = [*(await db.execute(query.where(~done))).scalars().all(),
                *(await db.execute(query.where(done).order_by(ServiceRequest.created_at.desc()).limit(limit))).scalars().all()]
    return sorted(rows, key=lambda r: (r.created_at, r.id), reverse=True)

async def change_request_status(db: AsyncSession, req: ServiceRequest, new_status: str, admin) -> None:
    """Единые правила смены статуса: отмена заказа убирает его из счёта, отменённый заказ не оживает."""
    is_order = req.request_type in ("order", "repeat_order")
    if is_order:
        # Порядок «блокировка, затем чтение»: в это же время счёт могут оплачивать
        await lock_operations(db, req.restaurant_id)
        await db.refresh(req)
        if req.status == "CANCELLED" and new_status != "CANCELLED":
            raise HTTPException(status_code=409, detail="Заказ отменён. Оформите новый.")
        if new_status == "CANCELLED" and req.status != "CANCELLED":
            restaurant = await db.get(Restaurant, req.restaurant_id)
            if order_service.module_enabled(restaurant, ModuleAccess.POS):
                check_permission(admin, "cancel_orders")
            await order_service.cancel_ticket(db, req, "Отменён в списке вызовов", audit.user_name(admin))
            audit.record(db, req.restaurant_id, audit.user_name(admin), "cancel_order", f"Заказ {req.id}, стол {req.table_number}",
                         amount=req.total_amount, reason="Отменён в списке вызовов")
            return
    order_service.set_request_status(req, new_status)
    await order_service.sync_kitchen_status(db, req.id, new_status)


@router.patch("/{slug}/service-requests/{req_id}/status", response_model=ServiceRequestResponse)
async def update_service_request_status(
    slug: str,
    req_id: int,
    data: ServiceRequestStatusUpdate,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    req = await db.get(ServiceRequest, req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Запрос не найден")

    check_restaurant_access(current_admin, req.restaurant_id)
    check_permission(current_admin, "resolve_requests")

    await change_request_status(db, req, data.status, current_admin)
    login = getattr(current_admin, "username", None)
    if data.acknowledged_by or not req.acknowledged_by:
        req.acknowledged_by = data.acknowledged_by or login
    if data.status in ("ACKNOWLEDGED", "COMPLETED"):
        await order_service.credit_waiter(db, req, login)
    await db.commit()
    await db.refresh(req)
    return req


@router.post("/{slug}/service-requests/close-shift")
async def close_service_shift(
    slug: str,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Закрыть смену: переводит все активные заказы и вызовы в статус COMPLETED.
    """
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "resolve_requests")

    query = select(ServiceRequest).where(
        ServiceRequest.restaurant_id == restaurant.id,
        ServiceRequest.status.in_(["PENDING", "ACKNOWLEDGED", "COOKING", "READY"])
    )
    result = await db.execute(query)
    items = result.scalars().all()
    count = len(items)
    for item in items:
        item.status = "COMPLETED"  # время реакции не ставим: оно исказило бы отчёт о скорости
        await order_service.sync_kitchen_status(db, item.id, "COMPLETED", measured=False)
    
    await db.commit()
    return {"message": f"Смена успешно закрыта. Завершено запросов: {count}", "updated_count": count}


@router.delete("/{slug}/service-requests/clear-all")
async def clear_all_service_requests(
    slug: str,
    scope: Optional[str] = "all", # 'all' (удалить всё) или 'completed' (удалить только завершенные)
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Убирает вызовы и заказы из списка. Записи остаются в отчётах: по ним считают скорость обслуживания и оценки гостей.
    scope='all' сначала завершает незаконченные, scope='completed' трогает только завершённые.
    """
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")

    query = select(ServiceRequest).where(ServiceRequest.restaurant_id == restaurant.id, ServiceRequest.hidden_at.is_(None))
    if scope == "completed":
        query = query.where(ServiceRequest.status.in_(["COMPLETED", "CANCELLED"]))
    rows = (await db.execute(query)).scalars().all()
    for row in rows:
        if row.status not in ("COMPLETED", "CANCELLED"):
            row.status = "COMPLETED"
            await order_service.sync_kitchen_status(db, row.id, "COMPLETED", measured=False)
        row.hidden_at = datetime.utcnow()
    if rows:
        audit.record(db, restaurant.id, audit.user_name(current_admin), "settings", f"Очистил список вызовов: {len(rows)}")
    await db.commit()
    return {"message": "Список очищен, в отчётах всё сохранено", "deleted_count": len(rows)}


# -------------------------------------------------------------
# KDS (Kitchen Display System) Endpoints
# -------------------------------------------------------------

@router.get("/{slug}/kds/orders")
async def get_kds_orders(
    slug: str,
    status: Optional[str] = None,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Tablet endpoint for Kitchen Display System (KDS), restaurant staff only.
    Checks if KDS is enabled in restaurant UI config and returns live kitchen orders.
    """
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)

    modules = restaurant.enabled_modules
    if modules is None:
        modules = DEFAULT_MODULES
    if ModuleAccess.KDS not in modules:
        return {
            "kds_enabled": False,
            "message": "Модуль KDS не активирован в тарифном плане данного заведения",
            "orders": []
        }

    ui_cfg = restaurant.ui_config or {}
    kds_cfg = ui_cfg.get("kds", {})
    # Если модуль KDS включен в лицензиях ресторана, то KDS доступен,
    # если только он явно не отключен в ui_config ("enable_kds_system": false)
    kds_enabled = kds_cfg.get("enable_kds_system")
    if kds_enabled is None:
        kds_enabled = True
    else:
        kds_enabled = bool(kds_enabled)

    if not kds_enabled:
        return {
            "kds_enabled": False,
            "message": "Экран кухни (KDS) отключен в настройках интерфейса",
            "orders": []
        }

    query = select(ServiceRequest).where(
        ServiceRequest.restaurant_id == restaurant.id,
        ServiceRequest.request_type.in_(["order", "repeat_order"])
    )
    if status:
        query = query.where(ServiceRequest.status == status)
    else:
        query = query.where(ServiceRequest.status.in_(["PENDING", "COOKING", "READY"]))

    query = query.order_by(ServiceRequest.created_at.asc())
    res = await db.execute(query)
    orders = res.scalars().all()
    # Только чтение: опрос экрана кухни не должен создавать настройки учёта
    cfg = (await db.execute(select(BackofficeSettings).where(
        BackofficeSettings.restaurant_id == restaurant.id))).scalar_one_or_none()
    dish_ids = {i["dish_id"] for o in orders for i in o.cart_items or [] if isinstance(i, dict) and isinstance(i.get("dish_id"), int)}
    norms = (await db.execute(select(DishProduction.dish_id, DishProduction.cook_minutes).join(Dish, Dish.id == DishProduction.dish_id).where(
        Dish.restaurant_id == restaurant.id, DishProduction.dish_id.in_(dish_ids), DishProduction.cook_minutes.isnot(None)))).all() if dish_ids else []

    return {
        "kds_enabled": True,
        "restaurant_name": restaurant.name,
        "kds_config": kds_cfg,
        "stations": (cfg.kitchen_stations if cfg else None) or [],
        # Сколько готовится блюдо: по этому экран считает, когда начинать, чтобы стол получил всё вместе
        "cook_minutes": {str(dish_id): minutes for dish_id, minutes in norms},
        "has_recipes": module_enabled(restaurant, ModuleAccess.INVENTORY),
        "orders": [
            {
                "id": o.id,
                "table_number": o.table_number,
                "is_table": is_table(o.table_number),
                "request_type": o.request_type,
                "guest_comment": o.guest_comment,
                "cart_items": o.cart_items or [],
                "status": o.status,
                "total_amount": o.total_amount,
                "currency": o.currency,
                # Z обязателен: без него браузер читает UTC как местное время и таймер кухни врёт
                "created_at": iso(o.created_at)
            }
            for o in orders
        ]
    }


async def kitchen_staff(slug: str, current_admin=Depends(get_current_admin), db: AsyncSession = Depends(get_db)) -> Restaurant:
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    check_restaurant_access(current_admin, restaurant.id)
    require_module(restaurant, ModuleAccess.KDS)
    return restaurant


@router.get("/{slug}/kds/board")
async def kitchen_board(restaurant: Restaurant = Depends(kitchen_staff), db: AsyncSession = Depends(get_db)):
    """Сводка для поваров: заготовки, сроки годности, нехватка, поставки, стоп-лист. Цен в ней нет."""
    result = await kitchen.board(db, restaurant, await get_settings(db, restaurant.id))
    await db.commit()
    return result


@router.get("/{slug}/kds/recipes/{dish_id}")
async def kitchen_recipe(dish_id: int, restaurant: Restaurant = Depends(kitchen_staff), db: AsyncSession = Depends(get_db)):
    """Техкарта для повара: состав и технология без себестоимости."""
    require_module(restaurant, ModuleAccess.INVENTORY)
    dish = await db.get(Dish, dish_id)
    if not dish or dish.restaurant_id != restaurant.id:
        raise HTTPException(status_code=404, detail="Блюдо не найдено")
    lines = (await db.execute(select(RecipeLine, Ingredient.name, Ingredient.unit).join(
        Ingredient, Ingredient.id == RecipeLine.ingredient_id).where(RecipeLine.dish_id == dish_id).order_by(RecipeLine.id))).all()
    production = await db.get(DishProduction, dish_id)
    return {"name": order_service.localized(dish.name_translations, restaurant.default_locale),
            "cook_minutes": production.cook_minutes if production else None,
            "instructions": production.instructions if production else None,
            "lines": [{"name": name, "unit": unit, "quantity": line.quantity, "option": line.modifier_option} for line, name, unit in lines]}


@router.patch("/{slug}/kds/orders/{req_id}/status")
async def update_kds_order_status(
    slug: str,
    req_id: int,
    payload: KitchenStatusUpdate,
    background_tasks: BackgroundTasks,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Kitchen tablet endpoint to update whole order status (COOKING, READY, COMPLETED).
    Sends immediate alert to waiters via Telegram when dishes are ready at pickup counter.
    """
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    require_module(restaurant, ModuleAccess.KDS)

    req = await db.get(ServiceRequest, req_id)
    if not req or req.restaurant_id != restaurant.id:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    new_status = payload.status
    await change_request_status(db, req, new_status, current_admin)
    if payload.chef_name:
        req.acknowledged_by = payload.chef_name

    await db.commit()
    await db.refresh(req)

    # Check if we should notify waiters via Telegram
    ui_cfg = restaurant.ui_config or {}
    kds_cfg = ui_cfg.get("kds", {})
    should_notify = kds_cfg.get("notify_waiter_on_ready", True)

    if (new_status in ["READY", "COMPLETED"]) and should_notify and restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        cooking_mins = None
        if req.created_at:
            from datetime import datetime
            diff = (datetime.utcnow() - req.created_at).total_seconds()
            cooking_mins = max(1, int(diff / 60))

        items_count = len(req.cart_items) if req.cart_items else 1
        background_tasks.add_task(
            TelegramService.notify_order_ready,
            bot_token=restaurant.telegram_bot_token,
            chat_id=restaurant.telegram_chat_id,
            restaurant_name=restaurant.name,
            table_number=req.table_number,
            item_name=None,
            department="Раздача шефа",
            cooking_minutes=cooking_mins,
            items_count=items_count,
            order_id=req.id
        )

    return {
        "status": "success",
        "id": req.id,
        "new_status": req.status
    }


@router.patch("/{slug}/kds/orders/{req_id}/items/{item_idx}")
async def update_kds_item_status(
    slug: str,
    req_id: int,
    item_idx: int,
    payload: KitchenStatusUpdate,
    background_tasks: BackgroundTasks,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Toggle individual cart item status (COOKING <-> READY) on the kitchen station.
    """
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    require_module(restaurant, ModuleAccess.KDS)

    req = await db.get(ServiceRequest, req_id)
    if not req or req.restaurant_id != restaurant.id:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    items = list(req.cart_items or [])
    if item_idx < 0 or item_idx >= len(items):
        raise HTTPException(status_code=400, detail="Неверный индекс позиции")

    new_item_status = payload.status
    if req.status == "CANCELLED" or items[item_idx].get("status") == "CANCELLED":
        raise HTTPException(status_code=409, detail="Блюдо отменено")
    items[item_idx] = {**items[item_idx], "status": new_item_status}
    req.cart_items = items
    flag_modified(req, "cart_items")
    await order_service.sync_kitchen_status(db, req.id, new_item_status, item_idx)

    await db.commit()
    await db.refresh(req)

    # Optional Telegram push for individual ready item
    ui_cfg = restaurant.ui_config or {}
    kds_cfg = ui_cfg.get("kds", {})
    if new_item_status == "READY" and kds_cfg.get("notify_waiter_on_ready", True) and restaurant.telegram_enabled and restaurant.telegram_bot_token and restaurant.telegram_chat_id:
        dish_name = items[item_idx].get("name", "Блюдо")
        background_tasks.add_task(
            TelegramService.notify_order_ready,
            bot_token=restaurant.telegram_bot_token,
            chat_id=restaurant.telegram_chat_id,
            restaurant_name=restaurant.name,
            table_number=req.table_number,
            item_name=dish_name,
            department=items[item_idx].get("course") or "Цех кухни",
            cooking_minutes=None,
            items_count=1,
            order_id=req.id
        )

    return {
        "status": "success",
        "order_id": req.id,
        "item_index": item_idx,
        "item_status": new_item_status,
        "cart_items": req.cart_items
    }

@router.get("/{slug}/telegram-settings", response_model=TelegramSettingsResponse)
async def get_telegram_settings(
    slug: str,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """Состояние интеграции для формы настроек, без самого токена."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")
    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")
    return TelegramSettingsResponse(
        telegram_enabled=bool(restaurant.telegram_enabled),
        telegram_chat_id=restaurant.telegram_chat_id,
        has_bot_token=bool(restaurant.telegram_bot_token)
    )

@router.post("/{slug}/test-telegram")
async def test_telegram_connection(
    slug: str,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """Admin endpoint to verify Telegram bot token and chat connection."""
    restaurant = await find_restaurant_by_slug(slug, db)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Ресторан не найден")

    check_restaurant_access(current_admin, restaurant.id)
    check_permission(current_admin, "manage_settings")

    if not restaurant.telegram_bot_token or not restaurant.telegram_chat_id:
        raise HTTPException(status_code=400, detail="Telegram Bot Token или Chat ID не заполнены в настройках ресторана")

    test_msg = (
        f"🔔 <b>ТЕСТ СВЯЗИ С РЕСТОРАНОМ</b>\n"
        f"🏛️ <b>Заведение:</b> {restaurant.name}\n"
        f"✅ Telegram-бот успешно подключен к платформе Video Menu!\n"
        f"Сюда будут мгновенно приходить вызовы официанта, запросы счёта и заказы гостей с номерами столов."
    )
    ok = await TelegramService.send_message(
        bot_token=restaurant.telegram_bot_token,
        chat_id=restaurant.telegram_chat_id,
        text=test_msg
    )
    if not ok:
        raise HTTPException(status_code=502, detail="Не удалось доставить сообщение в Telegram. Проверьте правильность Bot Token и Chat ID (убедитесь, что бот добавлен в чат/группу).")

    return {"status": "ok", "message": "Тестовое уведомление успешно отправлено в Telegram"}

@router.post("/{target_slug}/clone-menu-from/{source_slug}")
async def clone_menu_from_donor(
    target_slug: str,
    source_slug: str,
    current_admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Clones all categories and dishes from a donor restaurant into the target restaurant.
    Enables instantaneous 1-click rollout for new branches and franchise points.
    """
    target = await find_restaurant_by_slug(target_slug, db)
    if not target:
        raise HTTPException(status_code=404, detail="Целевой филиал не найден")

    check_restaurant_access(current_admin, target.id)
    check_permission(current_admin, "edit_dish")

    source = await find_restaurant_by_slug(source_slug, db)
    if not source:
        raise HTTPException(status_code=404, detail="Ресторан-донор не найден")

    if target.id == source.id:
        raise HTTPException(status_code=400, detail="Нельзя клонировать меню само в себя")

    cat_res = await db.execute(
        select(Category)
        .where(Category.restaurant_id == source.id)
        .options(selectinload(Category.dishes).selectinload(Dish.media))
        .order_by(Category.display_order)
    )
    donor_categories = cat_res.scalars().all()

    cats_cloned = 0
    dishes_cloned = 0

    for d_cat in donor_categories:
        new_cat = Category(
            restaurant_id=target.id,
            name_translations=dict(d_cat.name_translations or {}),
            icon=d_cat.icon,
            display_order=d_cat.display_order,
            is_active=d_cat.is_active,
            schedule_start=d_cat.schedule_start,
            schedule_end=d_cat.schedule_end,
            daypart=d_cat.daypart
        )
        db.add(new_cat)
        await db.flush()
        cats_cloned += 1

        for d_dish in d_cat.dishes:
            cloned_media_id = None
            if d_dish.media:
                cloned_media = MediaAsset(
                    status=d_dish.media.status or "READY",
                    original_filename=d_dish.media.original_filename,
                    original_url=d_dish.media.original_url,
                    poster_lqip_url=d_dish.media.poster_lqip_url,
                    poster_hd_url=d_dish.media.poster_hd_url,
                    video_mobile_url=d_dish.media.video_mobile_url,
                    video_kiosk_url=d_dish.media.video_kiosk_url,
                    duration_seconds=d_dish.media.duration_seconds,
                    file_size_bytes=d_dish.media.file_size_bytes
                )
                db.add(cloned_media)
                await db.flush()
                cloned_media_id = cloned_media.id

            new_dish = Dish(
                restaurant_id=target.id,
                category_id=new_cat.id,
                name_translations=dict(d_dish.name_translations or {}),
                description_translations=dict(d_dish.description_translations or {}),
                price=d_dish.price,
                currency=target.currency or d_dish.currency,
                weight_info=d_dish.weight_info,
                calories_info=d_dish.calories_info,
                allergens=list(d_dish.allergens or []),
                badges=list(d_dish.badges or []),
                modifiers=list(d_dish.modifiers or []),
                pairings=list(d_dish.pairings or []),
                media_id=cloned_media_id,
                is_available=True,
                is_featured=d_dish.is_featured,
                display_order=d_dish.display_order
            )
            db.add(new_dish)
            dishes_cloned += 1

    await db.commit()
    return {
        "status": "success",
        "message": f"Меню успешно скопировано из '{source.name}' в '{target.name}'",
        "categories_cloned": cats_cloned,
        "dishes_cloned": dishes_cloned
    }
