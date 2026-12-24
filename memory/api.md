# API

Файл собирает `scripts/memory_sync.py`. Руками не править.

Всего адресов: 181. «Модуль» — лицензия, без которой ответ `403`. «Право» — что проверяет сервер у сотрудника; у управляющего есть все права, кроме смены тарифа. Право не указано — обычно адрес вызывает меню гостя, уличный экран или форма входа.

## Authentication

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| POST | `/api/v1/auth/login` | `admin_login` |  |  |
| POST | `/api/v1/auth/verify` | `verify_token` |  |  |
| POST | `/api/v1/auth/change-password` | `change_admin_password` |  | вход сотрудника |
| POST | `/api/v1/auth/logout` | `admin_logout` |  |  |
| GET | `/api/v1/auth/staff` | `list_staff_members` |  | manage_staff |
| GET | `/api/v1/auth/users` | `list_staff_members` |  | manage_staff |
| POST | `/api/v1/auth/staff` | `create_staff_member` |  | manage_staff |
| POST | `/api/v1/auth/users` | `create_staff_member` |  | manage_staff |
| PUT | `/api/v1/auth/staff/{user_id}` | `update_staff_member` |  | manage_staff |
| PUT | `/api/v1/auth/users/{user_id}` | `update_staff_member` |  | manage_staff |
| DELETE | `/api/v1/auth/staff/{user_id}` | `delete_staff_member` |  | manage_staff |
| DELETE | `/api/v1/auth/users/{user_id}` | `delete_staff_member` |  | manage_staff |

## Back-office: аналитика

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/analytics/dashboard` | `get_dashboard` | analytics | view_analytics |
| GET | `/api/v1/backoffice/{slug}/analytics/deep` | `get_deep_report` | analytics | view_analytics |
| GET | `/api/v1/backoffice/{slug}/analytics/export` | Все отчёты периода одним файлом Excel. Деньги и зарплату получает тот, кому они открыты и на экране. | analytics | view_analytics |
| GET | `/api/v1/backoffice/{slug}/analytics/reports` | Из чего собирают отчёт и что уже сохранено. | analytics | view_analytics |
| POST | `/api/v1/backoffice/{slug}/analytics/reports/run` | `run_report` | analytics | view_analytics |
| POST | `/api/v1/backoffice/{slug}/analytics/reports` | Отчёт с тем же названием заменяется. | analytics | view_analytics |
| DELETE | `/api/v1/backoffice/{slug}/analytics/reports/{report_id}` | `delete_report` | analytics | view_analytics |
| GET | `/api/v1/backoffice/{slug}/analytics/settings` | `get_settings` | analytics | view_analytics |
| PUT | `/api/v1/backoffice/{slug}/analytics/settings` | `save_settings` | analytics | manage_settings |

## Back Office: Audit

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/audit` | `journal` | menu | manage_settings |

## Back-office: доставка

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/delivery/orders` | В работе — всё, что не завершено или ещё не оплачено. | delivery | manage_delivery или operate_pos |
| POST | `/api/v1/backoffice/{slug}/delivery/orders` | Заказ по телефону: принял сотрудник, поэтому он сразу подтверждён. | delivery, pos | manage_delivery или operate_pos |
| POST | `/api/v1/backoffice/{slug}/delivery/orders/{order_id}/action` | `act` | delivery, pos | manage_delivery или operate_pos |
| GET | `/api/v1/backoffice/{slug}/delivery/rules` | `rules` | delivery | manage_delivery или operate_pos |
| PUT | `/api/v1/backoffice/{slug}/delivery/rules` | `save_rules` | delivery | manage_delivery |

## Back-office: финансы

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/finance/overview` | `overview` | finance | manage_finance |
| GET | `/api/v1/backoffice/{slug}/finance/transactions` | Операции страницами. Итоги — по всему отбору, а не по странице. | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/transactions` | `create_transaction` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/transactions/{transaction_id}/reverse` | Исправляет ошибочную операцию встречной, той же датой: журнал не переписывается, а отчёт периода становится верным. | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/supplier-payments` | `pay_supplier` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/transfers` | `transfer` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/accounts` | `create_account` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/categories` | `create_category` | finance | manage_finance |
| PUT | `/api/v1/backoffice/{slug}/finance/categories/{category_id}` | Вид статьи не меняется: прошлые операции переехали бы в другой раздел отчёта. | finance | manage_finance |
| GET | `/api/v1/backoffice/{slug}/finance/budget` | `get_budget` | finance | manage_finance |
| PUT | `/api/v1/backoffice/{slug}/finance/budget` | `save_budget` | finance | manage_finance |
| GET | `/api/v1/backoffice/{slug}/finance/calendar` | `get_calendar` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/planned` | `create_planned` | finance | manage_finance |
| GET | `/api/v1/backoffice/{slug}/finance/planned` | `list_planned` | finance | manage_finance |
| PUT | `/api/v1/backoffice/{slug}/finance/planned/{planned_id}` | `update_planned` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/planned/{planned_id}/pay` | Проводит платёж и переносит повторяющийся на следующий срок. | finance | manage_finance |
| DELETE | `/api/v1/backoffice/{slug}/finance/planned/{planned_id}` | `cancel_planned` | finance | manage_finance |
| POST | `/api/v1/backoffice/{slug}/finance/payment-methods` | `create_method` | finance | manage_finance |
| PUT | `/api/v1/backoffice/{slug}/finance/payment-methods/{method_id}` | `update_method` | finance | manage_finance |

