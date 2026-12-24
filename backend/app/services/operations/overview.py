"""
Обзор: один отчёт на каждый модуль в одинаковом виде.

Отчёт — это главные цифры с прошлым периодом, что требует внимания, чего не хватает в настройке,
график по дням и таблицы. Интерфейс рисует любой модуль одним компонентом, поэтому новый модуль
добавляется одной функцией здесь.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEFAULT_UI_CONFIG
from app.core.licensing import ModuleAccess, module_enabled
from app.models.category import Category
from app.models.dish import Dish
from app.models.operations import (
    BackofficeSettings, BonusEntry, CashShift, DeliveryOrder, Ingredient, LoyaltyGuest, OrderPayment, PaymentMethod,
    PlannedPayment,
    SalesOrder, StaffMember, StockBalance, StockDocument, UsageCounter, WorkShift,
)
from app.models.reservation import DiningTable, TableReservation, TableZone
from app.models.restaurant import Restaurant
from app.models.service_request import ServiceRequest
from app.services.operations import analytics, delivery, planning, stock, suppliers, team
from app.services.operations.common import (
    ZERO, business_date, human, iso, local_hour, money, period_bounds, restaurant_now,
)
from app.services.operations.orders import localized, open_shift, service_percent

USAGE_EVENTS = ("menu_open", "kiosk_session", "kiosk_qr")
ORDER_TYPES = ("order", "repeat_order")
RESPONSE_NORM_MINUTES = 5       # дольше гость ждать ответа на вызов не должен
DELIVERY_ANSWER_MINUTES = 10
STALE_BILL_HOURS = 6
SLEEPING_GUEST_DAYS = 60
TABLE_LIMIT = 15

# Название, вкладка с работой модуля и польза одной строкой: её видно и у неподключённого модуля
MODULES = {
    ModuleAccess.MENU: ("Меню", "dishes", "Видеоменю: блюда, разделы, стоп-лист"),
    ModuleAccess.ORDERING: ("Заказы гостей", "service_requests", "Гость заказывает со своего телефона за столом"),
    ModuleAccess.SERVICE_DISPATCH: ("Вызовы персонала", "service_requests", "Вызов официанта, запрос счёта и оценка визита"),
    ModuleAccess.GUEST_FINANCE: ("Сервисный сбор и чаевые", "settings", "Сбор за обслуживание, чаевые, раздельный счёт"),
    ModuleAccess.RESERVATIONS: ("Бронирование", "reservations", "Брони столов по залам и этажам"),
    ModuleAccess.KIOSK: ("Уличный киоск", None, "Экран у входа: меню, QR-код и бронь"),
    ModuleAccess.KDS: ("Кухня", None, "Экран кухни: очередь блюд и время готовки"),
    ModuleAccess.POS: ("Касса", "pos", "Счета столов, оплата, скидки, кассовые смены"),
    ModuleAccess.INVENTORY: ("Склад и закупки", "inventory", "Остатки, накладные, техкарты, план закупок"),
    ModuleAccess.FINANCE: ("Финансы", "finance", "Прибыль, расходы, счета и долги поставщикам"),
    ModuleAccess.ANALYTICS: ("Аналитика", "analytics", "Рейтинг блюд и подсказки, где вы теряете деньги"),
    ModuleAccess.STAFF: ("Персонал", "team", "График, табель, зарплата и чаевые"),
    ModuleAccess.LOYALTY: ("Гости и бонусы", "guests", "База гостей по телефону и бонусная программа"),
    ModuleAccess.DELIVERY: ("Доставка и самовывоз", "delivery", "Заказы с сайта и по телефону без стола"),
}
CALL_TITLES = {
    "call_waiter": "Официант", "call_sommelier": "Сомелье", "call_hookah": "Кальянный мастер", "call_admin": "Управляющий",
    "request_bill_cash": "Счёт, наличные", "request_bill_card": "Счёт, карта",
}
BOOKING_STATUS = {"PENDING": "Ждёт подтверждения", "CONFIRMED": "Подтверждена", "SEATED": "Гости за столом",
                  "COMPLETED": "Завершена", "NO_SHOW": "Не пришли", "CANCELLED": "Отменена"}
BOOKING_SOURCE = {"KIOSK_STREET": "Уличный киоск", "MOBILE_QR": "Меню на телефоне", "PHONE_CALL": "Звонок", "WALK_IN": "Без записи"}
# Подсказки аналитики показываются у модуля, где проблему исправляют
INSIGHT_MODULE = {"Продажи": ModuleAccess.POS, "Касса": ModuleAccess.POS, "Контроль": ModuleAccess.POS,
                  "Склад": ModuleAccess.INVENTORY, "Закупки": ModuleAccess.INVENTORY, "Техкарты": ModuleAccess.INVENTORY,
                  "Себестоимость": ModuleAccess.INVENTORY, "Финансы": ModuleAccess.FINANCE, "Кухня": ModuleAccess.KDS,
                  "Персонал": ModuleAccess.STAFF}


def average(values: Iterable[float]) -> Optional[float]:
    values = list(values)
    return round(sum(values) / len(values), 1) if values else None


def share(part: float, whole: float) -> Optional[float]:
    return round(part / whole * 100, 1) if whole else None


def minutes(start: datetime, end: datetime) -> float:
    return max(0.0, (end - start).total_seconds() / 60)


def listing(names: list[str], limit: int = 3) -> str:
    return ", ".join(names[:limit]) + (f" и ещё {len(names) - limit}" if len(names) > limit else "")


@dataclass
class Report:
    metrics: list = field(default_factory=list)
    alerts: list = field(default_factory=list)
    setup: list = field(default_factory=list)
    series: Optional[dict] = None
    tables: list = field(default_factory=list)

    def metric(self, label: str, value: Any, kind: str = "number", previous: Any = None, better: Optional[str] = None):
        """better: up — рост хорошо, down — рост плохо. Без него изменение показывается нейтрально."""
        self.metrics.append({"label": label, "value": value, "kind": kind, "previous": previous, "better": better})

    def alert(self, severity: str, text: str, action: str = "", live: bool = True, items: Any = ()):
        """live — проблема прямо сейчас: о ней стоит написать в Telegram, не дожидаясь утреннего отчёта."""
        self.alerts.append({"severity": severity, "text": text, "action": action, "live": live, "items": [str(i) for i in items]})

    def step(self, title: str, done: Any):
        self.setup.append({"title": title, "done": bool(done)})

    def table(self, title: str, columns: list[tuple[str, str]], rows: list[list]):
        if rows:
            self.tables.append({"title": title, "columns": [{"title": t, "kind": k} for t, k in columns], "rows": rows})


@dataclass
class Scope:
    """Данные ресторана за период и за предыдущий такой же. Общие выборки читаются один раз."""
    db: AsyncSession
    restaurant: Restaurant
    cfg: BackofficeSettings
    date_from: date
    date_to: date
    now: datetime = field(default_factory=datetime.utcnow)
    cache: dict = field(default_factory=dict)

    def __post_init__(self):
        days = (self.date_to - self.date_from).days + 1
        self.days = [self.date_from + timedelta(days=i) for i in range(days)]
        self.start, self.end = period_bounds(self.cfg, self.date_from, self.date_to)
        shift = timedelta(days=analytics.comparison_shift(days))
        self.prev_from, self.prev_to = self.date_from - shift, self.date_to - shift
        self.prev_start, self.prev_end = period_bounds(self.cfg, self.prev_from, self.prev_to)
        self.rid = self.restaurant.id

    def has(self, module: str) -> bool:
        return module_enabled(self.restaurant, module)

    def ui(self, section: str) -> dict:
        return self.restaurant.ui_config.get(section) or {}

    async def once(self, key: str, load: Callable):
        if key not in self.cache:
            self.cache[key] = await load()
        return self.cache[key]

    async def scalar(self, query) -> Any:
        return (await self.db.execute(query)).scalar()

    async def requests(self, previous: bool = False) -> list:
        """Все обращения из зала: заказы, вызовы и запросы счёта."""
        start, end = (self.prev_start, self.prev_end) if previous else (self.start, self.end)

        async def load():
            r = ServiceRequest
            return (await self.db.execute(select(
                r.id, r.request_type, r.status, r.created_at, r.responded_at, r.ready_at, r.total_amount,
                r.service_charge_amount, r.tip_amount, r.nps_score, r.guest_comment, r.acknowledged_by,
                r.guest_session_id, r.table_number)
                .where(r.restaurant_id == self.rid, r.created_at >= start, r.created_at < end))).all()
        return await self.once(f"requests{previous}", load)

    async def active_requests(self) -> list:
        async def load():
            r = ServiceRequest
            return (await self.db.execute(select(r.id, r.request_type, r.status, r.created_at, r.table_number).where(
                r.restaurant_id == self.rid, r.status.in_(["PENDING", "ACKNOWLEDGED", "COOKING", "READY"])))).all()
        return await self.once("active", load)

    async def dashboard(self) -> dict:
        return await self.once("dashboard", lambda: analytics.dashboard(
            self.db, self.restaurant, self.cfg, self.date_from, self.date_to))

    async def usage(self, event: str) -> tuple[dict, int]:
        rows = await self.once("usage", self._usage)
        own = {day: count for name, day, count in rows if name == event}
        return ({d: own.get(d, 0) for d in self.days}, sum(c for d, c in own.items() if d <= self.prev_to))

    async def _usage(self) -> list:
        return (await self.db.execute(select(UsageCounter.event, UsageCounter.day, UsageCounter.count).where(
            UsageCounter.restaurant_id == self.rid, UsageCounter.day >= self.prev_from,
            UsageCounter.day <= self.date_to))).all()

    def by_day(self, title: str, kind: str, values: dict) -> dict:
        return {"title": title, "kind": kind, "points": [{"date": d.isoformat(), "value": values.get(d) or 0} for d in self.days]}

    def day_of(self, moment: datetime) -> date:
        return business_date(self.cfg, moment)


async def _menu(s: Scope) -> Report:
    r = Report()
    locale = s.restaurant.default_locale
    dishes = (await s.db.execute(select(Dish).where(Dish.restaurant_id == s.rid))).scalars().all()
    sections = await s.scalar(select(func.count(Category.id)).where(Category.restaurant_id == s.rid, Category.is_active.is_(True)))
    opens, opens_before = await s.usage("menu_open")
    name = {d.id: localized(d.name_translations, locale) for d in dishes}
    stopped = [name[d.id] for d in dishes if not d.is_available]
    no_media = [d for d in dishes if not d.media_id]
    locales = s.restaurant.supported_locales or []
    untranslated = [d for d in dishes if any(not (d.name_translations or {}).get(code) for code in locales)]
    silent = [d for d in dishes if not any((d.description_translations or {}).values())]

    r.metric("Открытий меню", sum(opens.values()), "number", opens_before, "up")
    r.metric("Блюд в меню", len(dishes))
    r.metric("На стопе сейчас", len(stopped))
    r.metric("Без фото и видео", len(no_media))
    if stopped:
        r.alert("warning", f"На стопе: {listing(stopped)}", "Верните блюда в продажу, как только продукты появятся")
    r.step("Добавлены разделы меню", sections)
    r.step("Добавлены блюда", dishes)
    r.step("У всех блюд есть фото или видео", dishes and not no_media)
    r.step("Названия переведены на все языки меню", dishes and not untranslated)
    r.series = s.by_day("Открытия меню по дням", "number", opens)
    problems: dict[int, list] = defaultdict(list)
    for rows, text in ((no_media, "нет фото и видео"), (silent, "нет описания"), (untranslated, "не переведено название")):
        for d in rows:
            problems[d.id].append(text)
    r.table("Что доработать в меню", [("Блюдо", "text"), ("Чего не хватает", "text")],
            [[name[i], ", ".join(p)] for i, p in sorted(problems.items(), key=lambda kv: -len(kv[1]))][:TABLE_LIMIT * 2])
    return r


async def _ordering(s: Scope) -> Report:
    r = Report()

    def split(rows):
        """Заказ гостя отличается от заказа официанта ключом гостевой сессии."""
        own = [o for o in rows if o.request_type in ORDER_TYPES and o.guest_session_id]
        return [o for o in own if o.status != "CANCELLED"], [o for o in own if o.status == "CANCELLED"]

    orders, cancelled = split(await s.requests())
    before, _ = split(await s.requests(True))
    total, total_before = (sum(o.total_amount or 0 for o in rows) for rows in (orders, before))
    r.metric("Заказов с телефона", len(orders), "number", len(before), "up")
    r.metric("Сумма заказов", round(total, 2), "money", round(total_before, 2), "up")
    r.metric("Средний заказ", round(total / len(orders), 2) if orders else None, "money",
             round(total_before / len(before), 2) if before else None, "up")
    r.metric("Доля дозаказов", share(sum(o.request_type == "repeat_order" for o in orders), len(orders)), "percent",
             share(sum(o.request_type == "repeat_order" for o in before), len(before)), "up")
    r.metric("Отменено", len(cancelled))
    tables = await s.scalar(select(func.count(DiningTable.id)).where(DiningTable.restaurant_id == s.rid, DiningTable.is_active.is_(True)))
    r.step("Столы добавлены на схему зала", tables)
    r.step("Получен первый заказ с телефона", orders or before or await s.scalar(select(ServiceRequest.id).where(
        ServiceRequest.restaurant_id == s.rid, ServiceRequest.request_type.in_(ORDER_TYPES),
        ServiceRequest.guest_session_id.isnot(None)).limit(1)))
    r.series = s.by_day("Заказы по дням", "number", Counter(s.day_of(o.created_at) for o in orders))

    ids = [o.id for o in orders]
    sold: dict[str, list] = defaultdict(lambda: [0, 0.0])
    for i in range(0, len(ids), 500):
        for (cart,) in (await s.db.execute(select(ServiceRequest.cart_items).where(ServiceRequest.id.in_(ids[i:i + 500])))).all():
            for line in cart or []:
                if line.get("status") != "CANCELLED":
                    quantity = int(line.get("quantity") or 1)
                    row = sold[str(line.get("name") or "Без названия")]
                    row[0] += quantity
                    row[1] += quantity * float(line.get("price") or 0)
    r.table("Что заказывают с телефона", [("Блюдо", "text"), ("Порций", "number"), ("Сумма", "money")],
            [[n, q, round(v, 2)] for n, (q, v) in sorted(sold.items(), key=lambda kv: -kv[1][1])][:TABLE_LIMIT])
    places: dict[str, list] = defaultdict(lambda: [0, 0.0])
    for o in orders:
        places[o.table_number][0] += 1
        places[o.table_number][1] += o.total_amount or 0
    r.table("По столам", [("Стол", "text"), ("Заказов", "number"), ("Сумма", "money")],
            [[t, n, round(v, 2)] for t, (n, v) in sorted(places.items(), key=lambda kv: -kv[1][1])][:TABLE_LIMIT])
    return r


async def _service_dispatch(s: Scope) -> Report:
    r = Report()

    def calls_of(rows):
        return [c for c in rows if c.request_type not in ORDER_TYPES]

    def reaction(rows):
        return average(minutes(c.created_at, c.responded_at) for c in rows if c.responded_at)

    from_hall, from_hall_before = calls_of(await s.requests()), calls_of(await s.requests(True))
    rates, rates_before = ([c for c in rows if c.nps_score] for rows in (from_hall, from_hall_before))
    # Оценка без запроса счёта — не вызов: никто к столу не идёт
    calls, before = ([c for c in rows if c.request_type != "feedback"] for rows in (from_hall, from_hall_before))
    scores = [c.nps_score for c in rates]
    waiting = [c for c in calls_of(await s.active_requests()) if c.status == "PENDING"]
    late = [c for c in waiting if minutes(c.created_at, s.now) > RESPONSE_NORM_MINUTES]
    r.metric("Вызовов", len(calls), "number", len(before))
    r.metric("Среднее время ответа", reaction(calls), "minutes", reaction(before), "down")
    answered = [c for c in calls if c.responded_at]
    r.metric(f"Ответили за {RESPONSE_NORM_MINUTES} мин", share(sum(
        minutes(c.created_at, c.responded_at) <= RESPONSE_NORM_MINUTES for c in answered), len(answered)), "percent")
    r.metric("Оценка визита", average(scores), "rating", average(c.nps_score for c in rates_before), "up")
    r.metric("Ждут сейчас", len(waiting))
    if late:
        r.alert("critical", f"Без ответа дольше {RESPONSE_NORM_MINUTES} мин: столы {listing(sorted({c.table_number for c in late}))}",
                "Подойдите к гостям и закройте вызовы", items={c.table_number for c in late})
    low = [c for c in rates if c.nps_score <= 3]
    if low:
        r.alert("warning", f"Оценок 3 и ниже: {len(low)} из {len(scores)}", "Прочитайте отзывы и свяжитесь с гостями")
    r.step("Подключён Telegram-бот для персонала",
           s.restaurant.telegram_enabled and s.restaurant.telegram_bot_token and s.restaurant.telegram_chat_id)
    r.step("Включён хотя бы один вид вызова", s.restaurant.call_types_enabled)
    r.series = s.by_day("Вызовы по дням", "number", Counter(s.day_of(c.created_at) for c in calls))
    kinds = Counter(c.request_type for c in calls)
    r.table("По видам", [("Вызов", "text"), ("Количество", "number"), ("Время ответа", "minutes")],
            [[CALL_TITLES.get(k, k), n, reaction(c for c in calls if c.request_type == k)] for k, n in kinds.most_common()])
    people = Counter(c.acknowledged_by for c in calls if c.acknowledged_by)
    r.table("По сотрудникам", [("Сотрудник", "text"), ("Принял вызовов", "number"), ("Время ответа", "minutes")],
            [[p, n, reaction(c for c in calls if c.acknowledged_by == p)] for p, n in people.most_common(TABLE_LIMIT)])
    r.table("Низкие оценки", [("Когда", "datetime"), ("Стол", "text"), ("Оценка", "rating"), ("Комментарий", "text")],
            [[iso(c.created_at), c.table_number, c.nps_score, c.guest_comment or ""]
             for c in sorted(low, key=lambda c: c.created_at, reverse=True)[:TABLE_LIMIT]])
    return r


async def _guest_finance(s: Scope) -> Report:
    r = Report()
    percent = service_percent(s.restaurant)
    if s.has(ModuleAccess.POS):
        # Касса знает, сколько гости заплатили на самом деле
        async def closed(start, end):
            o = SalesOrder
            return (await s.db.execute(select(
                o.service_amount.label("service"), o.tip_amount.label("tip"), o.total, o.waiter.label("who"), o.closed_at.label("at"))
                .where(o.restaurant_id == s.rid, o.status == "CLOSED", o.closed_at >= start, o.closed_at < end))).all()
        rows, before = await closed(s.start, s.end), await closed(s.prev_start, s.prev_end)
    else:
        rows, before = ([_Money(o.service_charge_amount or 0, o.tip_amount or 0, o.total_amount or 0, o.acknowledged_by, o.created_at)
                         for o in await s.requests(prev) if o.request_type in ORDER_TYPES and o.status != "CANCELLED"]
                        for prev in (False, True))

    def total(items, key):
        return money(sum((getattr(i, key) or 0 for i in items), 0))

    tips, turnover = total(rows, "tip"), total(rows, "total")
    r.metric("Сервисный сбор", total(rows, "service"), "money", total(before, "service"), "up")
    r.metric("Чаевые", tips, "money", total(before, "tip"), "up")
    r.metric("Чаевые от суммы счетов", share(float(tips), float(turnover - tips)), "percent",
             share(float(total(before, "tip")), float(total(before, "total") - total(before, "tip"))), "up")
    r.metric("Счетов с чаевыми", share(sum(1 for i in rows if i.tip), len(rows)), "percent")
    r.metric("Ставка сбора", percent, "percent")
    r.step("Задан процент сервисного сбора", percent > 0)
    by_day: dict[date, Any] = defaultdict(lambda: ZERO)
    people: dict[str, list] = defaultdict(lambda: [0, ZERO])
    for i in rows:
        by_day[s.day_of(i.at)] += money(i.tip)
        people[i.who or "Не указан"][0] += 1
        people[i.who or "Не указан"][1] += money(i.tip)
    r.series = s.by_day("Чаевые по дням", "money", by_day)
    r.table("Чаевые по сотрудникам", [("Сотрудник", "text"), ("Счетов", "number"), ("Чаевые", "money")],
            [[w, n, t] for w, (n, t) in sorted(people.items(), key=lambda kv: -kv[1][1])][:TABLE_LIMIT])
    return r


@dataclass
class _Money:
    service: float
    tip: float
    total: float
    who: Optional[str]
    at: datetime


async def _reservations(s: Scope) -> Report:
    r = Report()
    b = TableReservation

    async def visits(start: date, end: date):
        return (await s.db.execute(select(b).where(
            b.restaurant_id == s.rid, b.reservation_date >= start.isoformat(), b.reservation_date <= end.isoformat())
            .order_by(b.reservation_date, b.start_time))).scalars().all()

    rows, before = await visits(s.date_from, s.date_to), await visits(s.prev_from, s.prev_to)
    local = await restaurant_now(s.db, s.rid)
    today, now = local.date().isoformat(), local.strftime("%Y-%m-%d %H:%M")
    upcoming = [x for x in await visits(local.date(), local.date() + timedelta(days=7)) if x.status in ("PENDING", "CONFIRMED")
                and f"{x.reservation_date} {x.end_time}" >= now]

    def rate(items, status):
        finished = [x for x in items if x.status in ("SEATED", "COMPLETED", "NO_SHOW", "CANCELLED")]
        return share(sum(x.status == status for x in finished), len(finished))

    live = [x for x in rows if x.status not in ("CANCELLED", "NO_SHOW")]
    live_before = [x for x in before if x.status not in ("CANCELLED", "NO_SHOW")]
    r.metric("Броней", len(rows), "number", len(before), "up")
    r.metric("Гостей по броням", sum(x.guests_count for x in live), "number", sum(x.guests_count for x in live_before), "up")
    r.metric("Не пришли", rate(rows, "NO_SHOW"), "percent", rate(before, "NO_SHOW"), "down")
    r.metric("Отменили", rate(rows, "CANCELLED"), "percent", rate(before, "CANCELLED"), "down")
    r.metric("Впереди на 7 дней", len(upcoming))
    waiting = [x for x in upcoming if x.status == "PENDING"]
    if waiting:
        soon = any(x.reservation_date == today for x in waiting)
        r.alert("critical" if soon else "warning", f"Броней без подтверждения: {len(waiting)}{', есть на сегодня' if soon else ''}",
                "Позвоните гостям и подтвердите", items=[x.id for x in waiting])
    homeless = [x for x in upcoming if x.table_id is None]
    if homeless:
        r.alert("critical", f"Брони без стола: {listing([x.booking_code for x in homeless])}", "Назначьте стол во вкладке бронирования",
                items=[x.booking_code for x in homeless])
    forgotten = [x for x in rows if x.status in ("PENDING", "CONFIRMED") and x.reservation_date < today]
    if forgotten:
        r.alert("info", f"Прошедших броней без отметки: {len(forgotten)}", "Отметьте, пришли ли гости: иначе доля неявок неверна")
    zones = {z.id: z.name for z in (await s.db.execute(select(TableZone).where(TableZone.restaurant_id == s.rid))).scalars().all()}
    tables = {t.id: t.table_number for t in (await s.db.execute(select(DiningTable).where(DiningTable.restaurant_id == s.rid))).scalars().all()}
    r.step("Созданы залы", zones)
    r.step("Добавлены столы", tables)
    r.step("Указаны часы работы", ((s.restaurant.theme_config or {}).get("contact_info") or {}).get("hours"))
    r.series = s.by_day("Брони по дням визита", "number", Counter(date.fromisoformat(x.reservation_date) for x in rows))
    r.table("Ближайшие брони", [("Дата", "date"), ("Время", "text"), ("Гость", "text"), ("Персон", "number"), ("Стол", "text"), ("Статус", "text")],
            [[x.reservation_date, x.start_time, x.guest_name, x.guests_count, tables.get(x.table_id, "Не назначен"),
              BOOKING_STATUS.get(x.status, x.status)] for x in upcoming[:TABLE_LIMIT]])
    r.table("Откуда приходят", [("Источник", "text"), ("Броней", "number"), ("Не пришли", "percent")],
            [[BOOKING_SOURCE.get(k, k or "Не указан"), n, rate([x for x in rows if x.source == k], "NO_SHOW")]
             for k, n in Counter(x.source for x in rows).most_common()])
    r.table("По залам", [("Зал", "text"), ("Броней", "number"), ("Гостей", "number")],
            [[zones.get(k, "Не указан"), n, sum(x.guests_count for x in live if x.zone_id == k)]
             for k, n in Counter(x.zone_id for x in live).most_common()])
    return r


async def _kiosk(s: Scope) -> Report:
    r = Report()
    sessions, sessions_before = await s.usage("kiosk_session")
    scans, scans_before = await s.usage("kiosk_qr")
    b = TableReservation

    async def bookings(start, end):
        return await s.scalar(select(func.count(b.id)).where(
            b.restaurant_id == s.rid, b.source == "KIOSK_STREET", b.created_at >= start, b.created_at < end))

    booked = await bookings(s.start, s.end)
    total = sum(sessions.values())
    r.metric("Касаний экрана", total, "number", sessions_before, "up")
    r.metric("Открыли QR-код", sum(scans.values()), "number", scans_before, "up")
    r.metric("Броней с киоска", booked, "number", await bookings(s.prev_start, s.prev_end), "up")
    r.metric("Из касания в бронь", share(booked, total), "percent")
    last = await s.scalar(select(func.max(UsageCounter.day)).where(
        UsageCounter.restaurant_id == s.rid, UsageCounter.event == "kiosk_session"))
    silent = (business_date(s.cfg, s.now) - last).days if last else None
    if silent and silent >= 2:
        r.alert("warning", f"Экрана не касались {silent} дн.", "Проверьте, включён ли киоск и есть ли интернет")
    r.step("Киоск открыт на экране у входа", last)
    r.step("Настроены заставка или заголовок", (s.restaurant.theme_config or {}).get("kiosk_settings"))
    r.series = s.by_day("Касания экрана по дням", "number", sessions)
    return r


async def _kds(s: Scope) -> Report:
    r = Report()
    norm = int(s.ui("kds").get("alert_critical_delay_minutes") or DEFAULT_UI_CONFIG["kds"]["alert_critical_delay_minutes"])

    def cooked(rows):
        return [(o, minutes(o.created_at, o.ready_at)) for o in rows
                if o.request_type in ORDER_TYPES and o.ready_at and o.status != "CANCELLED"]

    done, before = cooked(await s.requests()), cooked(await s.requests(True))
    queue = [o for o in await s.active_requests() if o.request_type in ORDER_TYPES and o.status != "READY"]
    stuck = [o for o in queue if minutes(o.created_at, s.now) > norm]
    r.metric("Готово заказов", len(done), "number", len(before))
    r.metric("Среднее время заказа", average(m for _, m in done), "minutes", average(m for _, m in before), "down")
    r.metric(f"Дольше {norm} мин", share(sum(m > norm for _, m in done), len(done)), "percent",
             share(sum(m > norm for _, m in before), len(before)), "down")
    r.metric("Готовится сейчас", len(queue))
    if stuck:
        r.alert("critical", f"Ждут дольше {norm} мин: {listing([o.table_number for o in stuck])}", "Проверьте экран кухни", items=[o.id for o in stuck])
    r.step("Кухня отмечает готовность на экране", done or before)
    by_day: dict[date, list] = defaultdict(list)
    by_hour: dict[int, list] = defaultdict(list)
    for o, spent in done:
        by_day[s.day_of(o.created_at)].append(spent)
        by_hour[local_hour(s.cfg, o.created_at)].append(spent)
    r.series = s.by_day("Среднее время заказа по дням", "minutes", {d: average(v) for d, v in by_day.items()})
    if s.has(ModuleAccess.POS):
        names = {x.get("code"): x.get("name") for x in s.cfg.kitchen_stations or []}
        r.table("По цехам", [("Цех", "text"), ("Блюд", "number"), ("Время", "minutes"), ("С опозданием", "percent")],
                [[names.get(k["station"], "Цех не указан"), k["items"], k["avg_minutes"], k["late_percent"]]
                 for k in (await s.dashboard())["kitchen"]])
    r.table("По часам", [("Час", "text"), ("Заказов", "number"), ("Время", "minutes")],
            [[f"{h:02d}:00", len(v), average(v)] for h, v in sorted(by_hour.items())])
    return r


async def _pos(s: Scope) -> Report:
    r = Report()
    d = await s.dashboard()
    now, before = d["totals"], d["previous"]
    r.metric("Выручка", now["revenue"], "money", before["revenue"], "up")
    r.metric("Счетов", now["orders"], "number", before["orders"], "up")
    r.metric("Средний чек", now["avg_check"], "money", before["avg_check"], "up")
    r.metric("Гостей", now["guests"], "number", before["guests"], "up")
    r.metric("Скидки", now["discounts"], "money", before["discounts"], "down")
    r.metric("Отмены позиций", d["cancellations"]["amount"], "money")
    opened = (await s.db.execute(select(SalesOrder.table_number, SalesOrder.total, SalesOrder.opened_at).where(
        SalesOrder.restaurant_id == s.rid, SalesOrder.status == "OPEN"))).all()
    stale = [o for o in opened if minutes(o.opened_at, s.now) > STALE_BILL_HOURS * 60]
    if stale:
        r.alert("warning", f"Открыты дольше {STALE_BILL_HOURS} ч: {listing([o.table_number for o in stale])}, на сумму "
                           f"{human(sum((o.total for o in stale), ZERO))} {s.restaurant.currency}", "Закройте или отмените счета")
    shift = await open_shift(s.db, s.rid)
    if shift and minutes(shift.opened_at, s.now) > 24 * 60:
        r.alert("warning", "Кассовая смена открыта больше суток", "Пересчитайте наличные и закройте смену")
    r.step("Добавлены столы", await s.scalar(select(DiningTable.id).where(
        DiningTable.restaurant_id == s.rid, DiningTable.is_active.is_(True)).limit(1)))
    r.step("Есть способ оплаты", await s.scalar(select(PaymentMethod.id).where(
        PaymentMethod.restaurant_id == s.rid, PaymentMethod.is_active.is_(True)).limit(1)))
    r.step("Открывалась кассовая смена", await s.scalar(select(CashShift.id).where(CashShift.restaurant_id == s.rid).limit(1)))
    r.series = {"title": "Выручка по дням", "kind": "money",
                "points": [{"date": x["date"], "value": x["revenue"]} for x in d["by_day"]]}
    r.table("По сотрудникам", [("Сотрудник", "text"), ("Счетов", "number"), ("Выручка", "money"), ("Средний чек", "money")],
            [[w["waiter"], w["orders"], w["revenue"], w["avg_check"]] for w in d["by_waiter"][:TABLE_LIMIT]])
    r.table("Способы оплаты", [("Способ", "text"), ("Сумма", "money")], [[p["method"], p["amount"]] for p in d["payments"]])
    shifts = (await s.db.execute(select(CashShift).where(
        CashShift.restaurant_id == s.rid, CashShift.closed_at >= s.start, CashShift.closed_at < s.end)
        .order_by(CashShift.id.desc()).limit(TABLE_LIMIT))).scalars().all()
    r.table("Закрытые смены", [("Закрыта", "datetime"), ("Кассир", "text"), ("По учёту", "money"), ("Факт", "money"), ("Расхождение", "money")],
            [[iso(x.closed_at), x.closed_by, x.expected_cash, x.actual_cash, x.difference] for x in shifts])
    r.table("Отменённые позиции", [("Блюдо", "text"), ("Сумма", "money"), ("Причина", "text"), ("Кто отменил", "text")],
            [[c["name"], c["amount"], c["reason"] or "", c["user"] or ""] for c in d["cancellations"]["items"][:TABLE_LIMIT]])
    return r


async def _inventory(s: Scope) -> Report:
    r = Report()
    d = await s.dashboard()
    pnl = d["pnl"]
    before = await analytics.profit_and_loss(s.db, s.rid, s.prev_start, s.prev_end)
    rows = (await s.db.execute(
        select(Ingredient.name, Ingredient.unit, Ingredient.min_stock, func.sum(StockBalance.quantity),
               func.sum(StockBalance.quantity * StockBalance.avg_cost))
        .join(StockBalance, StockBalance.ingredient_id == Ingredient.id)
        .where(Ingredient.restaurant_id == s.rid, Ingredient.is_active.is_(True))
        .group_by(Ingredient.id, Ingredient.name, Ingredient.unit, Ingredient.min_stock))).all()
    plan = await analytics.purchase_plan(s.db, s.rid, s.cfg)
    recipes = await analytics.recipe_overview(s.db, s.restaurant)
    bare = [x["name"] for x in recipes if not x["has_recipe"]]
    below = [x for x in rows if x[2] and x[3] < x[2]]
    r.metric("Товара на складе", money(sum((x[4] for x in rows if x[4] > 0), ZERO)), "money")
    r.metric("Фудкост", pnl["food_cost_percent"], "percent", before["food_cost_percent"], "down")
    r.metric("Потери и списания", pnl["losses"], "money", before["losses"], "down")
    r.metric("Ниже минимума", len(below))
    r.metric("Закупить на", money(sum((p["amount"] for p in plan), ZERO)), "money")
    r.step("Заведены товары", await s.scalar(select(Ingredient.id).where(Ingredient.restaurant_id == s.rid).limit(1)))
    r.step("Проведена первая накладная", rows)
    r.step(f"Техкарты есть у всех блюд{f', не хватает {len(bare)}' if bare and recipes else ''}", recipes and not bare)
    r.table("Что закупить", [("Товар", "text"), ("Остаток", "number"), ("Хватит на дней", "number"), ("Закупить", "number"), ("Сумма", "money"), ("Поставщик", "text")],
            [[f"{p['name']}, {p['unit']}", p["stock"], p["days_left"], p["suggested"], p["amount"], p["supplier"] or "Не указан"] for p in plan[:TABLE_LIMIT]])
    today = business_date(s.cfg, s.now)
    spoiling = await stock.expiring(s.db, s.rid, today, s.cfg.expiry_alert_days)
    gone = sorted({x["name"] for x in spoiling if x["days_left"] < 0})
    ending = sorted({x["name"] for x in spoiling if x["days_left"] >= 0})
    if gone:
        r.alert("critical", f"Вышел срок годности: {listing(gone)}", "Проверьте и спишите", items=gone)
    if ending:
        r.alert("warning", f"Истекает срок годности: {listing(ending)}", "Используйте первым", items=ending)
    # Просрочку оплаты и рост цен уже показывают подсказки аналитики
    supplier_alerts = [a for a in await suppliers.alerts(s.db, s.restaurant, s.cfg) if a["kind"] not in ("overdue", "price")]
    for a in supplier_alerts:
        r.alert(a["severity"], f"{a['supplier']}: {a['text']}", a["action"], items=a["items"])
    r.table("Истекает срок годности", [("Товар", "text"), ("Количество", "number"), ("Годен до", "date"), ("Сумма", "money")],
            [[f"{x['name']}, {x['unit']}", x["quantity"], x["expires_at"].isoformat(), x["amount"]] for x in spoiling[:TABLE_LIMIT]])
    r.table("Поставщики", [("Поставщик", "text"), ("Поставлено", "money"), ("Приёмок", "number"), ("В срок", "percent"), ("Брак", "percent"), ("Долг", "money")],
            [[x["name"], x["received"], x["deliveries"], x["on_time_percent"], x["defect_percent"], x["debt"]]
             for x in sorted((await suppliers.scores(s.db, s.rid, s.cfg)).values(), key=lambda x: -x["received"])[:TABLE_LIMIT] if x["received"]])
    reasons = (await s.db.execute(select(StockDocument.reason, func.count(StockDocument.id), func.sum(StockDocument.total)).where(
        StockDocument.restaurant_id == s.rid, StockDocument.doc_type == "WRITEOFF", StockDocument.status == "POSTED",
        StockDocument.posted_at >= s.start, StockDocument.posted_at < s.end).group_by(StockDocument.reason))).all()
    r.table("За что списывали", [("Причина", "text"), ("Актов", "number"), ("Сумма", "money")],
            [[reason, n, money(total)] for reason, n, total in sorted(reasons, key=lambda x: -x[2])[:TABLE_LIMIT]])
    r.table("Самые дорогие остатки", [("Товар", "text"), ("Остаток", "number"), ("Стоимость", "money")],
            [[f"{x[0]}, {x[1]}", x[3], money(x[4])] for x in sorted(rows, key=lambda x: -x[4])[:TABLE_LIMIT] if x[4] > 0])
    target = float(s.cfg.target_food_cost_percent)
    costly = sorted((x for x in recipes if (x["food_cost_percent"] or 0) > target), key=lambda x: -x["food_cost_percent"])
    r.table(f"Блюда дороже цели {target:g}%", [("Блюдо", "text"), ("Цена", "money"), ("Себестоимость", "money"), ("Фудкост", "percent"), ("Цена при цели", "money")],
            [[x["name"], x["price"], x["cost"], x["food_cost_percent"], x["target_price"]] for x in costly[:TABLE_LIMIT]])
    r.table("Блюда без техкарты", [("Блюдо", "text")], [[n] for n in bare[:TABLE_LIMIT * 2]])
    return r


KIND_TITLES = {"opex": "Расходы", "payroll": "Зарплата", "tax": "Налоги", "other_income": "Прочие доходы", "cash_diff": "Касса", "bank_fee": "Банк"}
FORECAST_DAYS = 30


async def _finance(s: Scope) -> Report:
    r = Report()
    pnl = await analytics.profit_and_loss(s.db, s.rid, s.start, s.end)
    before = await analytics.profit_and_loss(s.db, s.rid, s.prev_start, s.prev_end)
    accounts = [a for a in await analytics.account_balances(s.db, s.rid) if a["is_active"] or a["balance"]]
    debts = (await analytics.supplier_balances(s.db, s.rid)).values()

    def spent(report):
        return -sum((line["amount"] for line in report["lines"] if line["amount"] < 0), ZERO)

    r.metric("Чистая прибыль", pnl["net_profit"], "money", before["net_profit"], "up")
    r.metric("Рентабельность", pnl["net_margin_percent"], "percent", before["net_margin_percent"], "up")
    r.metric("Выручка", pnl["revenue"], "money", before["revenue"], "up")
    r.metric("Расходы", spent(pnl), "money", spent(before), "down")
    r.metric("Прайм-кост: сырьё и зарплата", pnl["prime_cost_percent"], "percent", before["prime_cost_percent"], "down")
    r.metric("Точка безубыточности", pnl["break_even"], "money")
    r.metric("Денег на счетах", sum((a["balance"] for a in accounts), ZERO), "money")
    r.metric("Долг поставщикам", sum((x["debt"] for x in debts if x["debt"] > 0), ZERO), "money")
    if pnl["revenue"] and pnl["net_profit"] < 0:
        r.alert("critical", f"Убыток за период: {human(-pnl['net_profit'])} {s.restaurant.currency}", "Посмотрите крупнейшие расходы и фудкост", live=False)
    minus = [a["name"] for a in accounts if a["balance"] < 0]
    if minus:
        r.alert("warning", f"Отрицательный остаток: {listing(minus)}", "Проверьте начальный остаток и пропущенные поступления")
    ahead = await planning.forecast(s.db, s.rid, s.cfg, FORECAST_DAYS)
    gap = ahead["gap_likely"]
    if gap and ahead["start"] > 0:       # ноль на счетах — остатки ещё не внесли, прогнозировать не из чего
        r.alert("critical", f"Денег может не хватить {date.fromisoformat(gap['date']):%d.%m}: до {human(gap['amount'])} {s.restaurant.currency}",
                "Откройте «Финансы», «Календарь платежей»: перенесите платёж или договоритесь об отсрочке", items=["cash_gap"])
    late = [e for d in ahead["days"] for e in d["events"] if e["kind"] == "planned" and e["overdue"]]
    if late:
        r.alert("warning", f"Просрочены платежи: {listing([e['title'] for e in late])}", "Оплатите или перенесите срок в календаре платежей",
                items=[f"{e['id']}:{e['due']}" for e in late])
    r.step("В календаре есть будущие платежи: аренда, налоги, зарплата", await s.scalar(
        select(func.count(PlannedPayment.id)).where(PlannedPayment.restaurant_id == s.rid)))
    r.step("Записаны расходы: аренда, зарплата, коммунальные", spent(pnl) or spent(before))
    r.table("Прибыль и убытки", [("Статья", "text"), ("Сумма", "money")],
            [["Выручка без чаевых", pnl["revenue"]], ["Себестоимость блюд", -pnl["cogs"]], ["Потери сырья", -pnl["losses"]],
             *[[f"{KIND_TITLES.get(x['kind'], x['kind'])}: {x['name']}", x["amount"]] for x in pnl["lines"]],
             ["Чистая прибыль", pnl["net_profit"]]])
    r.table("Счета", [("Счёт", "text"), ("Остаток", "money")], [[a["name"], a["balance"]] for a in accounts])
    r.table("Долги поставщикам", [("Поставщик", "text"), ("Долг", "money"), ("Просрочено", "money")],
            [[x["name"], x["debt"], x["overdue"]] for x in sorted(debts, key=lambda x: -x["debt"]) if x["debt"] > 0][:TABLE_LIMIT])
    return r


async def _analytics(s: Scope) -> Report:
    r = Report()
    d = await s.dashboard()
    before = await analytics.profit_and_loss(s.db, s.rid, s.prev_start, s.prev_end)
    ranks = Counter(x["abc"] for x in d["dishes"])
    r.metric("Подсказок", len(d["insights"]))
    r.metric("Из них срочных", sum(i["severity"] == "critical" for i in d["insights"]))
    r.metric("Фудкост", d["pnl"]["food_cost_percent"], "percent", before["food_cost_percent"], "down")
    r.metric("Выручка на гостя", d["totals"]["revenue_per_guest"], "money", d["previous"]["revenue_per_guest"], "up")
    r.metric("Блюд, дающих 80% выручки", ranks["A"])
    r.step("Есть закрытые счета за период", d["totals"]["orders"])
    severity = {"critical": "Срочно", "warning": "Внимание", "good": "Хорошо", "info": "Совет"}
    r.table("Подсказки", [("Важность", "text"), ("Что происходит", "text"), ("Что сделать", "text"), ("Сумма", "money")],
            [[severity[i["severity"]], i["title"], i["action"], i["impact"]] for i in d["insights"]])
    r.table("Лучшие блюда по выручке", [("Блюдо", "text"), ("Порций", "number"), ("Выручка", "money"), ("Прибыль", "money"), ("Фудкост", "percent")],
            [[x["name"], x["quantity"], x["revenue"], x["profit"], x["food_cost_percent"]] for x in d["dishes"][:TABLE_LIMIT]])
    return r


async def _staff(s: Scope) -> Report:
    r = Report()
    rows = await team.payroll(s.db, s.rid, s.cfg, s.date_from, s.date_to)
    before = await team.payroll(s.db, s.rid, s.cfg, s.prev_from, s.prev_to)
    today = business_date(s.cfg, s.now)

    def total(items, key):
        return sum((x[key] for x in items), ZERO)

    r.metric("Сотрудников", sum(x["is_active"] for x in rows))
    r.metric("Отработано часов", round(sum(x["hours"] for x in rows), 1), "number", round(sum(x["hours"] for x in before), 1))
    r.metric("Начислено", total(rows, "accrued"), "money", total(before, "accrued"), "down")
    r.metric("К выплате", total(rows, "due"), "money")
    r.metric("Опозданий", sum(x["late"] for x in rows), "number", sum(x["late"] for x in before), "down")
    if s.has(ModuleAccess.POS):
        revenue = (await s.dashboard())["totals"]["revenue"]
        r.metric("Зарплата от выручки", share(float(total(rows, "accrued")), float(revenue)), "percent")
    names = {m.id: m.name for m in (await s.db.execute(select(StaffMember).where(StaffMember.restaurant_id == s.rid))).scalars().all()}
    shifts = (await s.db.execute(select(WorkShift).where(
        WorkShift.restaurant_id == s.rid, WorkShift.work_date >= min(s.date_from, today - timedelta(days=7)),
        WorkShift.work_date <= max(s.date_to, today + timedelta(days=7))))).scalars().all()
    unclosed = [names[x.member_id] for x in shifts if x.fact_start and not x.fact_end and x.work_date < today]
    if unclosed:
        r.alert("warning", f"Не отмечен уход: {listing(sorted(set(unclosed)))}", "Без ухода часы не считаются. Исправьте табель")
    missed = [names[x.member_id] for x in shifts if x.plan_start and not x.fact_start and s.date_from <= x.work_date <= s.date_to and x.work_date < today]
    if missed:
        r.alert("warning", f"Не вышли по графику: {listing(sorted(set(missed)))}", "Уточните причину и поправьте табель")
    r.step("Добавлены сотрудники", names)
    r.step("Составлен график на ближайшие 7 дней", any(x.plan_start and x.work_date >= today for x in shifts))
    r.step("Официанты связаны с логинами: видны продажи и чаевые", await s.scalar(select(StaffMember.id).where(
        StaffMember.restaurant_id == s.rid, StaffMember.login.isnot(None)).limit(1)))
    hours: dict[date, float] = defaultdict(float)
    for x in shifts:
        hours[x.work_date] += (team.shift_minutes(x.fact_start, x.fact_end) or 0) / 60
    r.series = s.by_day("Часы по дням", "number", {d: round(v, 1) for d, v in hours.items()})
    r.table("Зарплата", [("Сотрудник", "text"), ("Смен", "number"), ("Часов", "number"), ("Начислено", "money"), ("Выплачено", "money"), ("К выплате", "money")],
            [[x["name"], x["shifts"], x["hours"], x["accrued"], x["paid"], x["due"]] for x in rows])
    r.table("Продажи и дисциплина", [("Сотрудник", "text"), ("Продажи", "money"), ("Чаевые", "money"), ("Опозданий", "number"), ("Не вышел", "number")],
            [[x["name"], x["sales"], x["tips"], x["late"], x["missed"]] for x in rows])
    return r


async def _loyalty(s: Scope) -> Report:
    r = Report()
    guests = {g.id: g for g in (await s.db.execute(select(LoyaltyGuest).where(LoyaltyGuest.restaurant_id == s.rid))).scalars().all()}
    o = SalesOrder
    visits = (await s.db.execute(select(o.guest_id, func.count(o.id), func.sum(o.total - o.tip_amount), func.max(o.closed_at))
                                 .where(o.restaurant_id == s.rid, o.status == "CLOSED", o.guest_id.isnot(None))
                                 .group_by(o.guest_id))).all()

    async def bonus(start, end):
        return dict((await s.db.execute(select(BonusEntry.kind, func.sum(BonusEntry.amount)).where(
            BonusEntry.restaurant_id == s.rid, BonusEntry.created_at >= start, BonusEntry.created_at < end)
            .group_by(BonusEntry.kind))).all())

    now, before = await bonus(s.start, s.end), await bonus(s.prev_start, s.prev_end)
    sleeping = [v for v in visits if (s.now - v[3]).days >= SLEEPING_GUEST_DAYS]
    r.metric("Гостей в базе", len(guests))
    r.metric("Новых", sum(s.start <= g.created_at < s.end for g in guests.values()), "number",
             sum(s.prev_start <= g.created_at < s.prev_end for g in guests.values()), "up")
    r.metric("Пришли снова", share(sum(v[1] > 1 for v in visits), len(visits)), "percent")
    r.metric("Начислено бонусов", money(now.get("EARN") or 0), "money", money(before.get("EARN") or 0))
    r.metric("Списано бонусов", -money(now.get("SPEND") or 0), "money", -money(before.get("SPEND") or 0))
    r.metric("Бонусов на руках", sum((g.bonus_balance for g in guests.values()), ZERO), "money")
    today = (await restaurant_now(s.db, s.rid)).date()
    week = {((today + timedelta(days=i)).month, (today + timedelta(days=i)).day) for i in range(8)}
    birthdays = [g for g in guests.values() if g.birthday and (g.birthday.month, g.birthday.day) in week]
    if birthdays:
        r.alert("info", f"День рождения на этой неделе: {listing([g.name or g.phone for g in birthdays])}", "Поздравьте и начислите бонусы")
    if sleeping:
        r.alert("info", f"Не были больше {SLEEPING_GUEST_DAYS} дней: {len(sleeping)}", "Позвоните или пригласите с бонусом")
    r.step("В базе есть гости", guests)
    r.step("Гостей отмечают в счёте на кассе", visits)
    r.series = s.by_day("Новые гости по дням", "number", Counter(s.day_of(g.created_at) for g in guests.values()))
    top = sorted((v for v in visits if v[0] in guests), key=lambda v: -v[2])
    r.table("Лучшие гости", [("Гость", "text"), ("Визитов", "number"), ("Потратил", "money"), ("Бонусов", "money"), ("Последний визит", "datetime")],
            [[guests[i].name or guests[i].phone, n, total, guests[i].bonus_balance, iso(last)] for i, n, total, last in top[:TABLE_LIMIT]])
    return r


async def _delivery(s: Scope) -> Report:
    r = Report()
    d = DeliveryOrder

    async def load(start, end):
        return (await s.db.execute(select(d, SalesOrder.status).outerjoin(SalesOrder, SalesOrder.id == d.order_id).where(
            d.restaurant_id == s.rid, d.created_at >= start, d.created_at < end).order_by(d.id.desc()))).all()

    rows, before = await load(s.start, s.end), await load(s.prev_start, s.prev_end)

    def summary(items):
        kept = [x for x, _ in items if x.status != "CANCELLED"]
        total = sum((x.items_total + x.fee for x in kept), ZERO)
        return {"count": len(kept), "sum": total, "avg": money(total / len(kept)) if kept else None,
                "minutes": average(minutes(x.created_at, x.done_at) for x in kept if x.done_at),
                "cancelled": share(len(items) - len(kept), len(items))}

    now, prev = summary(rows), summary(before)
    r.metric("Заказов", now["count"], "number", prev["count"], "up")
    r.metric("Сумма", now["sum"], "money", prev["sum"], "up")
    r.metric("Средний заказ", now["avg"], "money", prev["avg"], "up")
    r.metric("От заказа до вручения", now["minutes"], "minutes", prev["minutes"], "down")
    r.metric("Отменено", now["cancelled"], "percent", prev["cancelled"], "down")
    active = (await s.db.execute(select(d, SalesOrder.status).outerjoin(SalesOrder, SalesOrder.id == d.order_id).where(
        d.restaurant_id == s.rid, d.status.in_(["NEW", "DONE"])))).all()
    waiting = [x for x, _ in active if x.status == "NEW" and minutes(x.created_at, s.now) > DELIVERY_ANSWER_MINUTES]
    if waiting:
        r.alert("critical", f"Ждут подтверждения дольше {DELIVERY_ANSWER_MINUTES} мин: {len(waiting)}", "Позвоните гостю и подтвердите заказ",
                items=[x.id for x in waiting])
    unpaid = [x for x, bill in active if x.status == "DONE" and bill == "OPEN"]
    if unpaid:
        r.alert("warning", f"Вручены, но не оплачены в кассе: {listing([f'№{x.id}' for x in unpaid])}", "Примите деньги у курьера и закройте счёт")
    r.step("Подключена касса", s.has(ModuleAccess.POS))
    r.step("Получен первый заказ", rows or before or await s.scalar(select(d.id).where(d.restaurant_id == s.rid).limit(1)))
    r.series = s.by_day("Заказы по дням", "number", Counter(s.day_of(x.created_at) for x, _ in rows if x.status != "CANCELLED"))
    for title, key in (("По видам", lambda x: delivery.KIND_TITLES[x.kind]), ("По курьерам", lambda x: x.courier)):
        groups: dict[str, list] = defaultdict(list)
        for x, bill in rows:
            if key(x) and x.status != "CANCELLED":
                groups[key(x)].append((x, bill))
        r.table(title, [("Название" if title == "По видам" else "Курьер", "text"), ("Заказов", "number"), ("Сумма", "money"), ("Время", "minutes")],
                [[k, summary(v)["count"], summary(v)["sum"], summary(v)["minutes"]] for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))])
    r.table("Отменённые", [("Заказ", "text"), ("Сумма", "money"), ("Причина", "text")],
            [[f"№{x.id}", x.items_total + x.fee, x.cancel_reason or ""] for x, _ in rows if x.status == "CANCELLED"][:TABLE_LIMIT])
    return r


BUILDERS = {
    ModuleAccess.MENU: _menu, ModuleAccess.ORDERING: _ordering, ModuleAccess.SERVICE_DISPATCH: _service_dispatch,
    ModuleAccess.GUEST_FINANCE: _guest_finance, ModuleAccess.RESERVATIONS: _reservations, ModuleAccess.KIOSK: _kiosk,
    ModuleAccess.KDS: _kds, ModuleAccess.POS: _pos, ModuleAccess.INVENTORY: _inventory, ModuleAccess.FINANCE: _finance,
    ModuleAccess.ANALYTICS: _analytics, ModuleAccess.STAFF: _staff, ModuleAccess.LOYALTY: _loyalty, ModuleAccess.DELIVERY: _delivery,
}
SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}


async def overview(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, date_from: date, date_to: date) -> dict:
    scope = Scope(db, restaurant, cfg, date_from, date_to)
    out, attention = [], []
    accounting = any(scope.has(m) for m in (ModuleAccess.POS, ModuleAccess.INVENTORY, ModuleAccess.FINANCE, ModuleAccess.ANALYTICS))
    insights = (await scope.dashboard())["insights"] if accounting else []
    for module, (title, tab, about) in MODULES.items():
        head = {"id": module, "title": title, "tab": tab, "about": about}
        if not scope.has(module):
            out.append({**head, "enabled": False, "status": "off", "metrics": [], "alerts": [], "setup": [], "series": None, "tables": []})
            continue
        report = await BUILDERS[module](scope)
        for i in insights:
            if INSIGHT_MODULE.get(i["area"]) == module and i["severity"] in ("critical", "warning"):
                # Выручка и фудкост за неполный день ни о чём не говорят: это в отчёт, а не в срочные
                report.alert(i["severity"], i["title"], i["action"], live=i["area"] not in ("Продажи", "Себестоимость", "Персонал"), items=i["items"])
        report.alerts.sort(key=lambda a: SEVERITY_RANK[a["severity"]])
        urgent = any(a["severity"] != "info" for a in report.alerts)
        status = "attention" if urgent else "setup" if any(not x["done"] for x in report.setup) else "ok"
        attention += [{**a, "module": module, "module_title": title} for a in report.alerts if a["severity"] != "info"]
        out.append({**head, "enabled": True, "status": status, "metrics": report.metrics, "alerts": report.alerts,
                    "setup": report.setup, "series": report.series, "tables": report.tables})
    return {"currency": restaurant.currency, "period": {"from": date_from.isoformat(), "to": date_to.isoformat()},
            "modules": out, "attention": sorted(attention, key=lambda a: SEVERITY_RANK[a["severity"]])}


async def compare(db: AsyncSession, restaurants: list[Restaurant], settings: dict[int, BackofficeSettings],
                  date_from: date, date_to: date) -> list[dict]:
    """Филиалы рядом. Суммы не складываются: у ресторанов могут быть разные валюты."""
    out = []
    for restaurant in restaurants:
        scope = Scope(db, restaurant, settings[restaurant.id], date_from, date_to)

        def orders_total(rows):
            return money(sum((o.total - o.tip_amount for o in rows), ZERO))

        has_pos = scope.has(ModuleAccess.POS)
        now = await analytics._closed_orders(db, restaurant.id, scope.start, scope.end) if has_pos else []
        before = await analytics._closed_orders(db, restaurant.id, scope.prev_start, scope.prev_end) if has_pos else []
        pnl = await analytics.profit_and_loss(db, restaurant.id, scope.start, scope.end) if has_pos else None
        requests = await scope.requests()
        bookings = await scope.scalar(select(func.count(TableReservation.id)).where(
            TableReservation.restaurant_id == restaurant.id, TableReservation.reservation_date >= date_from.isoformat(),
            TableReservation.reservation_date <= date_to.isoformat(), TableReservation.status != "CANCELLED"))
        out.append({
            "slug": restaurant.slug, "name": restaurant.name, "currency": restaurant.currency, "has_pos": has_pos,
            "revenue": orders_total(now) if has_pos else None, "revenue_previous": orders_total(before) if has_pos else None,
            "orders": len(now) if has_pos else None, "avg_check": money(orders_total(now) / len(now)) if now else None,
            "net_profit": pnl["net_profit"] if pnl else None, "food_cost_percent": pnl["food_cost_percent"] if pnl else None,
            "guest_orders": sum(o.request_type in ORDER_TYPES and bool(o.guest_session_id) and o.status != "CANCELLED" for o in requests),
            "bookings": bookings, "rating": average(o.nps_score for o in requests if o.nps_score)})
    return sorted(out, key=lambda x: (x["revenue"] is None, -(x["revenue"] or 0)))
