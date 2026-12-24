"""
Операционный контур ресторана (back-office): заказы и касса, склад и закупки,
техкарты, финансы. Все таблицы новые и создаются через create_all, существующие не меняются.

Деньги и количества хранятся в Numeric. Время — UTC без tzinfo, как во всём проекте.
"""
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric,
    String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.models.base import Base

MONEY = Numeric(14, 2)
QTY = Numeric(14, 4)
COST = Numeric(14, 4)


def _restaurant_fk():
    return Column(Integer, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)


class BackofficeSettings(Base):
    """Параметры учёта конкретного ресторана: пороги, часовой пояс, автоматизация."""
    __tablename__ = "backoffice_settings"

    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, unique=True)
    timezone = Column(String(64), nullable=False)
    day_start_hour = Column(Integer, nullable=False, default=0)          # начало учётного дня
    auto_stop_list = Column(Boolean, nullable=False, default=False)      # стоп-лист по остаткам
    target_food_cost_percent = Column(Numeric(5, 2), nullable=False, default=30)
    target_labour_percent = Column(Numeric(5, 2), nullable=False, default=30)      # зарплата к выручке
    price_growth_alert_percent = Column(Numeric(5, 2), nullable=False, default=10)
    cancel_alert_percent = Column(Numeric(5, 2), nullable=False, default=3)
    default_cook_minutes = Column(Integer, nullable=False, default=20)
    purchase_cover_days = Column(Integer, nullable=False, default=7)     # на сколько дней закупаем
    expiry_alert_days = Column(Integer, nullable=False, default=3)       # за сколько дней предупреждать о сроке годности
    kitchen_stations = Column(JSON, nullable=False, default=list)        # [{"code": "HOT", "name": "Горячий цех", "warehouse_id": 3}]; без склада — основной


# ---------------------------------------------------------------- Закупки

class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(160), nullable=False)
    contact_person = Column(String(128), nullable=True)
    phone = Column(String(32), nullable=True)
    email = Column(String(128), nullable=True)
    tax_id = Column(String(32), nullable=True)
    payment_terms_days = Column(Integer, nullable=False, default=0)   # отсрочка платежа
    lead_time_days = Column(Integer, nullable=False, default=1)       # срок поставки
    address = Column(String(256), nullable=True)
    bank_details = Column(Text, nullable=True)
    contract_number = Column(String(80), nullable=True)
    contract_until = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PurchaseOrder(Base):
    """Заявка поставщику. Статусы: DRAFT, SENT, PARTIAL, RECEIVED, CANCELLED."""
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    status = Column(String(16), nullable=False, default="DRAFT", index=True)
    expected_date = Column(Date, nullable=True)
    comment = Column(Text, nullable=True)
    total = Column(MONEY, nullable=False, default=0)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)

    supplier = relationship("Supplier", lazy="joined")
    lines = relationship("PurchaseOrderLine", cascade="all, delete-orphan", lazy="selectin",
                         order_by="PurchaseOrderLine.id")


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"

    id = Column(Integer, primary_key=True)
    purchase_order_id = Column(Integer, ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    quantity = Column(QTY, nullable=False)
    price = Column(COST, nullable=False, default=0)
    received_quantity = Column(QTY, nullable=False, default=0)

    ingredient = relationship("Ingredient", lazy="joined")


# ---------------------------------------------------------------- Склад

class SupplierPrice(Base):
    """Прайс-лист: последняя цена товара у поставщика. Обновляется вручную, из файла и каждой накладной."""
    __tablename__ = "supplier_prices"
    __table_args__ = (UniqueConstraint("supplier_id", "ingredient_id"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False, index=True)
    price = Column(COST, nullable=False)
    previous_price = Column(COST, nullable=True)
    min_quantity = Column(QTY, nullable=False, default=0)          # меньше поставщик не привезёт
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    changed_at = Column(DateTime, nullable=True)                   # когда цена менялась последний раз

    ingredient = relationship("Ingredient", lazy="selectin")


class SupplierClaim(Base):
    """Рекламация: брак при приёмке. На склад он не попал, и долга за него нет."""
    __tablename__ = "supplier_claims"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    document_id = Column(Integer, ForeignKey("stock_documents.id", ondelete="SET NULL"), nullable=True, index=True)
    quantity = Column(QTY, nullable=False)
    price = Column(COST, nullable=False, default=0)
    reason = Column(String(160), nullable=False)
    status = Column(String(8), nullable=False, default="OPEN", index=True)      # OPEN, SENT, CLOSED
    resolution = Column(String(12), nullable=True)                 # REPLACED, DISCOUNT, REJECTED
    note = Column(String(256), nullable=True)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)

    ingredient = relationship("Ingredient", lazy="selectin")


class SupplierNote(Base):
    """Звонок, заметка или дело по поставщику."""
    __tablename__ = "supplier_notes"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(8), nullable=False)                       # CALL, NOTE, TASK
    text = Column(String(500), nullable=False)
    due_date = Column(Date, nullable=True)
    is_done = Column(Boolean, nullable=False, default=False)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Ingredient(Base):
    """Складская номенклатура: сырьё (raw) или полуфабрикат (semi)."""
    __tablename__ = "ingredients"
    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_ingredient_name"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(160), nullable=False)
    kind = Column(String(8), nullable=False, default="raw")
    unit = Column(String(16), nullable=False)                      # кг, л, шт
    group_name = Column(String(64), nullable=True)
    storage_place = Column(String(64), nullable=True)              # полка, холодильник: порядок в инвентаризации
    min_stock = Column(QTY, nullable=False, default=0)
    default_supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True)
    # Полуфабрикат: выход техкарты и способ списания.
    # auto_expand=True — при продаже сразу списывается сырьё; False — остаток П/Ф, пополняется актом приготовления.
    recipe_yield = Column(QTY, nullable=False, default=1)
    auto_expand = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(96), nullable=False)
    is_default = Column(Boolean, nullable=False, default=False)    # с него списываются продажи
    is_active = Column(Boolean, nullable=False, default=True)


