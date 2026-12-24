"""Все отчёты одним файлом Excel. Формат XLSX — это ZIP с XML, поэтому отдельная библиотека не нужна."""
import io
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Iterable
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.licensing import ModuleAccess, module_enabled
from app.models.operations import BackofficeSettings, FinanceTransaction
from app.models.restaurant import Restaurant
from app.services.operations import analytics, insight, planning, team
from app.services.operations.common import period_bounds, zone

Sheet = tuple[str, list[str], Iterable[Iterable[Any]]]
FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"


def _cell(value: Any, style: int = 0) -> str:
    if value is None or value == "":
        return "<c/>"
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return f'<c s="{style}"><v>{value}</v></c>'
    # Строка записана как текст: формулу, которую гость вписал в комментарий, Excel не выполнит
    return f'<c s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(FORBIDDEN.sub("", str(value)))}</t></is></c>'


def workbook(sheets: list[Sheet]) -> bytes:
    """Имя листа Excel ограничивает 31 знаком без []:*?/\\."""
    buffer = io.BytesIO()
    numbers = range(1, len(sheets) + 1)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("[Content_Types].xml", f'{XML}<Types xmlns="{PACKAGE}/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     f'<Override PartName="/xl/workbook.xml" ContentType="{TYPE}.sheet.main+xml"/>'
                     f'<Override PartName="/xl/styles.xml" ContentType="{TYPE}.styles+xml"/>'
                     + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{TYPE}.worksheet+xml"/>' for i in numbers) + "</Types>")
        out.writestr("_rels/.rels", f'{XML}<Relationships xmlns="{PACKAGE}/relationships">'
                     f'<Relationship Id="rId1" Type="{RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        out.writestr("xl/_rels/workbook.xml.rels", f'{XML}<Relationships xmlns="{PACKAGE}/relationships">'
                     + "".join(f'<Relationship Id="rId{i}" Type="{RELS}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in numbers)
                     + f'<Relationship Id="rId{len(sheets) + 1}" Type="{RELS}/styles" Target="styles.xml"/></Relationships>')
        names = [escape(re.sub(r"[\[\]:*?/\\]", " ", title)[:31], {'"': "&quot;"}) for title, _, _ in sheets]
        out.writestr("xl/workbook.xml", f'{XML}<workbook xmlns="{MAIN}" xmlns:r="{RELS}"><sheets>'
                     + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in zip(numbers, names)) + "</sheets></workbook>")
        out.writestr("xl/styles.xml", f'{XML}<styleSheet xmlns="{MAIN}">'
                     '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                     '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                     '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
                     '<cellXfs count="2"><xf xfId="0"/><xf xfId="0" fontId="1" applyFont="1"/></cellXfs>'
                     '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        for i, (_, header, rows) in zip(numbers, sheets):
            rows = [list(r) for r in rows]
            widths = [min(60, max([len(str(h)), *(len(str(r[c])) for r in rows[:200] if c < len(r) and r[c] is not None)]) + 2)
                      for c, h in enumerate(header)]
            out.writestr(f"xl/worksheets/sheet{i}.xml", f'{XML}<worksheet xmlns="{MAIN}">'
                         '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                         "<cols>" + "".join(f'<col min="{c}" max="{c}" width="{w}" customWidth="1"/>' for c, w in enumerate(widths, 1)) + "</cols><sheetData>"
                         + "<row>" + "".join(_cell(h, 1) for h in header) + "</row>"
                         + "".join("<row>" + "".join(_cell(v) for v in r) + "</row>" for r in rows) + "</sheetData></worksheet>")
    return buffer.getvalue()


def pnl_rows(pnl: dict) -> list[list]:
    parts = pnl["revenue_parts"]
    return [["Выручка без чаевых", pnl["revenue"]], ["  блюда со скидками", parts["dishes"]], ["  сервисный сбор", parts["service"]],
            ["  доставка", parts["delivery"]], ["Себестоимость блюд", -pnl["cogs"]], ["Потери сырья", -pnl["losses"]],
            ["Валовая прибыль", pnl["gross_profit"]], *[[x["name"], x["amount"]] for x in pnl["lines"]],
            ["Чистая прибыль", pnl["net_profit"]], ["Рентабельность, %", pnl["net_margin_percent"]],
            ["Фудкост, % от выручки блюд", pnl["food_cost_percent"]], ["Зарплата, % выручки", pnl["labour_percent"]],
            ["Прайм-кост: сырьё и зарплата", pnl["prime_cost"]], ["Прайм-кост, % выручки", pnl["prime_cost_percent"]],
            ["Точка безубыточности, выручка", pnl["break_even"]]]


async def build(db: AsyncSession, restaurant: Restaurant, cfg: BackofficeSettings, date_from: date, date_to: date,
                finance: bool, payroll: bool) -> bytes:
    """finance и payroll — права сотрудника: журнал денег и зарплаты видит не каждый, кому открыта аналитика."""
    rid = restaurant.id
    d = await analytics.dashboard(db, restaurant, cfg, date_from, date_to)
    deep = await insight.deep_report(db, restaurant, cfg, date_from, date_to)
    seat, guests = deep["seating"], deep["retention"]
    totals, before = d["totals"], d["previous"]
    sheets: list[Sheet] = [
        ("Сводка", ["Показатель", "За период", "Прошлый период"], [
            ["Период", f"{date_from:%d.%m.%Y} — {date_to:%d.%m.%Y}", None], ["Валюта", restaurant.currency, None],
            *[[title, totals[key], before[key]] for title, key in (
                ("Выручка без чаевых", "revenue"), ("Счетов", "orders"), ("Гостей", "guests"), ("Средний чек", "avg_check"),
                ("Выручка на гостя", "revenue_per_guest"), ("Чаевые", "tips"), ("Скидки", "discounts"), ("Минут за столом", "avg_table_minutes"))]]),
        ("Прибыль и убытки", ["Статья", "Сумма"], pnl_rows(d["pnl"])),
        ("Подсказки", ["Раздел", "Что происходит", "Что сделать", "Сумма"], [[i["area"], i["title"], i["action"], i["impact"]] for i in d["insights"]]),
        ("По дням", ["Дата", "Выручка", "Счетов", "Себестоимость"], [[x["date"], x["revenue"], x["orders"], x["cost"]] for x in d["by_day"]]),
        ("Дни недели", ["День", "Дней в периоде", "Средняя выручка", "Счетов", "Гостей", "Средний чек"],
         [[x["weekday"], x["days"], x["revenue"], x["orders"], x["guests"], x["avg_check"]] for x in deep["weekdays"]]),
        ("По часам", ["Час", "Выручка", "Счетов"], [[f"{x['hour']:02d}:00", x["revenue"], x["orders"]] for x in d["by_hour"]]),
        ("Блюда", ["Блюдо", "Раздел", "ABC", "Продано", "Выручка", "Себестоимость", "Прибыль", "Фудкост, %"],
         [[x["name"], x["category"], x["abc"], x["quantity"], x["revenue"], x["cost"], x["profit"], x["food_cost_percent"]] for x in d["dishes"]]),
        ("Разделы меню", ["Раздел", "Продано", "Выручка"], [[x["category"], x["quantity"], x["revenue"]] for x in d["by_category"]]),
        ("Из чего выручка", ["Часть", "Сумма"], [[x["name"], x["amount"]] for x in d["revenue_parts"]]),
        ("Модификаторы", ["Блюдо", "Опция", "Раз", "Доля порций, %", "Цена сейчас", "Сумма по цене сейчас"],
         [[x["dish"], x["option"], x["quantity"], x["share"], x["price"], x["revenue"]] for x in deep["modifiers"]]),
        ("Источники", ["Откуда", "Выручка", "Счетов", "Средний чек", "Доля, %"],
         [[x["source"], x["revenue"], x["orders"], x["avg_check"], x["share"]] for x in deep["sources"]]),
        ("Столы", ["Стол", "Зал", "Мест", "Счетов", "Оборот в день", "Гостей", "Выручка", "На место", "Минут за столом"],
         [[x["table"], x["zone"], x["seats"], x["orders"], x["turnover"], x["guests"], x["revenue"], x["revenue_per_seat"], x["avg_minutes"]] for x in seat["by_table"]]),
        ("Официанты", ["Сотрудник", "Счетов", "Выручка", "Средний чек", "Чаевые"],
         [[x["waiter"], x["orders"], x["revenue"], x["avg_check"], x["tips"]] for x in d["by_waiter"]]),
        ("Способы оплаты", ["Способ", "Сумма с чаевыми"], [[x["method"], x["amount"]] for x in d["payments"]]),
        ("Отмены", ["Счёт", "Позиция", "Количество", "Сумма", "Причина", "Кто"],
         [[x["order_id"], x["name"], x["quantity"], x["amount"], x["reason"], x["user"]] for x in d["cancellations"]["items"]]),
        ("Гости", ["Показатель", "Значение"], [
            ["Гостей из базы за период", guests["guests"]], ["Пришли впервые", guests["new"]], ["Вернулись", guests["returning"]],
            ["Вернулись, %", guests["returning_percent"]], ["Выручка новых", guests["revenue_new"]], ["Выручка вернувшихся", guests["revenue_returning"]],
            [f"Не были дольше {guests['lost_days']} дней", guests["lost"]]]),
        ("Расход сырья", ["Товар", "Единица", "По техкартам", "Списано", "Расхождение", "Ушло на самом деле", "Отклонение, %", "Потери, сумма", "Была инвентаризация"],
         [[x["name"], x["unit"], x["planned"], x["written_off"], x["difference"], x["actual"], x["deviation_percent"], x["amount"],
           "да" if x["counted"] else "нет"] for x in deep["consumption"]]),
        ("Потери по месяцам", ["Причина", *[m[:7] for m in deep["losses"]["months"]], "Всего"],
         [[x["reason"], *x["amounts"], x["total"]] for x in deep["losses"]["rows"]]),
    ]
    if finance and module_enabled(restaurant, ModuleAccess.FINANCE):
        start, end = period_bounds(cfg, date_from, date_to)
        tz = zone(cfg)
        moves = (await db.execute(select(FinanceTransaction).where(
            FinanceTransaction.restaurant_id == rid, FinanceTransaction.occurred_at >= start, FinanceTransaction.occurred_at < end)
            .order_by(FinanceTransaction.occurred_at, FinanceTransaction.id))).scalars().all()
        ahead = await planning.forecast(db, rid, cfg, 30)
        sheets += [
            ("Счета", ["Счёт", "Остаток сейчас"], [[a["name"], a["balance"]] for a in await analytics.account_balances(db, rid)]),
            ("Движение денег", ["Статья", "Сумма"], [[x["name"], x["amount"]] for x in await analytics.cash_flow(db, rid, start, end)]),
            ("Долги поставщикам", ["Поставщик", "Поставлено", "Оплачено", "Долг", "Просрочено"],
             [[x["name"], x["received"], x["paid"], x["debt"], x["overdue"]] for x in (await analytics.supplier_balances(db, rid)).values()]),
            ("Прогноз денег", ["Дата", "Платежи", "Ждём от продаж", "Остаток без продаж", "Остаток с продажами", "Что платим"],
             [[x["date"], x["moved"], x["sales"], x["balance_known"], x["balance_likely"], "; ".join(e["title"] for e in x["events"])] for x in ahead["days"]]),
            ("Операции", ["Когда", "Счёт", "Статья", "Сумма", "Комментарий", "Кто"],
             [[(t.occurred_at + (tz.utcoffset(t.occurred_at) or timedelta())).strftime("%d.%m.%Y %H:%M"), t.account.name, t.category.name,
               t.amount, t.comment, t.created_by] for t in moves]),
        ]
    if payroll and module_enabled(restaurant, ModuleAccess.STAFF):
        sheets.append(("Зарплата", ["Сотрудник", "Должность", "Смен", "Часов", "Оклад или ставка", "Процент", "Премии", "Штрафы", "Начислено", "Выплачено", "К выплате"],
                       [[x["name"], x["position"], x["shifts"], x["hours"], x["base"], x["percent"], x["bonus"], x["fine"], x["accrued"], x["paid"], x["due"]]
                        for x in await team.payroll(db, rid, cfg, date_from, date_to)]))
    return workbook(sheets)