## Back-office: гости

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/guests/rules` | `rules` | loyalty | manage_guests |
| PUT | `/api/v1/backoffice/{slug}/guests/rules` | `save_rules` | loyalty | manage_guests |
| GET | `/api/v1/backoffice/{slug}/guests` | `list_guests` | loyalty | manage_guests |
| POST | `/api/v1/backoffice/{slug}/guests` | `create_guest` | loyalty | manage_guests |
| GET | `/api/v1/backoffice/{slug}/guests/{guest_id}` | `get_guest` | loyalty | manage_guests |
| PUT | `/api/v1/backoffice/{slug}/guests/{guest_id}` | `update_guest` | loyalty | manage_guests |
| POST | `/api/v1/backoffice/{slug}/guests/{guest_id}/adjust` | Ручное начисление или списание с причиной: подарок, компенсация, исправление. | loyalty | manage_guests |

## Back-office: склад и закупки

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/suppliers` | `list_suppliers` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/suppliers` | `create_supplier` | inventory | manage_purchasing |
| PUT | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}` | `update_supplier` | inventory | manage_purchasing |
| GET | `/api/v1/backoffice/{slug}/purchase-plan` | `plan` | inventory | manage_purchasing |
| GET | `/api/v1/backoffice/{slug}/purchase-orders` | `list_purchases` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/purchase-orders` | `create_purchase` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/purchase-orders/{order_id}/{action}` | `purchase_action` | inventory | manage_purchasing |
| GET | `/api/v1/backoffice/{slug}/ingredients` | `list_ingredients` | inventory | manage_inventory или manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/ingredients` | `create_ingredient` | inventory | manage_inventory |
| PUT | `/api/v1/backoffice/{slug}/ingredients/{ingredient_id}` | `update_ingredient` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/warehouses` | `list_warehouses` | inventory | manage_inventory |
| POST | `/api/v1/backoffice/{slug}/warehouses` | `create_warehouse` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/price-changes` | `prices` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/ingredients/{ingredient_id}/movements` | `movements` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/documents` | `list_documents` | inventory | manage_inventory |
| POST | `/api/v1/backoffice/{slug}/documents` | `create_document` | inventory | manage_inventory |
| POST | `/api/v1/backoffice/{slug}/documents/{document_id}/{action}` | `document_action` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/recipes` | `list_recipes` | inventory | manage_inventory |
| GET | `/api/v1/backoffice/{slug}/recipes/{dish_id}` | `get_recipe` | inventory | manage_inventory |
| PUT | `/api/v1/backoffice/{slug}/recipes/{dish_id}` | `save_recipe` | inventory | manage_inventory |
| PUT | `/api/v1/backoffice/{slug}/ingredients/{ingredient_id}/recipe` | `save_semi_recipe` | inventory | manage_inventory |

