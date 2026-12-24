import { lazy } from 'react';
import { MODULES } from '../../context/ModuleContext';

// Экраны учёта грузятся отдельно: гостю с телефоном они не нужны
const panel = (load, name) => lazy(() => load().then((m) => ({ default: m[name] })));

/** Управляющий видит всё, остальным нужно право. Страница без права открыта каждому сотруднику. Те же правила проверяет сервер. */
export const canOpen = (tab, role, permissions) =>
  ['superadmin', 'manager'].includes(role) || !tab.permission
  || (permissions || []).some((p) => p === '*' || p === tab.permission);

/** Вкладки учёта: лицензия (module), флаг конструктора интерфейса (flag) и право сотрудника (permission). */
export const BACKOFFICE_TABS = [
  { id: 'overview', permission: 'view_analytics', label: 'Обзор', module: MODULES.MENU, flag: 'show_overview_tab', Component: panel(() => import('./OverviewPanel'), 'OverviewPanel') },
  { id: 'analytics', permission: 'view_analytics', label: 'Аналитика', module: MODULES.ANALYTICS, flag: 'show_analytics_tab', Component: panel(() => import('./AnalyticsPanel'), 'AnalyticsPanel') },
  { id: 'pos', permission: 'operate_pos', label: 'Касса и счета', module: MODULES.POS, flag: 'show_pos_tab', Component: panel(() => import('./PosPanel'), 'PosPanel') },
  { id: 'purchasing', permission: 'manage_purchasing', label: 'Закупки', module: MODULES.INVENTORY, flag: 'show_purchasing_tab', Component: panel(() => import('./PurchasingPanel'), 'PurchasingPanel') },
  { id: 'inventory', permission: 'manage_inventory', label: 'Склад', module: MODULES.INVENTORY, flag: 'show_inventory_tab', Component: panel(() => import('./InventoryPanel'), 'InventoryPanel') },
  { id: 'recipes', permission: 'manage_inventory', label: 'Техкарты', module: MODULES.INVENTORY, flag: 'show_recipes_tab', Component: panel(() => import('./RecipesPanel'), 'RecipesPanel') },
  { id: 'finance', permission: 'manage_finance', label: 'Финансы', module: MODULES.FINANCE, flag: 'show_finance_tab', Component: panel(() => import('./FinancePanel'), 'FinancePanel') },
  { id: 'delivery', permission: 'manage_delivery', label: 'Доставка', module: MODULES.DELIVERY, flag: 'show_delivery_tab', Component: panel(() => import('./DeliveryPanel'), 'DeliveryPanel') },
  { id: 'guests', permission: 'manage_guests', label: 'Гости и бонусы', module: MODULES.LOYALTY, flag: 'show_guests_tab', Component: panel(() => import('./GuestsPanel'), 'GuestsPanel') },
  { id: 'team', permission: 'manage_payroll', label: 'График и зарплата', module: MODULES.STAFF, flag: 'show_team_tab', Component: panel(() => import('./TeamPanel'), 'TeamPanel') },
  { id: 'audit', permission: 'manage_settings', label: 'Журнал действий', module: MODULES.MENU, flag: 'show_audit_tab', Component: panel(() => import('./AuditPanel'), 'AuditPanel') },
  { id: 'my_work', label: 'Моя смена', module: MODULES.STAFF, flag: 'show_my_work_tab', Component: panel(() => import('./MyWorkPanel'), 'MyWorkPanel') }
];
