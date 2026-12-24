"""Контроль поставщиков: прайс-листы, рекламации, сроки поставок, договоры и дела."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import (
    BackofficeSettings, FinanceTransaction, Ingredient, PurchaseOrder, StockDocument, Supplier, SupplierClaim,
    SupplierNote, SupplierPrice,
)
from app.models.restaurant import Restaurant
from app.services.operations.analytics import supplier_balances
from app.services.operations.common import ZERO, business_date, human, iso, money

RESOLUTIONS = {"REPLACED": "Заменили", "DISCOUNT": "Дали скидку или вернули деньги", "REJECTED": "Отказали"}
DUE_SOON_DAYS = 3
CONTRACT_WARN_DAYS = 30
PRICE_WINDOW_DAYS = 30
SEVERITY = {"critical": 0, "warning": 1, "info": 2}
MAX_PRICE_ROWS = 2000


def normalize(name: str) -> str:
    return re.sub(r"\s+", " ", name.lower().replace("ё", "е")).strip(" .,;")


def number(raw: str) -> Optional[Decimal]:
    """«1 250,50 с.» → 1250.50"""
    found = re.search(r"\d[\d\s\u00a0]*(?:[.,]\d+)?", raw)
    if not found or "-" in raw:
        return None
    try:
        return Decimal(re.sub(r"[\s\u00a0]", "", found.group()).replace(",", "."))
    except InvalidOperation:
        return None


def parse_price_list(text: str) -> tuple[list[dict], list[dict]]:
    """
    Прайс из файла CSV или скопированных ячеек Excel: название, цена, минимальный заказ.
    Порядок столбцов берётся из заголовка, без заголовка — первые три столбца.
    """
    lines = [line for line in text.replace("\ufeff", "").splitlines() if line.strip()]
    if not lines:
        raise HTTPException(status_code=400, detail="Прайс-лист пустой")
    if len(lines) > MAX_PRICE_ROWS:
        raise HTTPException(status_code=400, detail=f"В прайс-листе больше {MAX_PRICE_ROWS} строк")
    separator = next((s for s in ("\t", ";", "|") if s in lines[0]), ",")

    def cells(line: str) -> list[str]:
        return [c.strip().strip('"').strip() for c in line.split(separator)]

    header = [c.lower() for c in cells(lines[0])]

    def column(marks: tuple, default: int) -> int:
        return next((i for i, c in enumerate(header) if any(m in c for m in marks)), default)

    has_header = any("цен" in c or "price" in c for c in header)
    name_at, price_at, minimum_at = (column(("наимен", "назван", "товар", "name"), 0), column(("цен", "price"), 1),
                                     column(("мин", "min"), -1)) if has_header else (0, 1, 2)
    rows, skipped = [], []
    for index, line in enumerate(lines[1:] if has_header else lines, 2 if has_header else 1):
        parts = cells(line)
        name = parts[name_at] if name_at < len(parts) else ""
        price = number(parts[price_at]) if price_at < len(parts) else None
        if not name:
            continue
        if not price:
            skipped.append({"row": index, "name": name[:160], "reason": "Цена не распознана"})
            continue
        minimum = number(parts[minimum_at]) if 0 <= minimum_at < len(parts) else None
        rows.append({"row": index, "name": name[:160], "price": price, "min_quantity": minimum})
    return rows, skipped


async def match_price_list(db: AsyncSession, rid: int, text: str) -> dict:
    """Сопоставляет строки с номенклатурой по названию. Ничего не записывает: решение за человеком."""
    rows, skipped = parse_price_list(text)
    known = {normalize(name): i for i, name in (await db.execute(select(Ingredient.id, Ingredient.name).where(
        Ingredient.restaurant_id == rid, Ingredient.is_active.is_(True)))).all()}
    return {"rows": [{**r, "ingredient_id": known.get(normalize(r["name"]))} for r in rows], "skipped": skipped}


async def _deliveries(db: AsyncSession, rid: int, cfg: BackofficeSettings) -> dict[int, list]:
    """Принятые заявки: обещанный день и день последней приёмки."""
    received: dict[int, datetime] = {}
    for order_id, posted in (await db.execute(select(StockDocument.purchase_order_id, StockDocument.posted_at).where(
            StockDocument.restaurant_id == rid, StockDocument.doc_type == "RECEIPT", StockDocument.status == "POSTED",
            StockDocument.purchase_order_id.isnot(None)))).all():
        received[order_id] = max(posted, received.get(order_id, posted))
    out: dict[int, list] = defaultdict(list)
    for p in (await db.execute(select(PurchaseOrder.id, PurchaseOrder.supplier_id, PurchaseOrder.expected_date).where(
            PurchaseOrder.restaurant_id == rid, PurchaseOrder.status == "RECEIVED"))).all():
        if p.id in received:
            out[p.supplier_id].append((p.expected_date, business_date(cfg, received[p.id])))
    return out


async def scores(db: AsyncSession, rid: int, cfg: BackofficeSettings) -> dict[int, dict]:
    """Надёжность: доля поставок в срок и доля брака от принятой суммы."""
    deliveries = await _deliveries(db, rid, cfg)
    balances = await supplier_balances(db, rid)
    defects: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for supplier_id, quantity, price in (await db.execute(select(
            SupplierClaim.supplier_id, SupplierClaim.quantity, SupplierClaim.price).where(SupplierClaim.restaurant_id == rid))).all():
        defects[supplier_id] += quantity * price
    out = {}
    for supplier_id, balance in balances.items():
        timed = [(got - due).days for due, got in deliveries[supplier_id] if due]
        handled = balance["received"] + defects[supplier_id]
        out[supplier_id] = {
            **balance, "deliveries": len(deliveries[supplier_id]),
            "on_time_percent": round(sum(d <= 0 for d in timed) / len(timed) * 100, 1) if timed else None,
            "avg_delay_days": round(sum(max(0, d) for d in timed) / len(timed), 1) if timed else None,
            "defect_amount": money(defects[supplier_id]),
            "defect_percent": round(float(defects[supplier_id] / handled * 100), 1) if handled else None}
    return out


async def alerts(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings) -> list[dict]:
    """Что требует звонка или решения. Считается на лету, поэтому исчезает, как только вопрос закрыт."""
    rid, currency = restaurant.id, restaurant.currency or ""
    today = business_date(cfg, datetime.utcnow())
    suppliers = {s.id: s for s in (await db.execute(select(Supplier).where(Supplier.restaurant_id == rid))).scalars().all()}
    out = []

    def add(supplier_id: int, kind: str, severity: str, text: str, action: str, items: tuple = ()):
        s = suppliers[supplier_id]
        out.append({"supplier_id": s.id, "supplier": s.name, "phone": s.phone, "kind": kind, "severity": severity, "text": text, "action": action, "items": [f"{s.name} {i}" for i in items]})

    late, undated = defaultdict(list), defaultdict(list)
    for p in (await db.execute(select(PurchaseOrder).where(
            PurchaseOrder.restaurant_id == rid, PurchaseOrder.status.in_(["SENT", "PARTIAL"])))).scalars().all():
        if p.expected_date is None:
            undated[p.supplier_id].append(p)
        elif p.expected_date < today:
            late[p.supplier_id].append(p)
    for sid, rows in late.items():
        days = (today - min(p.expected_date for p in rows)).days
        add(sid, "late", "critical", f"Опаздывает поставка на {days} дн.: заявки {', '.join(f'№{p.id}' for p in rows)}", "Узнайте, где товар, или закажите у другого", tuple(p.id for p in rows))
    for sid, rows in undated.items():
        add(sid, "undated", "info", f"Не указан день поставки: заявки {', '.join(f'№{p.id}' for p in rows)}", "Уточните дату, чтобы видеть опоздания")

    for sid, b in (await supplier_balances(db, rid)).items():
        if b["overdue"] > 0:
            add(sid, "overdue", "critical", f"Просрочена оплата {human(b['overdue'])} {currency}", "Оплатите или согласуйте отсрочку")
    receipts = (await db.execute(select(StockDocument.supplier_id, StockDocument.total, StockDocument.posted_at).where(
        StockDocument.restaurant_id == rid, StockDocument.doc_type == "RECEIPT", StockDocument.status == "POSTED",
        StockDocument.supplier_id.isnot(None)).order_by(StockDocument.posted_at.desc()))).all()
    debts = await supplier_balances(db, rid)
    unpaid = {sid: b["debt"] for sid, b in debts.items()}
    soon: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for r in receipts:   # долг — это последние неоплаченные накладные
        part = min(max(unpaid.get(r.supplier_id, ZERO), ZERO), r.total)
        unpaid[r.supplier_id] = unpaid.get(r.supplier_id, ZERO) - part
        due = business_date(cfg, r.posted_at) + timedelta(days=suppliers[r.supplier_id].payment_terms_days)
        if part > 0 and today <= due <= today + timedelta(days=DUE_SOON_DAYS):
            soon[r.supplier_id] += part
    for sid, amount in soon.items():
        if debts[sid]["overdue"] <= 0:
            add(sid, "due", "warning", f"В ближайшие {DUE_SOON_DAYS} дня платить {human(amount)} {currency}", "Подготовьте деньги на счёте")

    for c in (await db.execute(select(SupplierClaim).where(
            SupplierClaim.restaurant_id == rid, SupplierClaim.status != "CLOSED"))).scalars().all():
        sent = c.status == "SENT"
        add(c.supplier_id, "claim", "info" if sent else "warning", f"Брак: {c.ingredient.name}, {c.quantity.normalize():f} {c.ingredient.unit}",
            "Предъявлена, ждём решения" if sent else "Отправьте поставщику рекламацию")

    grown = defaultdict(list)
    since = datetime.utcnow() - timedelta(days=PRICE_WINDOW_DAYS)
    for p in (await db.execute(select(SupplierPrice).where(
            SupplierPrice.restaurant_id == rid, SupplierPrice.changed_at >= since, SupplierPrice.previous_price > 0))).scalars().all():
        percent = (p.price - p.previous_price) / p.previous_price * 100
        if percent >= cfg.price_growth_alert_percent:
            grown[p.supplier_id].append((percent, p.ingredient.name))
    for sid, rows in grown.items():
        percent, name = max(rows)
        add(sid, "price", "warning", f"Поднял цены: {len(rows)} поз., больше всего {name} +{percent:.0f}%", "Сравните с другими поставщиками")

    for n in (await db.execute(select(SupplierNote).where(
            SupplierNote.restaurant_id == rid, SupplierNote.kind == "TASK", SupplierNote.is_done.is_(False),
            SupplierNote.due_date <= today))).scalars().all():
        add(n.supplier_id, "task", "warning" if n.due_date < today else "info", n.text, "Сделать сегодня" if n.due_date == today else "Срок прошёл")

    for s in suppliers.values():
        if s.is_active and s.contract_until:
            days = (s.contract_until - today).days
            if days <= CONTRACT_WARN_DAYS:
                add(s.id, "contract", "warning", "Договор истёк" if days < 0 else f"Договор закончится через {days} дн.", "Продлите договор")
    return sorted(out, key=lambda a: (SEVERITY[a["severity"]], a["supplier"]))


def claim_json(c: SupplierClaim, supplier: str) -> dict:
    return {"id": c.id, "supplier_id": c.supplier_id, "supplier": supplier, "name": c.ingredient.name, "unit": c.ingredient.unit,
            "quantity": c.quantity, "amount": money(c.quantity * c.price), "reason": c.reason, "status": c.status,
            "resolution": RESOLUTIONS.get(c.resolution), "note": c.note, "document_id": c.document_id, "created_at": iso(c.created_at)}


def price_json(p: SupplierPrice) -> dict:
    return {"id": p.id, "ingredient_id": p.ingredient_id, "name": p.ingredient.name, "unit": p.ingredient.unit, "price": p.price,
            "previous_price": p.previous_price, "min_quantity": p.min_quantity, "updated_at": iso(p.updated_at),
            "change_percent": round(float((p.price - p.previous_price) / p.previous_price * 100), 1) if p.previous_price else None}


async def card(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, s: Supplier) -> dict:
    prices = (await db.execute(select(SupplierPrice).where(SupplierPrice.supplier_id == s.id))).scalars().all()
    market: dict[int, Decimal] = {}
    for ingredient_id, price in (await db.execute(select(SupplierPrice.ingredient_id, SupplierPrice.price).where(
            SupplierPrice.restaurant_id == restaurant.id, SupplierPrice.supplier_id != s.id, SupplierPrice.price > 0))).all():
        market[ingredient_id] = min(price, market.get(ingredient_id, price))
    claims = (await db.execute(select(SupplierClaim).where(SupplierClaim.supplier_id == s.id).order_by(SupplierClaim.id.desc()))).scalars().all()
    notes = (await db.execute(select(SupplierNote).where(SupplierNote.supplier_id == s.id)
                              .order_by(SupplierNote.is_done, SupplierNote.id.desc()).limit(100))).scalars().all()
    documents = (await db.execute(select(StockDocument).where(
        StockDocument.supplier_id == s.id, StockDocument.status == "POSTED").order_by(StockDocument.id.desc()).limit(50))).scalars().all()
    payments = (await db.execute(select(FinanceTransaction).where(FinanceTransaction.supplier_id == s.id)
                                 .order_by(FinanceTransaction.id.desc()).limit(50))).scalars().all()
    return {
        "score": (await scores(db, restaurant.id, cfg))[s.id],
        "alerts": [a for a in await alerts(db, restaurant, cfg) if a["supplier_id"] == s.id],
        "prices": sorted(({**price_json(p), "best_elsewhere": market.get(p.ingredient_id)} for p in prices), key=lambda p: p["name"]),
        "claims": [claim_json(c, s.name) for c in claims],
        "notes": [{"id": n.id, "kind": n.kind, "text": n.text, "due_date": n.due_date.isoformat() if n.due_date else None,
                   "is_done": n.is_done, "created_by": n.created_by, "created_at": iso(n.created_at)} for n in notes],
        "documents": [{"id": d.id, "doc_type": d.doc_type, "external_number": d.external_number, "total": d.total, "posted_at": iso(d.posted_at)} for d in documents],
        "payments": [{"id": t.id, "amount": -t.amount, "comment": t.comment, "occurred_at": iso(t.occurred_at)} for t in payments],
    }
