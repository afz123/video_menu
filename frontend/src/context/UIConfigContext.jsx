import React, { createContext, useContext, useMemo } from 'react';

export const DEFAULT_UI_CONFIG = {
  admin_tabs: {
    show_dishes_tab: true,
    show_reservations_tab: true,
    show_service_requests_tab: true,
    show_staff_tab: true,
    show_ui_config_tab: true,
    show_categories_tab: true,
    show_settings_tab: true,
    show_theme_tab: true,
    show_preview_tab: true,
    show_analytics_tab: true,
    show_pos_tab: true,
    show_purchasing_tab: true,
    show_inventory_tab: true,
    show_recipes_tab: true,
    show_finance_tab: true,
    show_overview_tab: true,
    show_telegram_reports: true,
    show_team_tab: true,
    show_audit_tab: true,
    show_guests_tab: true,
    show_delivery_tab: true,
    show_my_work_tab: true,
    allow_self_clock: true,
    sound_new_requests: true,
    show_launch_steps: true,
    show_finance_calendar: true,
    show_finance_budget: true,
    show_deep_analytics: true,
    show_export_all: true,
    show_report_builder: true
  },
  header: {
    show_brand_name: true,
    show_table_badge: true,
    show_change_table_btn: true,
    show_language_picker: true,
    show_categories_drawer: true,
    show_category_pills: true,
    show_dietary_chips: true,
    show_table_booking_btn: true,
    show_my_booking: true,
    show_search: true,
    apply_category_schedule: true
  },
  dish_card: {
    show_sound_toggle: true,
    show_slide_counter: true,
    show_badges: true,
    show_price: true,
    show_short_description: true,
    show_sommelier_pairing: true,
    show_weight: true,
    show_calories: true,
    show_allergens: true,
    show_ingredients: true,
    show_serving_details: true,
    show_details_toggle: true,
    show_add_to_cart_btn: true
  },
  service_bar: {
    table_check: 'any',
    show_service_bar: true,
    show_call_waiter_btn: true,
    show_request_bill_btn: true,
    show_cart_btn: true,
    show_quick_requests: true,
    show_nps_rating: true,
    show_comment_input: true,
    staff_call_buttons: [
      { id: 'waiter', label: 'Официант', icon: '🛎️', enabled: true },
      { id: 'sommelier', label: 'Сомелье', icon: '🍷', enabled: true },
      { id: 'hookah', label: 'Кальянщик', icon: '💨', enabled: true },
      { id: 'admin', label: 'Управляющий', icon: '👔', enabled: true }
    ],
    quick_requests_list: [
      '🧊 Лёд и вода',
      '🥢 Приборы и салфетки',
      '🍋 Лимон к чаю',
      '🧂 Соль / перец',
      '🥫 Дополнительный соус'
    ]
  },
  cart: {
    wishlist_only_mode: false,
    allow_self_ordering: true,
    show_service_charge: true,
    show_waiter_screen_btn: true,
    show_live_status_tracker: true,
    show_split_bill: true,
    show_smart_item_split: true,
    show_tip_tiers: true,
    show_delivery_btn: true,
    show_table_bill: true,
    show_table_cart: true
  },
  kiosk: {
    show_mini_qr: true,
    show_booking_btn: true,
    show_qr_bridge_btn: true,
    show_details_modal: true,
    allow_sound_in_modal: true,
    show_floor_plan: true
  },
  kitchen_pacing: {
    enable_courses_system: true,
    enable_kitchen_pacing: true,
    enable_waiter_call_cooldown: true,
    cooldown_seconds: 45,
    max_pacing_tables_per_slot: 3
  },
  kds: {
    enable_kds_system: true,
    sound_alerts_enabled: true,
    notify_waiter_on_ready: true,
    alert_critical_delay_minutes: 18,
    show_recipe_btn: true,
    show_stop_btn: true,
    show_board_btn: true,
    show_summary: true,
    show_table_pace: true
  }
};

const UIConfigContext = createContext(DEFAULT_UI_CONFIG);

export const UIConfigProvider = ({ customConfig, children }) => {
  const mergedConfig = useMemo(() => {
    if (!customConfig || typeof customConfig !== 'object') return DEFAULT_UI_CONFIG;

    const result = {};
    const allSections = new Set([
      ...Object.keys(DEFAULT_UI_CONFIG),
      ...Object.keys(customConfig)
    ]);

    allSections.forEach((section) => {
      const defaultSec = DEFAULT_UI_CONFIG[section] || {};
      const customSec = customConfig[section] || {};

      result[section] = {
        ...defaultSec,
        ...customSec
      };
    });

    return result;
  }, [customConfig]);

  return (
    <UIConfigContext.Provider value={mergedConfig}>
      {children}
    </UIConfigContext.Provider>
  );
};

export const useUI = () => useContext(UIConfigContext);
