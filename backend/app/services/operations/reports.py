"""
Отчёты и срочные оповещения в Telegram.

Цифры те же, что во вкладке «Обзор»: сообщение собирается из того же отчёта, поэтому разойтись они не могут.
"""
import logging
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import BackofficeSettings, CashShift, ReportSettings, SalesOrder
from app.models.restaurant import Restaurant
from app.services.operations import kitchen
from app.services.operations.common import ZERO, business_date, get_settings, human, restaurant_now
from app.services.operations.overview import average, minutes, overview
from app.services.telegram_service import TelegramService, sanitize_tg

logger = logging.getLogger("video_menu.reports")

MESSAGE_LIMIT = 3900            # Telegram принимает 4096 знаков, запас на разметку
METRICS_PER_MODULE = 4
CHECK_EVERY = timedelta(minutes=5)
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
ICONS = {"critical": "🔴", "warning": "🟡", "info": "⚪"}


def show(value: Any, kind: str, currency: str) -> str:
    if value is None:
        return "—"
    return {"money": lambda: f"{human(value, 2)} {currency}", "percent": lambda: f"{human(value, 1)}%",
            "minutes": lambda: f"{human(value, 1)} мин", "rating": lambda: f"{human(value, 1)} из 5",
            "number": lambda: human(value, 1)}.get(kind, lambda: str(value))()


def change(metric: dict) -> str:
    """« (больше на 12%)». Доли сравниваются в пунктах."""
    now, before = metric["value"], metric["previous"]
    if now is None or before is None:
        return ""
    now, before = float(now), float(before)
    if metric["kind"] in ("percent", "rating"):
        diff, unit = now - before, " п.п." if metric["kind"] == "percent" else ""
    elif before:
        diff, unit = (now - before) / abs(before) * 100, "%"
    else:
        return ""
    if abs(diff) < 0.1:
        return ""
    good = metric["better"] and (diff > 0) == (metric["better"] == "up")
    mark = "🟢" if good else "🔴" if metric["better"] else ""
    return f" ({'+' if diff > 0 else '−'}{human(abs(diff), 1)}{unit}{f' {mark}' if mark else ''})"


def readable(text: str) -> str:
    return sanitize_tg(re.sub(r"(\d)\.(\d+)(?=%| мин)", r"\1,\2", text))


def alert_keys(alert: dict) -> set[str]:
    """
    Из чего состоит проблема. Сравниваем по составу, а не по тексту: когда один из трёх товаров привезли,
    повторять сообщение об остальных двух незачем.
    """
    head = re.sub(r"\d+", "#", alert["text"].split(":")[0] if alert["items"] else alert["text"])
    return {f"{alert['module']}|{head}|{item}" for item in (alert["items"] or [""])}


def day_title(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]}"


def split(blocks: list[str]) -> list[str]:
    """Собирает блоки в сообщения, не разрывая разметку: блок длиннее лимита режется по строкам."""
    out, current = [], ""
    for block in blocks:
        for piece in ([block] if len(block) <= MESSAGE_LIMIT else block.split("\n")):
            piece = piece[:MESSAGE_LIMIT]
            if current and len(current) + len(piece) + 2 > MESSAGE_LIMIT:
                out.append(current)
                current = piece
            else:
                current = f"{current}\n\n{piece}" if current and piece in blocks else f"{current}\n{piece}" if current else piece
    return out + [current] if current else out


