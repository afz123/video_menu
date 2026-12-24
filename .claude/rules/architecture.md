# Архитектура: лицензии, интерфейс, динамические данные

## Уровень 1 — коммерческие модули (`enabled_modules`)

`menu` (ядро, всегда активно), `ordering`, `service_dispatch`, `guest_finance`, `reservations`, `kiosk`, `kds`.

Модули учёта подключаются отдельно и не входят в `DEFAULT_MODULES`: `pos`, `inventory`, `finance`, `analytics`, `staff`, `loyalty`, `delivery`. Код: `backend/app/services/operations/`, `backend/app/api/v1/backoffice/`, `frontend/src/features/backoffice/`.

Источники истины, менять только вместе:
- бэкенд: `backend/app/core/licensing.py` — `ModuleAccess`, `DEFAULT_MODULES`, `MODULE_TITLES`, `require_module()`;
- фронтенд: `frontend/src/context/ModuleContext.jsx` — `MODULES`, `useModules().hasModule()`.

Если модуль выключен:
- эндпоинт отвечает `403` через `require_module(restaurant, ModuleAccess.X)`;
- `/kiosk/:slug` и `/kds/:slug` показывают `ModuleDisabledScreen`, без белого экрана;
- элементы интерфейса не рендерятся вообще (условный рендер, не `display: none`);
- `guest_finance`: сервисный сбор и чаевые не начисляются и на сервере тоже.

Менять `enabled_modules` может только `superadmin`.

Новый модуль добавь и в отчёт: `MODULES` и `BUILDERS` в `backend/app/services/operations/overview.py`. Оттуда его берут «Обзор» и Telegram. Проблему, о которой надо писать сразу, создавай через `r.alert("critical", ..., items=[...])`: по `items` бот понимает, что о ней уже писал.

## Уровень 2 — конструктор интерфейса (`ui_config`)

Секции: `admin_tabs`, `header`, `dish_card`, `service_bar`, `cart`, `kiosk`, `kitchen_pacing`, `kds`.

- Проверка флага — строго `section.show_feature !== false`: отсутствующий флаг означает «включено».
- Каждая новая кнопка или видимый блок получает флаг. Добавь его сразу в четыре места:
  1. `DEFAULT_UI_CONFIG` в `backend/app/core/config.py`;
  2. `DEFAULT_UI_CONFIG` в `frontend/src/context/UIConfigContext.jsx`;
  3. переключатель с подписью в `frontend/src/features/admin/UIConfigManager.jsx`;
  4. условие рендера в самом компоненте.
- Подписи, иконки и состав кнопок, которые ресторан может захотеть изменить, хранятся в конфиге (образец — `service_bar.staff_call_buttons`), а не в JSX.
- Конфиг лежит в `restaurant.theme_config["ui_config"]`. `PUT /{slug}/theme` заменяет `theme_config` целиком, поэтому не теряй при этом `ui_config`.
- **Защита от самоблокировки:** `admin_tabs.show_ui_config_tab` нельзя выключить ни поштучно, ни групповой операцией; аварийная кнопка SOS в `DashboardLayout.jsx` остаётся.

## Динамические данные

| Что | Откуда |
|---|---|
| Валюта (код и символ) | `restaurant.currency`: TJS, RUB, USD, EUR, KZT, UZS, AED |
| Залы и столы | `TableZone` (`floor`), `DiningTable` (`cabin` / `round` / `square`, `pos_x`, `pos_y`) |
| Вызовы персонала | `restaurant.call_types_enabled` |
| Языки | `restaurant.supported_locales`, `restaurant.default_locale` |
| Сервисный сбор | `restaurant.service_charge_percent` (0 — допустимое значение, проверяй на `None` / `null`, а не через `or` / `\|\|`) |
| Лимит посадки | `ui_config.kitchen_pacing.max_pacing_tables_per_slot` |
| Кулдаун вызова | `ui_config.kitchen_pacing.cooldown_seconds`, одинаково на клиенте и сервере |

Литералы вроде `'TJS'`, `10.0`, `45`, `['ru','en','tj']` допустимы только как запасное значение на границе данных. В новом коде не добавляй ещё одну копию: используй существующую константу или вынеси её.
