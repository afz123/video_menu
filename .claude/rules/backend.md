---
paths:
  - "backend/**"
---

# Бэкенд (FastAPI, SQLAlchemy 2.0)

- **JSONB:** после изменения `theme_config`, `enabled_modules`, `call_types_enabled`, `cart_items` вызывай `flag_modified(obj, "поле")` до `commit()`.
- **Бронирование:** защита от овербукинга — `pg_advisory_xact_lock` и `with_for_update(of=DiningTable)` в `reservation_service.py`. Проверка доступности и запись — в одной транзакции.
- **Стоп-лист и заказ:** строки `Dish` блокируются через `with_for_update()`; блюдо на стопе — ответ `409`.
- **SQLite-фоллбэк:** блокировки Postgres там не работают. Оборачивай их проверкой диалекта, и помни: зелёные тесты на SQLite не доказывают корректность блокировок.
- **Подпись стола:** HMAC-SHA256 (`generate_table_signature` / `verify_table_signature`), сравнение только через `hmac.compare_digest`. Подпись выдают лишь авторизованному администратору.
- **Telegram:** любая строка от гостя проходит через `sanitize_tg()` (`html.escape`).
- **Доступ:** изменяющие эндпоинты админки требуют `get_current_admin` и `check_restaurant_access`.
- **Деньги:** сборы и итоги считает сервер; суммам от клиента не доверяй.
- **Секреты:** только из переменных окружения. Репозиторий публичный — новых значений по умолчанию для ключей не добавляй.
- **Схема:** миграции — в `seed_data.py`. Новую колонку добавляй в модель и в список `NEW_COLUMNS`, индекс — в `NEW_INDEXES`: их применяют и Postgres, и SQLite. Старые ветки по диалектам не дополняй.
- **FFmpeg:** результат в `backend/storage/videos/`: LQIP WebP 320x568, HD WebP 1080x1920, H.264 FastStart 720x1280 и 1080x1920. Не блокируй event loop.
- К каждому исправлению бага добавляй тест в `backend/tests/`.
