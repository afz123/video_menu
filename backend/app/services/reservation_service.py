import re
import secrets
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.models.reservation import TableReservation, DiningTable, TableZone
from app.models.restaurant import Restaurant

MAX_GUESTS = 500                # больше не вмещает ни один зал: это опечатка или спам
MAX_ACTIVE_PER_PHONE = 3        # будущих броней на один номер через сайт
MAX_DAYS_AHEAD = 366


class ReservationService:
    @staticmethod
    def generate_booking_code() -> str:
        return f"BK-{secrets.token_hex(3).upper()}"

    @staticmethod
    def get_turnover_duration(guests_count: int) -> int:
        """
        Operational Turnover Times (Minutes):
        1-2 persons: 90 mins (1.5 hours)
        3-5 persons: 120 mins (2.0 hours)
        6+ persons:  180 mins (3.0 hours)
        """
        if guests_count <= 2:
            return 90
        elif guests_count <= 5:
            return 120
        else:
            return 180

    @staticmethod
    def booking_hours(hours: Optional[str]) -> tuple:
        """Первый и последний слот из часов работы «11:00 — 23:00». Последний — за полчаса до закрытия."""
        found = re.findall(r"([01]?\d|2[0-3]):([0-5]\d)", hours or "")
        if len(found) != 2:
            return "11:00", "22:30"
        opened, closed = (int(h) * 60 + int(m) for h, m in found)
        # Слот округляется до получаса; ресторан, работающий за полночь, принимает брони до 23:30
        opened = -(-opened // 30) * 30
        last = 23 * 60 + 30 if closed <= opened else (closed - 30) // 30 * 30
        return f"{opened // 60:02d}:{opened % 60:02d}", f"{last // 60:02d}:{last % 60:02d}"

    @classmethod
    def is_open_at(cls, hours: Optional[str], start_time: str) -> bool:
        """Можно ли прийти в это время: те же границы, что и в списке слотов."""
        first, last = cls.booking_hours(hours)
        return first <= start_time <= last

    @staticmethod
    def interval(start_time: str, end_time: str) -> tuple:
        """Время брони в минутах. Конец раньше начала означает, что бронь заканчивается после полуночи."""
        start, end = (int(t[:2]) * 60 + int(t[3:5]) for t in (start_time, end_time))
        return start, end if end > start else end + 24 * 60

    @classmethod
    def overlaps(cls, a: tuple, b: tuple) -> bool:
        (a_start, a_end), (b_start, b_end) = cls.interval(*a), cls.interval(*b)
        return a_start < b_end and b_start < a_end

    @classmethod
    async def get_available_slots(
        cls,
        db: AsyncSession,
        restaurant_id: int,
        date_str: str,
        guests_count: int,
        zone_id: Optional[int] = None,
        enable_pacing: bool = True,
        max_pacing_tables: int = 3,
        now: Optional[datetime] = None,
        hours: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Проверяет расписание всех столов заведения на выбранную дату
        и возвращает список свободных слотов с шагом 30 минут,
        учитывая оборачиваемость (Turnover Time), вместимость и Pacing.
        """
        # 1. Находим подходящие по вместимости столы (с сортировкой от меньшего к большему)
        table_query = select(DiningTable).where(
            DiningTable.restaurant_id == restaurant_id,
            DiningTable.is_active == True,
            DiningTable.min_capacity <= guests_count,
            DiningTable.max_capacity >= guests_count
        ).order_by(DiningTable.max_capacity.asc(), DiningTable.id.asc())

        if zone_id:
            table_query = table_query.where(DiningTable.zone_id == zone_id)

        t_res = await db.execute(table_query)
        suitable_tables = t_res.scalars().all()
        if not suitable_tables:
            return []

        # 2. Получаем все активные брони на эту дату
        b_query = select(TableReservation).where(
            TableReservation.restaurant_id == restaurant_id,
            TableReservation.reservation_date == date_str,
            TableReservation.status.in_(["PENDING", "CONFIRMED", "SEATED"])
        )
        b_res = await db.execute(b_query)
        active_bookings = b_res.scalars().all()

        turnover_minutes = cls.get_turnover_duration(guests_count)

        # 3. Генерируем слоты с шагом 30 мин в часы работы ресторана
        slots = []
        current, end_limit = (datetime.strptime(t, "%H:%M") for t in cls.booking_hours(hours))

        while current <= end_limit:
            slot_str = current.strftime("%H:%M")
            slot_end = (current + timedelta(minutes=turnover_minutes)).strftime("%H:%M")

            # Проверка pacing (если включен в админке: защита кухни от посадочной пробки)
            bookings_at_slot = [b for b in active_bookings if b.start_time == slot_str]
            is_pacing_full = (len(bookings_at_slot) >= max_pacing_tables) if enable_pacing else False

            # Проверяем свободные подходящие столы
            free_tables = []
            is_past = now is not None and f"{date_str} {slot_str}" <= now.strftime("%Y-%m-%d %H:%M")
            if not is_pacing_full and not is_past:
                for tbl in suitable_tables:
                    # Пересечение интервалов: max(A, C) < min(B, D)
                    has_collision = False
                    for b in active_bookings:
                        if b.table_id == tbl.id and cls.overlaps((slot_str, slot_end), (b.start_time, b.end_time)):
                            has_collision = True
                            break
                    if not has_collision:
                        free_tables.append(tbl)

            first_free = free_tables[0] if free_tables else None

            slots.append({
                "time": slot_str,
                "end_time": slot_end,
                "duration_minutes": turnover_minutes,
                "is_available": len(free_tables) > 0,
                "suggested_table_id": first_free.id if first_free else None,
                "suggested_table_number": first_free.table_number if first_free else None,
                "available_table_ids": [t.id for t in free_tables]
            })
            current += timedelta(minutes=30)

        return slots

    @classmethod
    async def is_table_free(cls, db: AsyncSession, table: DiningTable, date_str: str, start_time: str, end_time: str,
                            except_id: Optional[int] = None) -> bool:
        """Свободен ли стол. До конца транзакции запрещает занять его другой бронью."""
        if db.bind and "postgresql" in db.bind.dialect.name:
            await db.execute(select(DiningTable.id).where(DiningTable.id == table.id).with_for_update())
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:lh))").params(
                lh=f"res_lock_{table.restaurant_id}_{table.id}_{date_str}"))
        booked = (await db.execute(select(TableReservation.start_time, TableReservation.end_time).where(
            TableReservation.table_id == table.id, TableReservation.id != (except_id or 0),
            TableReservation.reservation_date == date_str,
            TableReservation.status.in_(["PENDING", "CONFIRMED", "SEATED"])))).all()
        return not any(cls.overlaps((start_time, end_time), (b.start_time, b.end_time)) for b in booked)

    @classmethod
    async def assign_table_for_booking(
        cls,
        db: AsyncSession,
        restaurant_id: int,
        date_str: str,
        start_time: str,
        end_time: str,
        guests_count: int,
        zone_id: Optional[int] = None,
        preferred_table_id: Optional[int] = None
    ) -> Optional[DiningTable]:
        """
        Атомарный выбор и пессимистическая блокировка стола (FOR UPDATE).
        Исключает Race Conditions при овербукинге на уровне СУБД.
        """
        bind = db.bind
        is_postgres = bind and "postgresql" in bind.dialect.name

        query = select(DiningTable).where(
            DiningTable.restaurant_id == restaurant_id,
            DiningTable.is_active == True,
            DiningTable.min_capacity <= guests_count,
            DiningTable.max_capacity >= guests_count
        )

        if preferred_table_id:
            query = query.where(DiningTable.id == preferred_table_id)
        if zone_id:
            query = query.where(DiningTable.zone_id == zone_id)

        query = query.order_by(DiningTable.max_capacity.asc(), DiningTable.id.asc())

        if is_postgres:
            query = query.with_for_update(of=DiningTable)

        tables_res = await db.execute(query)
        candidates = tables_res.scalars().all()
        if not candidates:
            return None

        for tbl in candidates:
            if is_postgres:
                lock_hash = f"res_lock_{restaurant_id}_{tbl.id}_{date_str}"
                await db.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:lh))").params(lh=lock_hash)
                )

            booked = await db.execute(select(TableReservation.start_time, TableReservation.end_time).where(
                TableReservation.restaurant_id == restaurant_id,
                TableReservation.table_id == tbl.id,
                TableReservation.reservation_date == date_str,
                TableReservation.status.in_(["PENDING", "CONFIRMED", "SEATED"])
            ))
            if not any(cls.overlaps((start_time, end_time), (b.start_time, b.end_time)) for b in booked.all()):
                return tbl

        return None
