import React, { useState, useEffect } from 'react';
import { Button, Card, PageHead, Switch, notify } from './ui';
import { menuService } from '../../services/menuService';
import { DEFAULT_UI_CONFIG } from '../../context/UIConfigContext';
import { Check, Plus, Trash2 } from 'lucide-react';

const Toggles = ({ items, config, onToggle }) => (
  <div className="ad-toggles">
    {items.map((item) => (
      <div key={item.key} className="ad-toggle">
        <span>{item.label}<small>{item.desc}</small></span>
        <Switch on={config[item.key] !== false} onChange={() => onToggle(item.key)} label={item.label} />
      </div>
    ))}
  </div>
);

export const UIConfigManager = ({ restaurantSlug, initialConfig, serviceChargePercent, onSaved }) => {
  const [config, setConfig] = useState(() => {
    const base = {};
    const allSections = new Set([
      ...Object.keys(DEFAULT_UI_CONFIG),
      ...(initialConfig ? Object.keys(initialConfig) : [])
    ]);

    allSections.forEach((sec) => {
      base[sec] = {
        ...(DEFAULT_UI_CONFIG[sec] || {}),
        ...((initialConfig && initialConfig[sec]) || {})
      };
    });
    return base;
  });

  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [newBtnLabel, setNewBtnLabel] = useState('');
  const [newBtnIcon, setNewBtnIcon] = useState('🛎️');
  const [newQuickReqText, setNewQuickReqText] = useState('');

  useEffect(() => {
    if (initialConfig) {
      const base = {};
      const allSections = new Set([
        ...Object.keys(DEFAULT_UI_CONFIG),
        ...Object.keys(initialConfig)
      ]);

      allSections.forEach((sec) => {
        base[sec] = {
          ...(DEFAULT_UI_CONFIG[sec] || {}),
          ...(initialConfig[sec] || {})
        };
      });
      setConfig(base);
    }
  }, [initialConfig]);

  const toggle = (section, key) => {
    if (section === 'admin_tabs' && key === 'show_ui_config_tab') {
      notify('Страницу конструктора нельзя выключить: иначе вернуть остальные будет негде');
      return;
    }
    setConfig((prev) => {
      const currentSection = prev[section] || {};
      const currentValue = currentSection[key] !== false;
      return {
        ...prev,
        [section]: {
          ...currentSection,
          [key]: !currentValue
        }
      };
    });
  };

  const setAllInSection = (section, value) => {
    setConfig((prev) => {
      const updatedSection = {};
      const template = DEFAULT_UI_CONFIG[section] || prev[section] || {};
      Object.keys(template).forEach((k) => {
        // Admin Deadlock Prevention: вкладку конструктора запрещено выключать через групповую операцию
        if (section === 'admin_tabs' && k === 'show_ui_config_tab' && !value) {
          updatedSection[k] = true;
        } else {
          updatedSection[k] = value;
        }
      });
      return { ...prev, [section]: updatedSection };
    });
  };

  const handleSave = async () => {
    setIsSaving(true);
    try {
      try {
        await menuService.updateUIConfig(restaurantSlug, config);
      } catch (_) {
        await menuService.updateRestaurant(restaurantSlug, {
          ui_config: config
        });
      }
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 3000);
      if (onSaved) onSaved(config);
    } catch (err) {
      notify('Ошибка при сохранении конфигурации: ' + err.message);
    } finally {
      setIsSaving(false);
    }
  };

  const currentSvcPercent = serviceChargePercent ?? 10;

  const SECTIONS = [
    {
      id: 'admin_tabs',
      title: 'Страницы админки',
      items: [
        { key: 'show_dishes_tab', label: 'Блюда и стоп-лист', desc: 'Управление каталогом блюд, ценами и стоп-листом' },
        { key: 'show_reservations_tab', label: 'Брони и столы', desc: 'Журнал броней, шахматка и рассадка' },
        { key: 'show_service_requests_tab', label: 'Вызовы и заказы', desc: 'Запросы гостей со столов' },
        { key: 'show_staff_tab', label: 'Сотрудники и доступ', desc: 'Управление официантами, хостес, поварами и их правами' },
        { key: 'show_ui_config_tab', label: 'Конструктор интерфейса', desc: 'Переключатели интерфейса и визуальных блоков' },
        { key: 'show_categories_tab', label: 'Разделы меню', desc: 'Структура разделов кухни и бара' },
        { key: 'show_settings_tab', label: 'Заведение', desc: 'Реквизиты, контакты, Telegram и пароли' },
        { key: 'show_theme_tab', label: 'Оформление', desc: 'Цветовая палитра и параметры киоска' },
        { key: 'show_preview_tab', label: 'QR-коды и ссылки', desc: 'Генератор и печать QR-кодов столов' },
        { key: 'show_analytics_tab', label: 'Аналитика', desc: 'Показатели, прибыль, меню и подсказки' },
        { key: 'show_pos_tab', label: 'Касса и счета', desc: 'Зал, счета столов, оплата и кассовые смены' },
        { key: 'show_purchasing_tab', label: 'Закупки', desc: 'Поставщики, план закупок и заявки' },
        { key: 'show_inventory_tab', label: 'Склад', desc: 'Остатки, накладные, списания и инвентаризация' },
        { key: 'show_recipes_tab', label: 'Техкарты', desc: 'Состав, себестоимость и цех каждого блюда' },
        { key: 'show_finance_tab', label: 'Финансы', desc: 'Счета, расходы, прибыль и долги поставщикам' },
        { key: 'show_overview_tab', label: 'Обзор', desc: 'Отчёт по каждому модулю и список срочных дел' },
        { key: 'show_telegram_reports', label: 'Отчёты в Telegram', desc: 'Настройка ежедневных отчётов и срочных оповещений в «Обзоре»' },
        { key: 'show_team_tab', label: 'График и зарплата', desc: 'Смены, табель, премии, выплаты и чаевые' },
        { key: 'show_audit_tab', label: 'Журнал действий', desc: 'Кто делал скидки, отмены, возвраты, менял цены и права' },
        { key: 'show_guests_tab', label: 'Гости и бонусы', desc: 'База гостей и правила бонусов' },
        { key: 'show_delivery_tab', label: 'Доставка', desc: 'Заказы на доставку и самовывоз' },
        { key: 'show_my_work_tab', label: 'Моя смена', desc: 'Сотрудник видит свой график, начисления и чаевые' },
        { key: 'allow_self_clock', label: 'Отметка прихода самим сотрудником', desc: 'Кнопки «Пришёл» и «Ушёл» на странице «Моя смена»' },
        { key: 'sound_new_requests', label: 'Звук новых вызовов и броней', desc: 'Звонок в админке, когда гость зовёт, заказывает или бронирует' },
        { key: 'show_launch_steps', label: 'Что осталось настроить', desc: 'Список шагов запуска в «Обзоре»' },
        { key: 'show_finance_calendar', label: 'Календарь платежей', desc: 'Будущие платежи и прогноз денег в «Финансах»' },
        { key: 'show_finance_budget', label: 'План и факт', desc: 'План на месяц и его выполнение в «Финансах»' },
        { key: 'show_deep_analytics', label: 'Зал, гости и расход сырья', desc: 'Подробные отчёты в «Аналитике»' },
        { key: 'show_export_all', label: 'Все отчёты одним файлом', desc: 'Кнопка выгрузки в Excel в «Аналитике»' },
        { key: 'show_report_builder', label: 'Свои отчёты', desc: 'Конструктор отчётов в «Аналитике»' }
      ]
    },
    {
      id: 'header',
      title: 'Меню гостя: шапка',
      items: [
        { key: 'show_brand_name', label: 'Название ресторана', desc: 'Отображение логотипа/бренда сверху' },
        { key: 'show_table_badge', label: 'Номер стола', desc: 'Индикатор стола, за которым сидит гость' },
        { key: 'show_change_table_btn', label: 'Возможность сменить стол', desc: 'Разрешить гостю менять номер стола вручную' },
        { key: 'show_language_picker', label: 'Переключатель языка (RU/EN/TJ)', desc: 'Выбор языка меню гостем' },
        { key: 'show_categories_drawer', label: 'Кнопка меню «Разделы»', desc: 'Нижнее меню быстрого выбора категории' },
        { key: 'show_category_pills', label: 'Горизонтальные табы категорий', desc: 'Кнопки быстрого переключения разделов' },
        { key: 'show_dietary_chips', label: 'Быстрые фильтры («Хиты», «Острое»)', desc: 'Чипсы для моментальной фильтрации' },
        { key: 'show_table_booking_btn', label: 'Кнопка бронирования в меню («Разделы»)', desc: 'Позволяет гостям бронировать стол онлайн прямо из каталога' },
        { key: 'show_my_booking', label: 'Моя бронь', desc: 'Гость видит состояние своей брони и может её отменить' },
        { key: 'show_search', label: 'Поиск по меню', desc: 'Поиск блюда по названию и продуктам, отбор без аллергенов' },
        { key: 'apply_category_schedule', label: 'Часы подачи разделов', desc: 'Завтраки и ланчи нельзя заказать вне указанных часов' }
      ]
    },
    {
      id: 'dish_card',
      title: 'Меню гостя: карточка блюда',
      items: [
        { key: 'show_sound_toggle', label: 'Кнопка звука', desc: 'Гость включает звук видео' },
        { key: 'show_slide_counter', label: 'Счетчик слайдов (1/12)', desc: 'Индикатор номера текущего блюда в категории' },
        { key: 'show_badges', label: 'Метки блюда', desc: 'Плашки «Хит», «Выбор Шефа», «NEW», «Острое» поверх видео' },
        { key: 'show_price', label: 'Стоимость блюда и валюта', desc: 'Отображение цены позиции' },
        { key: 'show_short_description', label: 'Краткое описание', desc: 'Текст описания под названием блюда' },
        { key: 'show_sommelier_pairing', label: 'Рекомендация напитка', desc: 'Напиток, который подходит к блюду' },
        { key: 'show_weight', label: 'Вес порции', desc: 'Вес порции (например: 350 г или 400 мл)' },
        { key: 'show_calories', label: 'Калории (Ккал / БЖУ)', desc: 'Энергетическая ценность блюда' },
        { key: 'show_allergens', label: 'Предупреждение об аллергенах', desc: 'Орехи, лактоза, глютен и др.' },
        { key: 'show_ingredients', label: 'Полный состав и ингредиенты', desc: 'Подробный список компонентов в карточке' },
        { key: 'show_serving_details', label: 'Особенности подачи от шефа', desc: 'Температура, гарнировка, соусы' },
        { key: 'show_details_toggle', label: 'Кнопка «Подробнее / Скрыть»', desc: 'Разворачивание полного состава по тапу' },
        { key: 'show_add_to_cart_btn', label: 'Кнопка «В заказ / Настроить»', desc: 'Если выключить — меню превращается в презентационный каталог' }
      ]
    },
    {
      id: 'service_bar',
      title: 'Меню гостя: нижняя панель',
      groups: [
        {
          title: 'Кнопки',
          desc: 'Кнопки, которые видит гость внизу экрана на мобильном телефоне',
          items: [
            { key: 'show_service_bar', label: 'Нижняя панель', desc: 'Выключает все кнопки внизу экрана' },
            { key: 'show_call_waiter_btn', label: 'Кнопка «Позвать официанта»', desc: 'Открывает окно выбора специалиста и быстрых просьб' },
            { key: 'show_request_bill_btn', label: 'Кнопка «Счёт»', desc: 'Открывает выбор оплаты (карта/наличные) и оценку визита' },
            { key: 'show_cart_btn', label: 'Кнопка «Заказ (Корзина)»', desc: 'Отображение кнопки корзины со счетчиком блюд' }
          ]
        },
        {
          title: 'Окно вызова и счёта',
          desc: 'Элементы внутри всплывающего окна гостя',
          items: [
            { key: 'show_quick_requests', label: 'Быстрые просьбы в 1 тап', desc: 'Чипсы: «Лёд и вода», «Приборы и салфетки», «Лимон»...' },
            { key: 'show_comment_input', label: 'Поле текстового комментария', desc: 'Поле для ввода произвольного текста или пожелания' },
            { key: 'show_nps_rating', label: 'Оценка визита 1-5 звезд', desc: 'NPS-оценка перед запросом счёта' }
          ]
        }
      ]
    },
    {
      id: 'cart',
      title: 'Корзина и заказ',
      items: [
        { key: 'wishlist_only_mode', label: 'Режим «Список блюд / Блокнот»', desc: 'Корзина работает как список желаний гостя без фиксации чека и отправки на кухню' },
        { key: 'allow_self_ordering', label: 'Кнопка «Отправить заказ на кухню»', desc: 'Прямая отправка заказа в зал/цех' },
        { key: 'show_waiter_screen_btn', label: 'Кнопка «Показать официанту»', desc: 'Полноэкранный режим показа экрана при личном заказе' },
        { 
          key: 'show_service_charge', 
          label: `Сервисный сбор за обслуживание (${currentSvcPercent}%)`, 
          desc: `Обязательный сбор в счёте гостя. Процент задаётся на странице «Заведение». Если выключить, сбор не начисляется` 
        },
        { 
          key: 'show_tip_tiers', 
          label: 'Добровольные чаевые официанту (10%, 15%, 20%)', 
          desc: 'Кнопки быстрой благодарности персоналу по желанию гостя в корзине' 
        },
        { key: 'show_live_status_tracker', label: 'Состояние заказа', desc: 'Принят, готовится, подаётся' },
        { key: 'show_split_bill', label: 'Деление счёта поровну', desc: 'Разделение суммы между гостями на 1–6 персон' },
        { key: 'show_delivery_btn', label: 'Доставка и самовывоз в корзине', desc: 'Гость оформляет заказ без стола. Нужны модули доставки и кассы' },
        { key: 'show_table_bill', label: 'Счёт стола на телефоне', desc: 'Гость видит общий счёт из кассы: блюда, скидку, сбор и бонусы' },
        { key: 'show_table_cart', label: 'Общая корзина стола', desc: 'Гости видят, что выбирают соседи, и отправляют всё одним заказом. Нужен QR-код с подписью' },
        { key: 'show_smart_item_split', label: 'Деление счёта по блюдам', desc: 'Позволяет отметить личные блюда и разделить общие позиции' },
      ]
    },
    {
      id: 'kiosk',
      title: 'Уличный экран',
      items: [
        { key: 'show_mini_qr', label: 'Мини QR-код на заставке', desc: 'QR-код в углу рекламного видео для прохожих' },
        { key: 'show_booking_btn', label: 'Кнопка «Забронировать стол»', desc: 'Сбор заявок на бронирование с улицы' },
        { key: 'show_qr_bridge_btn', label: 'Кнопка «Забрать меню на телефон»', desc: 'Большой QR-код передачи каталога на смартфон' },
        { key: 'show_details_modal', label: 'Полноэкранная карточка блюда', desc: 'Открытие видео и состава при тапе на блюдо' },
        { key: 'allow_sound_in_modal', label: 'Звук в карточке киоска', desc: 'Разрешить включение звука на уличном экране' },
        { key: 'show_floor_plan', label: 'Карта залов', desc: 'Визуальный выбор стола на плане ресторана' }
      ]
    },
    {
      id: 'kitchen_pacing',
      title: 'Подача и загрузка кухни',
      items: [
        { 
          key: 'enable_courses_system', 
          label: 'Порядок подачи', 
          desc: 'Гость выбирает, что подать сначала. Без него заказ идёт одним списком' 
        },
        { 
          key: 'enable_kitchen_pacing', 
          label: 'Лимит посадки', 
          desc: 'Не даёт забронировать слишком много столов на одно время. Без лимита бронь ограничена только числом столов' 
        },
        { 
          key: 'enable_waiter_call_cooldown', 
          label: `Пауза между вызовами, ${config.kitchen_pacing?.cooldown_seconds ?? 45} с`, 
          desc: 'Стол не может вызывать официанта чаще. Гость видит, что вызов уже принят' 
        }
      ]
    },
    {
      id: 'kds',
      title: 'Экран кухни',
      items: [
        { 
          key: 'enable_kds_system', 
          label: 'Экран кухни', 
          desc: 'Заказы приходят на планшет поваров. Без него кухня работает по чеку или Telegram' 
        },
        { 
          key: 'sound_alerts_enabled', 
          label: 'Звуковой сигнал при новом чеке', 
          desc: 'Планшет подаёт сигнал при новом заказе' 
        },
        { 
          key: 'notify_waiter_on_ready', 
          label: 'Сообщение официанту о готовности', 
          desc: 'Приходит в Telegram смены, когда повар нажал «Готово»' 
        },
        { key: 'show_recipe_btn', label: 'Техкарта в заказе', desc: 'Повар открывает состав и технологию блюда. Нужен модуль склада' },
        { key: 'show_stop_btn', label: 'Стоп-лист с экрана кухни', desc: 'Повар снимает блюдо с продажи сам. Нужно право на стоп-лист' },
        { key: 'show_board_btn', label: 'Сводка кухни', desc: 'Что заготовить, что использовать первым, чего не хватит и что везут' },
        { key: 'show_summary', label: 'Строка «Готовить»', desc: 'Сколько всего порций каждого блюда ждут кухню' },
        { key: 'show_table_pace', label: 'Темп стола', desc: 'Что ещё не готово у стола и когда начинать блюдо, чтобы всё вышло вместе' }
      ]
    }
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div className="ad-sticky">
        <PageHead actions={(
          <>
            {savedSuccess && <span className="ad-tag good" role="status">Сохранено</span>}
            <Button icon={Check} disabled={isSaving} onClick={handleSave}>{isSaving ? 'Сохраняю…' : 'Сохранить'}</Button>
          </>
        )}>
          Что видят гости и персонал. Изменения вступят в силу после сохранения
        </PageHead>
      </div>

      {SECTIONS.map((sec) => {
        const secConfig = config[sec.id] || {};

        return (
          <Card key={sec.id} style={{ padding: '24px 32px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap', marginBottom: '8px' }}>
              <h3 style={{ fontSize: '16px' }}>{sec.title}</h3>

              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  onClick={() => setAllInSection(sec.id, true)}
                  className="ad-btn outline small"
                >
                  Включить все
                </button>
                <button
                  type="button"
                  onClick={() => setAllInSection(sec.id, false)}
                  className="ad-btn outline small"
                >
                  Выключить все
                </button>
              </div>
            </div>

            {/* If section has structured sub-groups (e.g. Service Bar) */}
            {sec.groups ? (
              sec.groups.map((group) => (
                <div key={group.title} style={{ marginTop: '16px' }}>
                  <h4 style={{ fontSize: '13px', fontWeight: 500, color: 'var(--text-dim)' }}>{group.title}</h4>
                  <Toggles items={group.items} config={secConfig} onToggle={(key) => toggle(sec.id, key)} />
                </div>
              ))
            ) : (
              <Toggles items={sec.items} config={secConfig} onToggle={(key) => toggle(sec.id, key)} />
            )}

            {sec.id === 'service_bar' && (
              <>
                {/* Manage Staff Call Buttons (Динамический список кнопок вызова: Официант, Сомелье, Кальянщик...) */}
                {(() => {
                  const staffList = secConfig.staff_call_buttons || (
                    secConfig.custom_call_buttons && secConfig.custom_call_buttons.length > 0
                      ? secConfig.custom_call_buttons
                      : [
                          { id: 'waiter', label: 'Официант', icon: '🛎️', enabled: true },
                          { id: 'sommelier', label: 'Сомелье', icon: '🍷', enabled: true },
                          { id: 'hookah', label: 'Кальянщик', icon: '💨', enabled: true },
                          { id: 'admin', label: 'Управляющий', icon: '👔', enabled: true }
                        ]
                  );

                  return (
                    <div style={{
                      marginTop: '20px',
                      padding: '20px',
                      backgroundColor: 'var(--surface-1)',
                      borderRadius: '12px',
                      border: '1px solid var(--line-strong)'
                    }}>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
                        <div>
                          <div style={{ fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <span>Кого может позвать гость</span>
                            <span style={{ fontSize: '12px', color: 'var(--accent-gold)', background: 'var(--accent-soft)', padding: '2px 8px', borderRadius: '8px' }}>
                              {staffList.length} кнопок
                            </span>
                          </div>
                          <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
                            Полный контроль над кнопками: удаляйте ненужные (кальянщик, сомелье или официант), временно скрывайте или создавайте любые свои («Детский стул», «Бармен», «Плед»).
                          </div>
                        </div>
                      </div>

                      {/* Buttons list */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '16px' }}>
                        {staffList.length === 0 ? (
                          <div style={{ fontSize: '12px', color: 'var(--text-muted)', padding: '8px 0' }}>
                            Все кнопки удалены. Добавьте нужные кнопки ниже.
                          </div>
                        ) : (
                          staffList.map((btn, bIdx) => {
                            const isBtnActive = btn.enabled !== false;
                            return (
                              <div
                                key={btn.id || bIdx}
                                style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'space-between',
                                  padding: '12px 16px',
                                  backgroundColor: 'var(--field)',
                                  borderRadius: '8px',
                                  border: isBtnActive ? '1px solid var(--line-strong)' : '1px solid var(--line)'
                                }}
                              >
                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                  <span style={{ fontSize: '18px' }}>{btn.icon || '🛎️'}</span>
                                  <div>
                                    <div style={{ fontSize: '14px', fontWeight: '500', color: isBtnActive ? 'var(--text-main)' : 'var(--text-muted)' }}>
                                      {btn.label}
                                    </div>
                                    <div style={{ fontSize: '12px', color: isBtnActive ? 'var(--accent-gold)' : 'var(--text-dim)', marginTop: '1px' }}>
                                      {isBtnActive ? 'Видна гостю' : 'Скрыта'}
                                    </div>
                                  </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      const updated = staffList.map((b, i) =>
                                        i === bIdx ? { ...b, enabled: !isBtnActive } : b
                                      );
                                      setConfig((prev) => ({
                                        ...prev,
                                        service_bar: {
                                          ...prev.service_bar,
                                          staff_call_buttons: updated,
                                          custom_call_buttons: updated
                                        }
                                      }));
                                    }}
                                    style={{
                                      background: isBtnActive ? 'var(--accent-soft)' : 'var(--surface-2)',
                                      color: isBtnActive ? 'var(--accent-gold)' : 'var(--text-muted)',
                                      border: isBtnActive ? '1px solid var(--accent-gold)' : '1px solid var(--line)',
                                      borderRadius: '8px',
                                      padding: '6px 12px',
                                      fontSize: '12px',
                                      fontWeight: '500',
                                      cursor: 'pointer'
                                    }}
                                  >
                                    {isBtnActive ? 'Включено' : 'Выключено'}
                                  </button>

                                  <button
                                    type="button"
                                    onClick={() => {
                                      const updated = staffList.filter((_, i) => i !== bIdx);
                                      setConfig((prev) => ({
                                        ...prev,
                                        service_bar: {
                                          ...prev.service_bar,
                                          staff_call_buttons: updated,
                                          custom_call_buttons: updated
                                        }
                                      }));
                                    }}
                                    className="ad-btn danger small"
                                    title="Удалить кнопку навсегда"
                                  >
                                    <Trash2 size={13} />
                                    <span>Удалить</span>
                                  </button>
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>

                      {/* Add new call button form */}
                      <div style={{
                        display: 'flex',
                        gap: '8px',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        padding: '12px',
                        backgroundColor: 'var(--field)',
                        borderRadius: '8px',
                        border: '1px solid var(--line-strong)'
                      }}>
                        <select
                          value={newBtnIcon}
                          onChange={(e) => setNewBtnIcon(e.target.value)}
                          className="ad-input"
                        >
                          <option value="🛎️">🛎️ Официант / Звонок</option>
                          <option value="🍷">🍷 Сомелье</option>
                          <option value="💨">💨 Кальянщик</option>
                          <option value="👔">👔 Управляющий</option>
                          <option value="🪑">🪑 Детский стул</option>
                          <option value="🧣">🧣 Плед</option>
                          <option value="🍸">🍸 Бармен</option>
                          <option value="☕">☕ Бариста</option>
                          <option value="🧊">🧊 Доп. лёд</option>
                          <option value="🥢">🥢 Палочки / Приборы</option>
                          <option value="🧂">🧂 Специи / Соль</option>
                          <option value="🔌">🔌 Зарядка / Powerbank</option>
                          <option value="🚕">🚕 Вызов такси</option>
                          <option value="🧼">🧼 Салфетки</option>
                          <option value="⭐">⭐ Особая просьба</option>
                        </select>

                        <input
                          type="text"
                          placeholder="Название кнопки (например: «Кальянщик» или «Детский стул»)"
                          value={newBtnLabel}
                          onChange={(e) => setNewBtnLabel(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              if (newBtnLabel.trim()) {
                                const newId = `btn_${Date.now()}`;
                                const newBtn = {
                                  id: newId,
                                  label: newBtnLabel.trim(),
                                  icon: newBtnIcon,
                                  enabled: true
                                };
                                const updated = [...staffList, newBtn];
                                setConfig((prev) => ({
                                  ...prev,
                                  service_bar: {
                                    ...prev.service_bar,
                                    staff_call_buttons: updated,
                                    custom_call_buttons: updated
                                  }
                                }));
                                setNewBtnLabel('');
                              }
                            }
                          }}
                          className="ad-input" style={{ flex: 1, minWidth: '220px' }}
                        />

                        <Button
                          variant="primary"
                          type="button"
                          icon={Plus}
                          onClick={() => {
                            if (!newBtnLabel.trim()) return;
                            const newId = `btn_${Date.now()}`;
                            const newBtn = {
                              id: newId,
                              label: newBtnLabel.trim(),
                              icon: newBtnIcon,
                              enabled: true
                            };
                            const updated = [...staffList, newBtn];
                            setConfig((prev) => ({
                              ...prev,
                              service_bar: {
                                ...prev.service_bar,
                                staff_call_buttons: updated,
                                custom_call_buttons: updated
                              }
                            }));
                            setNewBtnLabel('');
                          }}
                          style={{ padding: '8px 16px', fontSize: '13px' }}
                        >
                          Добавить кнопку
                        </Button>
                      </div>
                    </div>
                  );
                })()}

                {/* Manage Quick Requests chips (Быстрые просьбы) */}
                <div style={{
                  marginTop: '16px',
                  padding: '20px',
                  backgroundColor: 'var(--surface-1)',
                  borderRadius: '12px',
                  border: '1px solid var(--line-strong)'
                }}>
                  <div style={{ marginBottom: '12px' }}>
                    <div style={{ fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span>Быстрые просьбы</span>
                      <span style={{ fontSize: '12px', color: 'var(--accent-gold)', background: 'var(--accent-soft)', padding: '2px 8px', borderRadius: '8px' }}>
                        {(secConfig.quick_requests_list || [
                          '🧊 Лёд и вода',
                          '🥢 Приборы и салфетки',
                          '🍋 Лимон к чаю',
                          '🧂 Соль / перец',
                          '🥫 Дополнительный соус'
                        ]).length} просьб
                      </span>
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
                      Управляйте готовыми кнопками-просьбами для гостя. Ненужные можно удалить нажатием на крестик.
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
                    {(secConfig.quick_requests_list || [
                      '🧊 Лёд и вода',
                      '🥢 Приборы и салфетки',
                      '🍋 Лимон к чаю',
                      '🧂 Соль / перец',
                      '🥫 Дополнительный соус'
                    ]).map((req, rIdx) => (
                      <div
                        key={rIdx}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          backgroundColor: 'var(--accent-soft)',
                          border: '1px solid var(--line-strong)',
                          borderRadius: '8px',
                          padding: '6px 12px',
                          fontSize: '12px',
                          color: 'var(--text-main)'
                        }}
                      >
                        <span>{req}</span>
                        <button
                          type="button"
                          onClick={() => {
                            const currentList = secConfig.quick_requests_list || [
                              '🧊 Лёд и вода',
                              '🥢 Приборы и салфетки',
                              '🍋 Лимон к чаю',
                              '🧂 Соль / перец',
                              '🥫 Дополнительный соус'
                            ];
                            const updated = currentList.filter((_, i) => i !== rIdx);
                            setConfig((prev) => ({
                              ...prev,
                              service_bar: {
                                ...prev.service_bar,
                                quick_requests_list: updated
                              }
                            }));
                          }}
                          className="ad-btn danger"
                          title="Удалить просьбу"
                        >
                          ✕
                        </button>
                      </div>
                    ))}
                  </div>

                  <div style={{ display: 'flex', gap: '8px', maxWidth: '480px' }}>
                    <input
                      type="text"
                      placeholder="Новая просьба (например: 🧻 Влажные салфетки)"
                      value={newQuickReqText}
                      onChange={(e) => setNewQuickReqText(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          if (newQuickReqText.trim()) {
                            const currentList = secConfig.quick_requests_list || [
                              '🧊 Лёд и вода',
                              '🥢 Приборы и салфетки',
                              '🍋 Лимон к чаю',
                              '🧂 Соль / перец',
                              '🥫 Дополнительный соус'
                            ];
                            setConfig((prev) => ({
                              ...prev,
                              service_bar: {
                                ...prev.service_bar,
                                quick_requests_list: [...currentList, newQuickReqText.trim()]
                              }
                            }));
                            setNewQuickReqText('');
                          }
                        }
                      }}
                      className="ad-input" style={{ flex: 1 }}
                    />
                    <Button
                      variant="outline"
                      type="button"
                      icon={Plus}
                      onClick={() => {
                        if (!newQuickReqText.trim()) return;
                        const currentList = secConfig.quick_requests_list || [
                          '🧊 Лёд и вода',
                          '🥢 Приборы и салфетки',
                          '🍋 Лимон к чаю',
                          '🧂 Соль / перец',
                          '🥫 Дополнительный соус'
                        ];
                        setConfig((prev) => ({
                          ...prev,
                          service_bar: {
                            ...prev.service_bar,
                            quick_requests_list: [...currentList, newQuickReqText.trim()]
                          }
                        }));
                        setNewQuickReqText('');
                      }}
                      style={{ padding: '8px 12px', fontSize: '12px' }}
                    >
                      Добавить
                    </Button>
                  </div>
                </div>
              </>
            )}

              {sec.id === 'service_bar' && (
                <label style={{ gridColumn: '1 / -1', fontSize: '12px', color: 'var(--text-muted)' }}>
                  Чьи заказы и вызовы принимать
                  <select className="ad-input" style={{ marginTop: '6px' }} value={secConfig.table_check || 'any'}
                    onChange={(e) => setConfig((prev) => ({ ...prev, service_bar: { ...prev.service_bar, table_check: e.target.value } }))}>
                    <option value="any">С любым номером стола</option>
                    <option value="known">Со столов на схеме зала и с QR-кодов этой админки</option>
                    <option value="signed">Только с QR-кодов этой админки. Сначала замените старые коды</option>
                  </select>
                </label>
              )}

              {sec.id === 'kitchen_pacing' && (
                <div style={{
                  gridColumn: '1 / -1',
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                  gap: '12px',
                  marginTop: '8px',
                  padding: '16px',
                  backgroundColor: 'var(--surface-1)',
                  borderRadius: '12px',
                  border: '1px solid var(--line)'
                }}>
                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                      Пауза между вызовами, секунд
                    </label>
                    <input
                      type="number"
                      min="10"
                      max="300"
                      value={secConfig.cooldown_seconds ?? 45}
                      onChange={(e) => setConfig(prev => ({
                        ...prev,
                        kitchen_pacing: {
                          ...prev.kitchen_pacing,
                          cooldown_seconds: parseInt(e.target.value, 10) || 45
                        }
                      }))}
                      className="ad-input"
                    />
                  </div>
                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                      Столов на одно время, не больше
                    </label>
                    <input
                      type="number"
                      min="1"
                      max="20"
                      value={secConfig.max_pacing_tables_per_slot ?? 3}
                      onChange={(e) => setConfig(prev => ({
                        ...prev,
                        kitchen_pacing: {
                          ...prev.kitchen_pacing,
                          max_pacing_tables_per_slot: parseInt(e.target.value, 10) || 3
                        }
                      }))}
                      className="ad-input"
                    />
                  </div>
                </div>
              )}
          </Card>
        );
      })}
    </div>
  );
};