## Back-office: обзор

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/overview` | `get_overview` | menu | view_analytics |
| GET | `/api/v1/backoffice/{slug}/overview/branches` | Только владелец сети: управляющий филиала чужие цифры не видит. | menu | view_analytics |

## Back-office: касса

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/pos/floor` | Карта зала: свободен, занят, скоро бронь. | pos | operate_pos |
| GET | `/api/v1/backoffice/{slug}/pos/orders` | История счетов. search — номер счёта, стол или официант. | pos | operate_pos |
| GET | `/api/v1/backoffice/{slug}/pos/orders/{order_id}` | `get_order` | pos | operate_pos |
| POST | `/api/v1/backoffice/{slug}/pos/orders` | Официант принимает заказ: позиции попадают в счёт стола и тикетом на экран кухни. | pos | operate_pos |
| PATCH | `/api/v1/backoffice/{slug}/pos/orders/{order_id}` | `update_order` | pos | cancel_orders |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/pay` | `pay` | pos | operate_pos |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/discount` | `discount` | pos | cancel_orders |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/guest` | Привязывает к счёту гостя по телефону. Нового гостя заводит сама. | loyalty | operate_pos |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/bonus` | `spend_bonus` | loyalty | operate_pos |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/items/{item_id}/cancel` | `cancel_item` | pos | cancel_orders |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/cancel` | `cancel_order` | pos | cancel_orders |
| POST | `/api/v1/backoffice/{slug}/pos/orders/{order_id}/refund` | Возврат всего счёта или отдельных позиций. | pos | cancel_orders |
| PUT | `/api/v1/backoffice/{slug}/pos/tables/waiter` | Закрепляет столы за официантом: заказы по QR сразу идут ему. Свои столы официант берёт сам, чужие меняет менеджер. | pos | cancel_orders |
| GET | `/api/v1/backoffice/{slug}/pos/shifts` | `list_shifts` | pos | operate_pos |
| POST | `/api/v1/backoffice/{slug}/pos/shifts/open` | `open_shift` | pos | manage_shift |
| POST | `/api/v1/backoffice/{slug}/pos/shifts/close` | `close_shift` | pos | manage_shift |
| POST | `/api/v1/backoffice/{slug}/pos/shifts/cash-move` | Внесение и изъятие наличных в течение смены. | pos | manage_shift |
| GET | `/api/v1/backoffice/{slug}/pos/cash-categories` | `cash_categories` | pos | operate_pos |

## Back-office: отчёты в Telegram

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/reports/settings` | `get_reports` | menu | manage_settings |
| PUT | `/api/v1/backoffice/{slug}/reports/settings` | `save_reports` | menu | manage_settings |
| POST | `/api/v1/backoffice/{slug}/reports/send` | Пробная отправка: владельцу — вчерашний день, кухне — сводка на сегодня. | menu | manage_settings |
| GET | `/api/v1/backoffice/{slug}/reports/preview` | Тот же текст, что уйдёт в Telegram: видно до отправки. | menu | manage_settings |

## Back-office: поставщики

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/supplier-control` | `control` | inventory | manage_purchasing |
| GET | `/api/v1/backoffice/{slug}/supplier-prices` | Все предложения рядом: где товар дешевле. | inventory | manage_purchasing |
| GET | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}/card` | `supplier_card` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}/price-list` | Разбирает прайс и показывает, что нашлось. Сохраняет его отдельный запрос с проверенными строками. | inventory | manage_purchasing |
| PUT | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}/prices` | `save_prices` | inventory | manage_purchasing |
| DELETE | `/api/v1/backoffice/{slug}/supplier-prices/{price_id}` | `delete_price` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}/claims` | `create_claim` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/supplier-claims/{claim_id}` | `claim_action` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/suppliers/{supplier_id}/notes` | `create_note` | inventory | manage_purchasing |
| POST | `/api/v1/backoffice/{slug}/supplier-notes/{note_id}/done` | `finish_note` | inventory | manage_purchasing |

## Back-office: персонал

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/backoffice/{slug}/team/members` | `members` | staff | manage_payroll |
| POST | `/api/v1/backoffice/{slug}/team/members` | `create_member` | staff | manage_payroll |
| PUT | `/api/v1/backoffice/{slug}/team/members/{member_id}` | `update_member` | staff | manage_payroll |
| GET | `/api/v1/backoffice/{slug}/team/shifts` | `shifts` | staff | manage_payroll |
| PUT | `/api/v1/backoffice/{slug}/team/shifts` | Смена сотрудника за день. Все четыре времени пустые — смена удаляется. | staff | manage_payroll |
| POST | `/api/v1/backoffice/{slug}/team/shifts/clock` | `clock` | staff | manage_payroll |
| GET | `/api/v1/backoffice/{slug}/team/me` | Свои смены, начисления и чаевые. Чужих данных здесь нет. | staff |  |
| POST | `/api/v1/backoffice/{slug}/team/me/clock` | `my_clock` | staff |  |
| GET | `/api/v1/backoffice/{slug}/team/payroll` | `payroll` | staff | manage_payroll |
| POST | `/api/v1/backoffice/{slug}/team/entries` | Премия и штраф меняют начисление, выплата сразу проходит по финансам. | staff | manage_payroll |
| DELETE | `/api/v1/backoffice/{slug}/team/entries/{entry_id}` | Ошибочная запись убирается, а деньги возвращаются на счёт встречной операцией. | staff | manage_payroll |

## Categories

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/categories` | `list_categories` |  |  |
| POST | `/api/v1/categories` | `create_category` |  | edit_dish |
| PUT | `/api/v1/categories/{category_id}` | `update_category` |  | edit_dish |
| DELETE | `/api/v1/categories/{category_id}` | `delete_category` |  | edit_dish |
| POST | `/api/v1/categories/reorder` | `reorder_categories` |  | edit_dish |