def digest(report: dict, name: str, title: str, skip: list, footer: str) -> list[str]:
    """Сообщение владельцу: по каждому модулю главные цифры, затем что требует внимания."""
    currency = report["currency"] or ""
    blocks, silent = [f"📊 <b>{sanitize_tg(name)}</b>\n{sanitize_tg(title)}"], []
    modules = [m for m in report["modules"] if m["enabled"] and m["id"] not in skip]
    attention = [a for a in report["attention"] if a["module"] not in skip]
    if attention:
        blocks.append("<b>Требует внимания</b>\n" + "\n".join(
            f"{ICONS[a['severity']]} {sanitize_tg(a['module_title'])}: {readable(a['text']).rstrip('.')}. {readable(a['action'])}" for a in attention[:12])
            + (f"\nи ещё {len(attention) - 12}, полный список в панели" if len(attention) > 12 else ""))
    else:
        blocks.append("🟢 Срочных дел нет")
    for m in modules:
        useful = [x for x in m["metrics"] if x["value"] is not None and (float(x["value"]) or float(x["previous"] or 0))]
        if not useful:
            silent.append(m["title"])
            continue
        blocks.append(f"<b>{sanitize_tg(m['title'])}</b>\n" + "\n".join(
            f"{sanitize_tg(x['label'])}: <b>{sanitize_tg(show(x['value'], x['kind'], currency))}</b>{change(x)}" for x in useful[:METRICS_PER_MODULE]))
    if silent:
        blocks.append(f"Без движения: {sanitize_tg(', '.join(silent))}")
    return split(blocks + [f"<i>{sanitize_tg(footer)}</i>"])


async def period_digest(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, date_from: date, date_to: date,
                        skip: list) -> list[str]:
    if date_from == date_to:
        title = f"{day_title(date_from)}, {WEEKDAYS[date_from.weekday()]}"
        footer = "Сравнение с тем же днём неделю назад"
    else:
        title = f"{day_title(date_from)} — {day_title(date_to)}"
        footer = "Сравнение с таким же периодом до этого"
    report = await overview(db, restaurant, cfg, date_from, date_to)
    return digest(report, restaurant.name, title, skip, f"{footer}. Подробности: панель управления, раздел «Обзор»")


async def kitchen_digest(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings) -> list[str]:
    """Утренняя сводка шефу. Денег в ней нет."""
    data = await kitchen.board(db, restaurant, cfg)

    def section(title: str, rows: list[str]) -> Optional[str]:
        return f"<b>{title}</b>\n" + "\n".join(f"• {sanitize_tg(r)}" for r in rows[:25]) if rows else None

    def amount(value, unit):
        return f"{human(value, 2)} {unit}"

    sections = [
        section("Заготовить", [f"{x['name']}: {amount(x['quantity'], x['unit'])}, есть {amount(x['stock'], x['unit'])}" for x in data["prepare"]]),
        section("Использовать первым, истекает срок", [
            f"{x['name']}: {amount(x['quantity'], x['unit'])}, " + ("срок вышел" if x["days_left"] < 0 else "сегодня последний день" if not x["days_left"] else f"осталось {x['days_left']} дн.")
            for x in data["expiring"]]),
        section("Заканчивается", [f"{x['name']}: {amount(x['stock'], x['unit'])}" + (f", хватит на {human(x['days_left'], 1)} дн." if x["days_left"] is not None else "")
                                  for x in data["running_out"]]),
        section("Ждём поставку", [f"{x['supplier']}{', опаздывает на ' + str(x['late_days']) + ' дн.' if x['late_days'] else ''}: {', '.join(x['items'][:8])}" for x in data["arriving"]]),
        section("На стопе", [x["name"] for x in data["stopped"]]),
    ]
    today = business_date(cfg, datetime.utcnow())
    return split([f"👨‍🍳 <b>Кухня, {sanitize_tg(restaurant.name)}</b>\n{day_title(today)}"] + ([s for s in sections if s] or ["Всё в порядке: запасы есть, сроки в норме"]))


async def report_settings(db: AsyncSession, rid: int) -> ReportSettings:
    row = await db.get(ReportSettings, rid)
    if row is None:
        row = ReportSettings(restaurant_id=rid, is_enabled=False, send_time="09:00", weekly=True, monthly=True,
                             alerts_enabled=True, skip_modules=[], active_alerts=[])
        db.add(row)
        await db.flush()
    return row


async def deliver(restaurant: Restaurant, chat_id: Optional[str], messages: list[str]) -> Optional[str]:
    """Возвращает текст ошибки или None. Причину видно в настройках отчётов."""
    if not restaurant.telegram_bot_token:
        return "Не указан токен бота"
    if not chat_id:
        return "Не указан чат"
    for message in messages:
        try:
            ok = await TelegramService.send_message(restaurant.telegram_bot_token, chat_id, message, exact_chat=True)
        except Exception as error:
            logger.warning("Отчёт не отправлен: %s", type(error).__name__)
            ok = False
        if not ok:
            return "Telegram не принял сообщение. Проверьте ID чата и напишите боту /start"
    return None


