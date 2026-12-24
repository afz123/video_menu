"""Общие примитивы операционного контура: деньги, блокировка, справочники по умолчанию."""
import logging
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import (
    BackofficeSettings, FinanceAccount, FinanceCategory, PaymentMethod, Warehouse,
)

logger = logging.getLogger("video_menu.operations")

ZERO = Decimal("0")
CENT = Decimal("0.01")
QTY_STEP = Decimal("0.0001")

# Пространство имён advisory-блокировок учёта, чтобы не пересечься с бронированием
OPERATIONS_LOCK_NS = 7411

DEFAULT_STATIONS = [
    {"code": "HOT", "name": "Горячий цех"},
    {"code": "COLD", "name": "Холодный цех"},
    {"code": "BAR", "name": "Бар"},
]

DEFAULT_CATEGORIES = [
    ("Выручка", "revenue", True),
    ("Чаевые", "tips", True),
    ("Оплата поставщикам", "supplier", True),
    ("Переводы между счетами", "transfer", True),
    ("Расхождения кассы", "cash_diff", True),
    ("Комиссия банка", "bank_fee", True),
    ("Аренда", "opex", False),
    ("Коммунальные услуги", "opex", False),
    ("Маркетинг", "opex", False),
    ("Хозяйственные расходы", "opex", False),
    ("Зарплата", "payroll", False),
    ("Налоги", "tax", False),
    ("Оборудование", "capex", False),
    ("Вывод и взносы собственника", "owner", False),
    ("Прочие доходы", "other_income", False),
]


def dec(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value if value is not None else 0))


def money(value: Any) -> Decimal:
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def qty(value: Any) -> Decimal:
    return dec(value).quantize(QTY_STEP, rounding=ROUND_HALF_UP)


def num(value: Any) -> Optional[float]:
    return None if value is None else float(value)


def human(value: Any, digits: int = 2) -> str:
    """10775.00 → «10 775», 12.50 → «12,5»: для текстов, которые читает человек."""
    text = f"{float(value):,.{digits}f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text).replace(",", " ").replace(".", ",")


def iso(value: Optional[datetime]) -> Optional[str]:
    """Время в базе — UTC без tzinfo. Суффикс Z обязателен, иначе браузер прочтёт его как местное."""
    return value.isoformat() + "Z" if value else None


def default_timezone() -> str:
    return os.getenv("TZ") or "Asia/Dushanbe"


async def restaurant_now(db: AsyncSession, restaurant_id: int) -> datetime:
    """Местное время ресторана без tzinfo. Только чтение: справочники учёта не создаёт."""
    name = (await db.execute(select(BackofficeSettings.timezone).where(
        BackofficeSettings.restaurant_id == restaurant_id))).scalar_one_or_none() or default_timezone()
    try:
        return datetime.now(ZoneInfo(name)).replace(tzinfo=None)
    except Exception:
        return datetime.utcnow()


async def lock_operations(db: AsyncSession, restaurant_id: int) -> None:
    """
    Сериализует учётные операции одного ресторана до конца транзакции: остатки, счета и смены
    меняются по схеме «прочитал — посчитал — записал». В SQLite-фоллбэке блокировки нет.
    """
    if "postgresql" in db.bind.dialect.name:
        await db.execute(text("SELECT pg_advisory_xact_lock(:ns, :rid)"),
                         {"ns": OPERATIONS_LOCK_NS, "rid": restaurant_id})


async def get_settings(db: AsyncSession, restaurant_id: int) -> BackofficeSettings:
    """Настройки учёта. При первом обращении создаёт их вместе со складом, счетами и статьями."""
    query = select(BackofficeSettings).where(BackofficeSettings.restaurant_id == restaurant_id)
    found = (await db.execute(query)).scalar_one_or_none()
    if found:
        return found

    await lock_operations(db, restaurant_id)
    found = (await db.execute(query)).scalar_one_or_none()
    if found:
        return found

    cfg = BackofficeSettings(
        restaurant_id=restaurant_id,
        timezone=default_timezone(),
        kitchen_stations=[dict(s) for s in DEFAULT_STATIONS],
    )
    cash = FinanceAccount(restaurant_id=restaurant_id, name="Касса", kind="cash")
    bank = FinanceAccount(restaurant_id=restaurant_id, name="Расчётный счёт", kind="bank")
    db.add_all([cfg, cash, bank, Warehouse(restaurant_id=restaurant_id, name="Основной склад", is_default=True)])
    db.add_all([FinanceCategory(restaurant_id=restaurant_id, name=n, kind=k, is_system=s)
                for n, k, s in DEFAULT_CATEGORIES])
    await db.flush()
    db.add_all([
        PaymentMethod(restaurant_id=restaurant_id, name="Наличные", is_cash=True, account_id=cash.id),
        PaymentMethod(restaurant_id=restaurant_id, name="Карта", is_cash=False, account_id=bank.id),
    ])
    await db.flush()
    return cfg


async def system_category(db: AsyncSession, restaurant_id: int, kind: str) -> FinanceCategory:
    found = (await db.execute(
        select(FinanceCategory).where(
            FinanceCategory.restaurant_id == restaurant_id,
            FinanceCategory.kind == kind,
            FinanceCategory.is_system.is_(True),
        )
    )).scalars().first()
    if found is None:   # статья появилась в новой версии, а ресторан завели раньше
        name = next(n for n, k, system in DEFAULT_CATEGORIES if k == kind and system)
        found = FinanceCategory(restaurant_id=restaurant_id, name=name, kind=kind, is_system=True)
        db.add(found)
        await db.flush()
    return found


async def owned(db: AsyncSession, model, obj_id: Optional[int], restaurant_id: int, title: str):
    """Возвращает объект только своего ресторана: чужой id неотличим от несуществующего."""
    obj = await db.get(model, obj_id) if obj_id is not None else None
    if obj is None or obj.restaurant_id != restaurant_id:
        raise HTTPException(status_code=404, detail=f"{title}: запись не найдена")
    return obj


def zone(cfg: BackofficeSettings) -> ZoneInfo:
    try:
        return ZoneInfo(cfg.timezone)
    except Exception:
        logger.warning("Неизвестный часовой пояс %s, используется UTC", cfg.timezone)
        return ZoneInfo("UTC")


def business_date(cfg: BackofficeSettings, moment: datetime) -> date:
    """Учётный день: продажи до day_start_hour относятся к предыдущему дню."""
    local = moment.replace(tzinfo=timezone.utc).astimezone(zone(cfg))
    return (local - timedelta(hours=cfg.day_start_hour)).date()


def noon(cfg: BackofficeSettings, day: date) -> datetime:
    """Полдень учётного дня в UTC: операция задним числом не съедет на соседнюю дату."""
    return datetime(day.year, day.month, day.day, max(12, cfg.day_start_hour), tzinfo=zone(cfg)) \
        .astimezone(timezone.utc).replace(tzinfo=None)


def local_hour(cfg: BackofficeSettings, moment: datetime) -> int:
    return moment.replace(tzinfo=timezone.utc).astimezone(zone(cfg)).hour


def period_bounds(cfg: BackofficeSettings, date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """Границы периода в UTC: [начало date_from, начало дня после date_to)."""
    if date_to < date_from:
        raise HTTPException(status_code=400, detail="Конец периода раньше начала")
    tz = zone(cfg)

    def start(day: date) -> datetime:
        local = datetime(day.year, day.month, day.day, cfg.day_start_hour, tzinfo=tz)
        return local.astimezone(timezone.utc).replace(tzinfo=None)

    return start(date_from), start(date_to + timedelta(days=1))