## Доставка

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/delivery/{slug}/config` | `config` |  |  |
| POST | `/api/v1/delivery/{slug}/orders` | `create` |  |  |
| GET | `/api/v1/delivery/orders/{token}` | Доступ — по случайному ключу заказа. Имя, телефон и адрес не возвращаются. |  |  |

## Dishes

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/dishes` | `list_dishes` |  |  |
| POST | `/api/v1/dishes` | `create_dish` |  | edit_dish |
| PUT | `/api/v1/dishes/{dish_id}` | `update_dish` |  | edit_dish |
| DELETE | `/api/v1/dishes/{dish_id}` | `delete_dish` |  | edit_dish |
| PATCH | `/api/v1/dishes/{dish_id}/toggle-stop-list` | 1-click instant stop-list toggle with row-level transaction lock (with_for_update). |  | toggle_stop_list |
| POST | `/api/v1/dishes/reorder` | `reorder_dishes` |  | edit_dish |
| POST | `/api/v1/dishes/upload-video` | Receives raw video (.mp4, .mov, .webm, .mkv, .avi) or photo from smartphone / DSLR, |  | edit_dish |

## Гость

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/guest/{slug}/table-bill` | Открытый счёт стола со всеми заказами. Его видит тот, кто за столом: по подписи QR-кода или по ключу сессии, | pos |  |
| PUT | `/api/v1/guest/{slug}/table-cart` | Что выбирают за столом. Доступ только по подписи QR-кода: по одному номеру чужой стол не увидеть. | ordering |  |
| POST | `/api/v1/guest/{slug}/feedback` | Оценка визита без запроса счёта. Ставит тот, кто заказывал; повторная оценка заменяет прежнюю. | service_dispatch |  |
| POST | `/api/v1/guest/{slug}/booking` | `booking_status` |  |  |
| POST | `/api/v1/guest/{slug}/booking/cancel` | `cancel_booking` |  |  |

## Kiosk

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/kiosk/{slug}/config` | `get_kiosk_config` | kiosk |  |

## Media

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/media/{media_id}` | `get_media_status` |  |  |
| GET | `/api/v1/media` | `list_media_assets` |  |  |

## Table Reservations

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/reservations/zones` | Публичный эндпоинт: возвращает зоны заведения и список столов |  |  |
| GET | `/api/v1/reservations/admin/zones` | Залы и столы для редактора, вместе с отключёнными: иначе их нельзя включить обратно. |  | вход сотрудника |
| GET | `/api/v1/reservations/slots` | Публичный эндпоинт: отдает доступные слоты времени для гостя, | reservations |  |
| POST | `/api/v1/reservations` | Создание бронирования стола гостем (со смартфона, QR-меню или уличного киоска). | reservations |  |
| POST | `/api/v1/reservations/admin` | Пределы для гостей здесь не действуют: хостес сажает и вне сетки времени, и за стол меньше по вместимости. | reservations | manage_reservations |
| GET | `/api/v1/reservations/admin/list` | Список броней для панели хостес и управляющего (Журнал & Шахматка). | reservations | вход сотрудника |
| PATCH | `/api/v1/reservations/{reservation_id}/status` | 1-Click смена статуса бронирования хостес: |  | manage_reservations |
| POST | `/api/v1/reservations/admin/zones` | Создание новой зоны / зала в ресторане |  | manage_reservations |
| PUT | `/api/v1/reservations/admin/zones/{zone_id}` | Обновление параметров зоны |  | manage_reservations |
| DELETE | `/api/v1/reservations/admin/zones/{zone_id}` | Удаление зоны со всеми столами |  | manage_reservations |
| POST | `/api/v1/reservations/admin/tables` | Создание физического стола в ресторане |  | manage_reservations |
| PUT | `/api/v1/reservations/admin/tables/{table_id}` | Обновление параметров стола (вместимость, номер, активность, координаты, фичи) |  | manage_reservations |
| DELETE | `/api/v1/reservations/admin/tables/{table_id}` | Удаление физического стола |  | manage_reservations |