class StockBalance(Base):
    __tablename__ = "stock_balances"
    __table_args__ = (UniqueConstraint("warehouse_id", "ingredient_id", name="uq_stock_balance"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    warehouse_id = Column(Integer, ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = Column(QTY, nullable=False, default=0)
    avg_cost = Column(COST, nullable=False, default=0)             # средневзвешенная себестоимость единицы


class StockDocument(Base):
    """
    Складской документ. Типы: RECEIPT, SUPPLIER_RETURN, WRITEOFF, TRANSFER, INVENTORY, PRODUCTION.
    Статусы: DRAFT, POSTED, CANCELLED. Остатки меняет только проведение.
    """
    __tablename__ = "stock_documents"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    doc_type = Column(String(20), nullable=False, index=True)
    status = Column(String(12), nullable=False, default="DRAFT", index=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    target_warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)
    purchase_order_id = Column(Integer, ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True)
    external_number = Column(String(64), nullable=True)            # номер накладной поставщика
    reason = Column(String(160), nullable=True)
    total = Column(MONEY, nullable=False, default=0)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    posted_at = Column(DateTime, nullable=True, index=True)
    doc_date = Column(Date, nullable=True)                         # когда привезли или списали, если провели позже

    supplier = relationship("Supplier", lazy="joined")
    lines = relationship("StockDocumentLine", cascade="all, delete-orphan", lazy="selectin",
                         order_by="StockDocumentLine.id")


class StockDocumentLine(Base):
    __tablename__ = "stock_document_lines"

    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("stock_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity = Column(QTY, nullable=False)                         # для INVENTORY — фактический остаток
    price = Column(COST, nullable=False, default=0)
    book_quantity = Column(QTY, nullable=True)                     # учётный остаток на момент инвентаризации
    expires_at = Column(Date, nullable=True)                       # годен до, для накладных и заготовок

    ingredient = relationship("Ingredient", lazy="joined")


class StockMovement(Base):
    """Неизменяемый журнал движений. quantity со знаком, amount = quantity * unit_cost."""
    __tablename__ = "stock_movements"
    __table_args__ = (Index("ix_stock_movement_report", "restaurant_id", "kind", "created_at"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)                      # тип документа, SALE, WASTE, REFUND
    quantity = Column(QTY, nullable=False)
    unit_cost = Column(COST, nullable=False, default=0)
    amount = Column(MONEY, nullable=False, default=0)
    document_id = Column(Integer, ForeignKey("stock_documents.id"), nullable=True, index=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# ---------------------------------------------------------------- Техкарты и кухня

class RecipeLine(Base):
    """
    Строка техкарты. Владелец — блюдо (dish_id) или полуфабрикат (semi_id).
    modifier_option — строка действует, только если гость выбрал эту опцию модификатора.
    """
    __tablename__ = "recipe_lines"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    dish_id = Column(Integer, ForeignKey("dishes.id", ondelete="CASCADE"), nullable=True, index=True)
    semi_id = Column(Integer, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=True, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity = Column(QTY, nullable=False)                         # брутто в единицах ингредиента
    net_quantity = Column(QTY, nullable=True)                      # нетто, справочно
    modifier_option = Column(String(160), nullable=True)


class DishProduction(Base):
    """Производственные параметры блюда: цех, норматив, технология."""
    __tablename__ = "dish_production"

    dish_id = Column(Integer, ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True)
    restaurant_id = _restaurant_fk()
    station = Column(String(32), nullable=True)
    cook_minutes = Column(Integer, nullable=True)
    instructions = Column(Text, nullable=True)
    auto_stopped = Column(Boolean, nullable=False, default=False)  # на стопе из-за остатков


# ---------------------------------------------------------------- Касса и заказы

class CashShift(Base):
    __tablename__ = "cash_shifts"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    status = Column(String(8), nullable=False, default="OPEN", index=True)   # OPEN, CLOSED
    opened_by = Column(String(64), nullable=True)
    closed_by = Column(String(64), nullable=True)
    opened_at = Column(DateTime, default=datetime.utcnow, index=True)
    closed_at = Column(DateTime, nullable=True)
    opening_cash = Column(MONEY, nullable=False, default=0)
    expected_cash = Column(MONEY, nullable=True)
    actual_cash = Column(MONEY, nullable=True)
    difference = Column(MONEY, nullable=True)


class SalesOrder(Base):
    """Счёт стола. Статусы: OPEN, CLOSED, CANCELLED, REFUNDED."""
    __tablename__ = "sales_orders"
    __table_args__ = (Index("ix_sales_order_report", "restaurant_id", "status", "closed_at"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    shift_id = Column(Integer, ForeignKey("cash_shifts.id"), nullable=True, index=True)
    table_number = Column(String(32), nullable=False, index=True)
    source = Column(String(16), nullable=False, default="STAFF")   # STAFF, QR, DELIVERY, PICKUP
    status = Column(String(12), nullable=False, default="OPEN", index=True)
    waiter = Column(String(64), nullable=True)
    guests_count = Column(Integer, nullable=False, default=1)
    currency = Column(String(8), nullable=False)
    subtotal = Column(MONEY, nullable=False, default=0)
    # Шесть знаков нужны объединённым счетам: общая скидка должна сойтись до копейки
    discount_percent = Column(Numeric(9, 6), nullable=False, default=0)
    discount_amount = Column(MONEY, nullable=False, default=0)
    discount_reason = Column(String(160), nullable=True)
    service_percent = Column(Numeric(5, 2), nullable=False, default=0)
    service_amount = Column(MONEY, nullable=False, default=0)
    tip_amount = Column(MONEY, nullable=False, default=0)
    guest_id = Column(Integer, nullable=True, index=True)          # LoyaltyGuest, без внешнего ключа: добавлен миграцией
    bonus_amount = Column(MONEY, nullable=False, default=0)        # оплачено бонусами гостя, уменьшает итог
    delivery_fee = Column(MONEY, nullable=False, default=0)
    total = Column(MONEY, nullable=False, default=0)
    cost_total = Column(MONEY, nullable=False, default=0)
    cancel_reason = Column(String(160), nullable=True)
    opened_at = Column(DateTime, default=datetime.utcnow, index=True)
    closed_at = Column(DateTime, nullable=True)
    closed_by = Column(String(64), nullable=True)

    items = relationship("SalesOrderItem", cascade="all, delete-orphan", lazy="selectin",
                         order_by="SalesOrderItem.id")
    payments = relationship("OrderPayment", cascade="all, delete-orphan", lazy="selectin",
                            order_by="OrderPayment.id")


class SalesOrderItem(Base):
    """Позиция счёта. Имя, цена и категория фиксируются на момент заказа."""
    __tablename__ = "sales_order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id = Column(Integer, ForeignKey("dishes.id", ondelete="SET NULL"), nullable=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(256), nullable=False)
    category_name = Column(String(128), nullable=True)
    quantity = Column(Integer, nullable=False, default=1)
    unit_price = Column(MONEY, nullable=False, default=0)
    price_verified = Column(Boolean, nullable=False, default=True)  # False — позиции нет в меню, цена от клиента
    options = Column(JSON, nullable=False, default=list)            # имена выбранных опций
    comment = Column(Text, nullable=True)
    station = Column(String(32), nullable=True)
    cook_minutes = Column(Integer, nullable=True)
    status = Column(String(12), nullable=False, default="PENDING", index=True)  # PENDING, COOKING, READY, SERVED, CANCELLED
    cancel_reason = Column(String(160), nullable=True)
    cancelled_by = Column(String(64), nullable=True)
    unit_cost = Column(COST, nullable=True)                         # None — нет техкарты
    # Тикет KDS, в котором отправлена позиция. Историю вызовов можно очистить, поэтому без внешнего ключа.
    service_request_id = Column(Integer, nullable=True, index=True)
    line_index = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    cooking_at = Column(DateTime, nullable=True)
    ready_at = Column(DateTime, nullable=True)


class PaymentMethod(Base):
    __tablename__ = "payment_methods"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(64), nullable=False)
    is_cash = Column(Boolean, nullable=False, default=False)
    account_id = Column(Integer, ForeignKey("finance_accounts.id"), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    fee_percent = Column(Numeric(5, 2), nullable=False, default=0)  # комиссия банка, списывается с каждой оплаты


class OrderPayment(Base):
    """Оплата счёта. Возврат записывается отдельной строкой с отрицательной суммой."""
    __tablename__ = "order_payments"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    shift_id = Column(Integer, ForeignKey("cash_shifts.id"), nullable=False, index=True)
    method_id = Column(Integer, ForeignKey("payment_methods.id"), nullable=False)
    method_name = Column(String(64), nullable=False)
    amount = Column(MONEY, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------- Финансы

class FinanceAccount(Base):
    __tablename__ = "finance_accounts"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(96), nullable=False)
    kind = Column(String(8), nullable=False, default="bank")       # cash, bank
    opening_balance = Column(MONEY, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)


class FinanceCategory(Base):
    """
    Статья. kind определяет место в отчётах:
    revenue, tips, supplier, transfer, cash_diff, bank_fee — системные;
    opex, payroll, tax, other_income — попадают в P&L; capex, owner — только в движение денег.
    """
    __tablename__ = "finance_categories"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(96), nullable=False)
    kind = Column(String(16), nullable=False)
    is_system = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    is_variable = Column(Boolean, nullable=False, default=False)   # растёт вместе с продажами: нужно для точки безубыточности


class FinanceBudget(Base):
    """План на месяц. line: revenue, cogs, losses, payroll или cat:<id статьи>. Суммы без знака."""
    __tablename__ = "finance_budgets"
    __table_args__ = (UniqueConstraint("restaurant_id", "month", "line", name="uq_finance_budget_line"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    month = Column(Date, nullable=False)                           # первое число
    line = Column(String(24), nullable=False)
    amount = Column(MONEY, nullable=False)


class PlannedPayment(Base):
    """Будущий платёж или поступление. Направление задаёт is_income. Повторяющийся после оплаты сдвигается на следующий срок."""
    __tablename__ = "planned_payments"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    category_id = Column(Integer, ForeignKey("finance_categories.id"), nullable=False)
    title = Column(String(160), nullable=False)
    amount = Column(MONEY, nullable=False)
    is_income = Column(Boolean, nullable=False, default=False)
    due_date = Column(Date, nullable=False, index=True)
    repeat = Column(String(8), nullable=False, default="NONE")     # NONE, WEEK, MONTH
    day_of_month = Column(Integer, nullable=True)                  # чтобы 31-е после февраля снова стало 31-м
    status = Column(String(12), nullable=False, default="OPEN", index=True)   # OPEN, DONE, CANCELLED
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    category = relationship("FinanceCategory", lazy="joined")


class FinanceTransaction(Base):
    """Движение денег. amount со знаком: приход > 0, расход < 0."""
    __tablename__ = "finance_transactions"
    __table_args__ = (Index("ix_finance_tx_report", "restaurant_id", "occurred_at"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    account_id = Column(Integer, ForeignKey("finance_accounts.id"), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("finance_categories.id"), nullable=False, index=True)
    amount = Column(MONEY, nullable=False)
    occurred_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    comment = Column(String(256), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id"), nullable=True, index=True)
    shift_id = Column(Integer, ForeignKey("cash_shifts.id"), nullable=True, index=True)
    transfer_key = Column(String(32), nullable=True, index=True)
    reverses_id = Column(Integer, nullable=True, index=True)       # какую ошибочную операцию исправляет эта
    created_by = Column(String(64), nullable=True)

    account = relationship("FinanceAccount", lazy="joined")
    category = relationship("FinanceCategory", lazy="joined")


# ---------------------------------------------------------------- Гости и бонусы, доставка

class GuestProgramSettings(Base):
    """Правила бонусной программы и доставки ресторана."""
    __tablename__ = "guest_program_settings"

    restaurant_id = Column(Integer, ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True)
    bonus_earn_percent = Column(Numeric(5, 2), nullable=False, default=5)          # сколько начисляем с оплаты
    bonus_max_spend_percent = Column(Numeric(5, 2), nullable=False, default=30)    # какую часть счёта можно оплатить
    delivery_enabled = Column(Boolean, nullable=False, default=True)
    pickup_enabled = Column(Boolean, nullable=False, default=True)
    delivery_fee = Column(MONEY, nullable=False, default=0)
    delivery_free_from = Column(MONEY, nullable=True)                              # None — бесплатной доставки нет
    delivery_min_total = Column(MONEY, nullable=False, default=0)


class LoyaltyGuest(Base):
    """Гость, которого узнают по телефону. phone_key — последние 9 цифр: «+992 90…» и «90…» — один гость."""
    __tablename__ = "loyalty_guests"
    __table_args__ = (UniqueConstraint("restaurant_id", "phone_key", name="uq_loyalty_guest_phone"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    phone = Column(String(32), nullable=False)
    phone_key = Column(String(16), nullable=False)
    name = Column(String(128), nullable=True)
    birthday = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    bonus_balance = Column(MONEY, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class BonusEntry(Base):
    """Журнал бонусов. kind: EARN, SPEND, REVERT (возврат счёта), ADJUST (вручную)."""
    __tablename__ = "bonus_entries"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    guest_id = Column(Integer, ForeignKey("loyalty_guests.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    kind = Column(String(8), nullable=False)
    amount = Column(MONEY, nullable=False)
    comment = Column(String(160), nullable=True)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class DeliveryOrder(Base):
    """
    Доставка (DELIVERY) или самовывоз (PICKUP). Статусы: NEW, CONFIRMED, ON_WAY, DONE, CANCELLED.
    Заказ с сайта ждёт в NEW: на кухню и в кассу он уходит только после подтверждения сотрудником.
    """
    __tablename__ = "delivery_orders"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    kind = Column(String(8), nullable=False)
    status = Column(String(12), nullable=False, default="NEW", index=True)
    source = Column(String(8), nullable=False, default="ONLINE")   # ONLINE, STAFF
    public_token = Column(String(48), nullable=False, unique=True)
    client_key = Column(String(64), nullable=True)                 # ключ отправки: повтор того же заказа не создаёт второй
    guest_name = Column(String(128), nullable=False)
    guest_phone = Column(String(32), nullable=False)
    address = Column(String(256), nullable=True)
    comment = Column(String(500), nullable=True)
    due_time = Column(String(5), nullable=True)                    # "HH:MM", пусто — как можно скорее
    cart = Column(JSON, nullable=False, default=list)
    items_total = Column(MONEY, nullable=False, default=0)
    fee = Column(MONEY, nullable=False, default=0)
    courier = Column(String(64), nullable=True)
    order_id = Column(Integer, ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    cancel_reason = Column(String(160), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    confirmed_at = Column(DateTime, nullable=True)
    done_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------- Персонал

class StaffMember(Base):
    """Сотрудник для графика и зарплаты. login связывает его с продажами в кассе."""
    __tablename__ = "staff_members"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(128), nullable=False)
    position = Column(String(64), nullable=True)
    phone = Column(String(32), nullable=True)
    login = Column(String(64), nullable=True)
    pay_type = Column(String(8), nullable=False, default="SHIFT")  # HOUR, SHIFT, MONTH
    rate = Column(MONEY, nullable=False, default=0)
    sales_percent = Column(Numeric(5, 2), nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)


class WorkShift(Base):
    """Смена сотрудника: план и факт местным временем. Конец раньше начала — смена через полночь."""
    __tablename__ = "work_shifts"
    __table_args__ = (UniqueConstraint("member_id", "work_date", name="uq_work_shift_day"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    member_id = Column(Integer, ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=False, index=True)
    work_date = Column(Date, nullable=False, index=True)
    plan_start = Column(String(5), nullable=True)
    plan_end = Column(String(5), nullable=True)
    fact_start = Column(String(5), nullable=True)
    fact_end = Column(String(5), nullable=True)


class PayrollEntry(Base):
    """BONUS, FINE, PAYMENT (выплата зарплаты), TIPS (выдача чаевых). entry_date относит запись к периоду."""
    __tablename__ = "payroll_entries"

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    member_id = Column(Integer, ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(8), nullable=False)
    amount = Column(MONEY, nullable=False)
    entry_date = Column(Date, nullable=False, index=True)
    comment = Column(String(160), nullable=True)
    transaction_id = Column(Integer, ForeignKey("finance_transactions.id"), nullable=True)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------- Посещаемость

class UsageCounter(Base):
    """Счётчики открытий меню и киоска по учётным дням. Личных данных гостя здесь нет."""
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("restaurant_id", "day", "event", name="uq_usage_counter"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    day = Column(Date, nullable=False)
    event = Column(String(24), nullable=False)
    count = Column(Integer, nullable=False, default=0)


class TableCart(Base):
    """Черновик заказа с одного телефона: его видят остальные гости стола. Логика — services/table_cart.py."""
    __tablename__ = "table_carts"
    __table_args__ = (UniqueConstraint("restaurant_id", "guest_session_id", name="uq_table_cart_session"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    guest_session_id = Column(String(64), nullable=False)
    table_number = Column(String(32), nullable=False, index=True)
    items = Column(JSON, nullable=False, default=list)             # строки, как их прислал телефон
    view = Column(JSON, nullable=False, default=list)              # они же по ценам меню, для других телефонов
    sent = Column(JSON, nullable=False, default=dict)              # {uid строки: {"quantity": 1, "by_me": true}}
    request_ids = Column(JSON, nullable=False, default=list)       # заказы стола, в которые вошли блюда этого гостя
    seen_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SavedReport(Base):
    """Отчёт, который владелец собрал в конструкторе: разбивки и показатели."""
    __tablename__ = "saved_reports"
    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_saved_report_name"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    name = Column(String(80), nullable=False)
    dimensions = Column(JSON, nullable=False)
    metrics = Column(JSON, nullable=False)
    created_by = Column(String(64), nullable=True)


class ReportSettings(Base):
    """Отчёты и срочные оповещения в Telegram. Чат отдельный: цифры не должны попасть в чат официантов."""
    __tablename__ = "report_settings"

    restaurant_id = Column(Integer, ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True)
    is_enabled = Column(Boolean, nullable=False, default=False)
    chat_id = Column(String(64), nullable=True)                    # владелец или группа управляющих
    kitchen_chat_id = Column(String(64), nullable=True)            # шеф: утренняя сводка кухни без финансов
    send_time = Column(String(5), nullable=False, default="09:00") # местное время ресторана
    weekly = Column(Boolean, nullable=False, default=True)         # по понедельникам за прошлую неделю
    monthly = Column(Boolean, nullable=False, default=True)        # первого числа за прошлый месяц
    alerts_enabled = Column(Boolean, nullable=False, default=True)
    skip_modules = Column(JSON, nullable=False, default=list)
    last_daily = Column(Date, nullable=True)
    checked_at = Column(DateTime, nullable=True)
    active_alerts = Column(JSON, nullable=False, default=list)     # уже отправленные и ещё не решённые
    last_sent_at = Column(DateTime, nullable=True)
    last_error = Column(String(256), nullable=True)


class AuditLog(Base):
    """Кто и что изменил: скидки, отмены, цены, права. Только добавляется."""
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_restaurant_at", "restaurant_id", "at"),)

    id = Column(Integer, primary_key=True)
    restaurant_id = _restaurant_fk()
    at = Column(DateTime, nullable=False, default=datetime.utcnow)
    user = Column(String(64), nullable=False, default="")
    action = Column(String(24), nullable=False)
    text = Column(String(500), nullable=False)
    amount = Column(Numeric(14, 2), nullable=True)
    reason = Column(String(255), nullable=True)