def due_periods(settings: ReportSettings, today: date) -> list[tuple[date, date]]:
    """Вчерашний день каждый день, неделя по понедельникам, месяц первого числа."""
    yesterday = today - timedelta(days=1)
    out = [(yesterday, yesterday)]
    if settings.weekly and today.weekday() == 0:
        out.append((today - timedelta(days=7), yesterday))
    if settings.monthly and today.day == 1:
        out.append((yesterday.replace(day=1), yesterday))
    return out


async def run_daily(db: AsyncSession, restaurant: Restaurant, settings: ReportSettings) -> bool:
    """Отправляет утренние отчёты, если пришло время. Отметка ставится одним UPDATE: второй процесс её не получит."""
    cfg = await get_settings(db, restaurant.id)
    local = await restaurant_now(db, restaurant.id)
    today = business_date(cfg, datetime.utcnow())
    if local.strftime("%H:%M") < settings.send_time or local.date() != today:
        return False
    claimed = await db.execute(update(ReportSettings).where(
        ReportSettings.restaurant_id == restaurant.id, or_(ReportSettings.last_daily.is_(None), ReportSettings.last_daily < today))
        .values(last_daily=today).execution_options(synchronize_session=False))
    await db.commit()
    if not claimed.rowcount:
        return False
    error = None
    if settings.chat_id:
        for start, end in due_periods(settings, today):
            error = await deliver(restaurant, settings.chat_id, await period_digest(db, restaurant, cfg, start, end, settings.skip_modules or [])) or error
    if settings.kitchen_chat_id:
        error = await deliver(restaurant, settings.kitchen_chat_id, await kitchen_digest(db, restaurant, cfg)) or error
    settings.last_error, settings.last_sent_at = error, settings.last_sent_at if error else datetime.utcnow()
    await db.commit()
    return True


async def run_alerts(db: AsyncSession, restaurant: Restaurant, settings: ReportSettings) -> list[str]:
    """
    Срочное сразу, но один раз: пока проблема не решена, повторов нет. Решилась и вернулась — придёт снова.
    Возвращает отправленные тексты.
    """
    now = datetime.utcnow()
    claimed = await db.execute(update(ReportSettings).where(
        ReportSettings.restaurant_id == restaurant.id, or_(ReportSettings.checked_at.is_(None), ReportSettings.checked_at <= now - CHECK_EVERY))
        .values(checked_at=now).execution_options(synchronize_session=False))
    await db.commit()
    if not claimed.rowcount:
        return []
    await db.refresh(settings)
    cfg = await get_settings(db, restaurant.id)
    today = business_date(cfg, now)
    skip = settings.skip_modules or []
    current = [a for a in (await overview(db, restaurant, cfg, today, today))["attention"]
               if a["severity"] == "critical" and a["live"] and a["module"] not in skip]
    known = set(settings.active_alerts or [])
    fresh = [a for a in current if alert_keys(a) - known]
    error = None
    if fresh:
        lines = [f"🔴 {sanitize_tg(a['module_title'])}: {readable(a['text'])}\n{readable(a['action'])}" for a in fresh]
        error = await deliver(restaurant, settings.chat_id, split([f"<b>{sanitize_tg(restaurant.name)}</b>, срочно"] + lines))
        settings.last_error = error
    active = {key for a in current for key in alert_keys(a)}
    settings.active_alerts = sorted(active & known if error else active)
    await db.commit()
    return [] if error else [a["text"] for a in fresh]


async def run_all(db: AsyncSession) -> None:
    rows = (await db.execute(select(Restaurant.id).join(ReportSettings, ReportSettings.restaurant_id == Restaurant.id).where(
        ReportSettings.is_enabled.is_(True), Restaurant.telegram_bot_token.isnot(None)))).scalars().all()
    for rid in rows:
        try:
            restaurant, settings = await db.get(Restaurant, rid), await db.get(ReportSettings, rid)
            await run_daily(db, restaurant, settings)
            if settings.alerts_enabled and settings.chat_id:
                await run_alerts(db, restaurant, settings)
        except Exception:   # сбой одного ресторана не должен оставить без отчётов остальные
            logger.exception("Отчёт ресторана %s не построен", rid)
            await db.rollback()


