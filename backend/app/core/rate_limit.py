"""Ограничение частоты запросов. Счётчики в памяти процесса: бэкенд запускается одним процессом uvicorn."""
import ipaddress
import time
from collections import deque

from fastapi import HTTPException, Request

LOGIN_WINDOW = 15 * 60
LOGIN_FAILS_FROM_ADDRESS = 10       # на один логин с одного адреса
LOGIN_FAILS_TOTAL = 100             # на один логин со всех адресов
GUEST_WINDOW = 10 * 60
TABLE_REQUESTS = 40                 # заказы и вызовы одного стола
ADDRESS_REQUESTS = 400              # весь зал сидит за одним Wi-Fi, поэтому предел высокий
ADDRESS_POLLS = 6000                # счёт стола обновляется на телефонах всего зала
ADDRESS_BOOKINGS = 30               # брони и заказы доставки с одного адреса
MAX_KEYS = 20000

_hits: dict[str, deque] = {}


def reset() -> None:
    _hits.clear()


def count(key: str, window: int) -> int:
    row = _hits.get(key)
    if row is None:
        return 0
    edge = time.monotonic() - window
    while row and row[0] < edge:
        row.popleft()
    if not row:
        _hits.pop(key, None)
    return len(row)


def hit(key: str, window: int) -> int:
    if len(_hits) >= MAX_KEYS:
        for old in list(_hits):
            count(old, window)
        while len(_hits) >= MAX_KEYS:
            _hits.pop(next(iter(_hits)))
    _hits.setdefault(key, deque()).append(time.monotonic())
    return count(key, window)


def limit(key: str, allowed: int, window: int, detail: str) -> None:
    if hit(key, window) > allowed:
        raise HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(window)})


def client_address(request: Request) -> str:
    """Адрес гостя. Заголовку nginx верим, только когда запрос пришёл из внутренней сети."""
    peer = request.client.host if request.client else ""
    try:
        is_proxy = ipaddress.ip_address(peer).is_private
    except ValueError:
        is_proxy = False
    return (request.headers.get("x-real-ip") or peer) if is_proxy else peer


def limit_bookings(request: Request) -> None:
    limit(f"booking:{client_address(request)}", ADDRESS_BOOKINGS, GUEST_WINDOW,
          "Слишком много заявок подряд. Попробуйте через несколько минут или позвоните в ресторан.")