## Restaurants

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| GET | `/api/v1/restaurants` | Владелец сети видит все заведения, сотрудник — только своё. |  | вход сотрудника |
| POST | `/api/v1/restaurants` | `create_restaurant` |  | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}` | `get_restaurant` |  |  |
| PUT | `/api/v1/restaurants/{slug}` | `update_restaurant` |  | manage_settings |
| PUT | `/api/v1/restaurants/{slug}/theme` | `update_restaurant_theme` |  | manage_settings |
| PUT | `/api/v1/restaurants/{slug}/ui-config` | `update_restaurant_ui_config` |  | manage_settings |
| GET | `/api/v1/restaurants/{slug}/full-menu` | Optimized single-query tree endpoint delivering the complete localized menu. |  |  |
| GET | `/api/v1/restaurants/{slug}/table-signature` | Generates an HMAC-SHA256 signature for a specific table (restaurant admin only). |  | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}/table-signatures` | Batch-generates HMAC signatures for QR printing (restaurant admin only). |  | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}/engine-config` | Returns resolved White-Label configuration for dynamic UI rendering. |  |  |
| POST | `/api/v1/restaurants/{slug}/service-requests` | `create_service_request` | ordering, service_dispatch |  |
| POST | `/api/v1/restaurants/{slug}/usage` | Счётчик открытий меню и касаний киоска для обзора. Кто открыл — не сохраняется. | kiosk |  |
| GET | `/api/v1/restaurants/{slug}/guest-orders` | Статусы заказов этого гостя за последние сутки. Доступ — по случайному ключу его сессии. | ordering |  |
| GET | `/api/v1/restaurants/{slug}/service-requests` | Незавершённые все, завершённые — последние. Список опрашивается каждые секунды и не должен расти годами. |  | вход сотрудника |
| PATCH | `/api/v1/restaurants/{slug}/service-requests/{req_id}/status` | `update_service_request_status` |  | resolve_requests |
| POST | `/api/v1/restaurants/{slug}/service-requests/close-shift` | Закрыть смену: переводит все активные заказы и вызовы в статус COMPLETED. |  | resolve_requests |
| DELETE | `/api/v1/restaurants/{slug}/service-requests/clear-all` | Убирает вызовы и заказы из списка. Записи остаются в отчётах: по ним считают скорость обслуживания и оценки гостей. |  | manage_settings |
| GET | `/api/v1/restaurants/{slug}/kds/orders` | Tablet endpoint for Kitchen Display System (KDS), restaurant staff only. |  | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}/kds/board` | Сводка для поваров: заготовки, сроки годности, нехватка, поставки, стоп-лист. Цен в ней нет. |  | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}/kds/recipes/{dish_id}` | Техкарта для повара: состав и технология без себестоимости. | inventory | вход сотрудника |
| PATCH | `/api/v1/restaurants/{slug}/kds/orders/{req_id}/status` | Kitchen tablet endpoint to update whole order status (COOKING, READY, COMPLETED). | kds | вход сотрудника |
| PATCH | `/api/v1/restaurants/{slug}/kds/orders/{req_id}/items/{item_idx}` | Toggle individual cart item status (COOKING <-> READY) on the kitchen station. | kds | вход сотрудника |
| GET | `/api/v1/restaurants/{slug}/telegram-settings` | Состояние интеграции для формы настроек, без самого токена. |  | manage_settings |
| POST | `/api/v1/restaurants/{slug}/test-telegram` | Admin endpoint to verify Telegram bot token and chat connection. |  | manage_settings |
| POST | `/api/v1/restaurants/{target_slug}/clone-menu-from/{source_slug}` | Clones all categories and dishes from a donor restaurant into the target restaurant. |  | edit_dish |

## Translation

| Метод | Адрес | Что делает | Модуль | Право |
|---|---|---|---|---|
| POST | `/api/v1/translate` | `translate_content` |  |  |