async def event_target(db: AsyncSession, restaurant: Restaurant, module: str) -> Optional[tuple[str, str]]:
    """Куда слать событие кассы сразу. None — оповещения выключены."""
    row = await db.get(ReportSettings, restaurant.id)
    ready = row and row.is_enabled and row.alerts_enabled and row.chat_id and restaurant.telegram_bot_token
    return (restaurant.telegram_bot_token, row.chat_id) if ready and module not in (row.skip_modules or []) else None


async def shift_summary(db: AsyncSession, restaurant: Restaurant, shift: CashShift) -> str:
    """Итог смены: сколько заработали и сошлась ли касса."""
    currency = restaurant.currency or ""
    rows = (await db.execute(select(SalesOrder.total, SalesOrder.tip_amount, SalesOrder.opened_at, SalesOrder.closed_at).where(
        SalesOrder.shift_id == shift.id, SalesOrder.status == "CLOSED"))).all()
    revenue = sum((r.total - r.tip_amount for r in rows), ZERO)
    lines = [f"🧾 <b>Смена №{shift.id} закрыта</b>, {sanitize_tg(restaurant.name)}", f"Кассир: {sanitize_tg(shift.closed_by)}",
             f"Выручка: <b>{show(revenue, 'money', currency)}</b>, счетов {len(rows)}"]
    if rows:
        lines += [f"Средний чек: {show(revenue / len(rows), 'money', currency)}",
                  f"Среднее время стола: {show(average(minutes(r.opened_at, r.closed_at) for r in rows), 'minutes', currency)}"]
    lines.append(f"Наличных в кассе: {show(shift.actual_cash, 'money', currency)}")
    lines.append("🟢 Касса сошлась" if not shift.difference else
                 f"{'🔴 Недостача' if shift.difference < 0 else '🟡 Излишек'}: <b>{show(abs(shift.difference), 'money', currency)}</b>")
    return "\n".join(lines)


def refund_text(restaurant: Restaurant, order: SalesOrder, amount: Decimal, reason: str, user: str) -> str:
    return (f"↩️ <b>Возврат {show(amount, 'money', restaurant.currency or '')}</b>, {sanitize_tg(restaurant.name)}\n"
            f"Счёт №{order.id}, {sanitize_tg(order.table_number)}\nПричина: {sanitize_tg(reason)}\nОформил: {sanitize_tg(user)}")


async def handle_command(bot_token: str, message: dict, db: AsyncSession) -> None:
    """/start отвечает номером чата, /report и /week — отчётом, но только в чатах, указанных в настройках."""
    text, chat = (message.get("text") or "").strip(), str((message.get("chat") or {}).get("id") or "")
    if not chat or not text.startswith("/"):
        return
    command = text.split()[0].split("@")[0].lower()
    rows = (await db.execute(select(Restaurant, ReportSettings).join(ReportSettings, ReportSettings.restaurant_id == Restaurant.id).where(
        Restaurant.telegram_bot_token == bot_token, or_(ReportSettings.chat_id == chat, ReportSettings.kitchen_chat_id == chat)))).all()
    replies: list[str] = []
    if command in ("/report", "/week"):
        for restaurant, settings in rows:
            cfg = await get_settings(db, restaurant.id)
            today = business_date(cfg, datetime.utcnow())
            if settings.chat_id == chat:
                start = today if command == "/report" else today - timedelta(days=6)
                replies += await period_digest(db, restaurant, cfg, start, today, settings.skip_modules or [])
            else:
                replies += await kitchen_digest(db, restaurant, cfg)
        await db.commit()
    elif command in ("/start", "/id"):
        replies = ["Этот чат подключён. Команды: /report — сегодня, /week — последние 7 дней" if rows else
                   f"Номер этого чата: <code>{sanitize_tg(chat)}</code>\nВставьте его в панели: «Обзор», «Отчёты в Telegram»"]
    for reply in replies:
        await TelegramService.send_message(bot_token, chat, reply, exact_chat=True)
