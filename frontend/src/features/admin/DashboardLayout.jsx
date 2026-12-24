import React, { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import './admin.css';
import { DishFormModal } from './DishFormModal';
import { CreateRestaurantModal } from './CreateRestaurantModal';
import { CategoryManager } from './CategoryManager';
import { ThemeCustomizer } from './ThemeCustomizer';
import { RestaurantSettings } from './RestaurantSettings';
import { AdminLogin } from './AdminLogin';
import { AdminSidebar } from './AdminSidebar';
import { DishesPanel } from './DishesPanel';
import { LinksPanel } from './LinksPanel';
import { ServiceRequestsPanel } from './ServiceRequestsPanel';
import { groupTabs, resolveTab, tabFromHash } from './navigation';
import { isOnKitchen } from './requests';
import { Banner, Button, Toaster, notify } from './ui';
import { UIConfigManager } from './UIConfigManager';
import { PasswordModal } from './PasswordModal';
import { ReservationManager } from './ReservationManager';
import { LicenseModuleManager } from './LicenseModuleManager';
import { StaffManager } from './StaffManager';
import { BACKOFFICE_TABS, canOpen } from '../backoffice';
import { useUI } from '../../context/UIConfigContext';
import { DEFAULT_MODULES, ModuleProvider } from '../../context/ModuleContext';
import { menuService } from '../../services/menuService';
import { newIds, playChime, unlockSoundOnTouch } from '../../services/chime';
import {
  BarChart3, Banknote, Bell, Bike, BookOpen, Building2, Calendar, CalendarClock, Heart, History, Layers,
  Contact, LayoutDashboard, Menu, Package, Palette, QrCode, ShieldCheck, Sliders, Truck, Users, Utensils, Wallet
} from 'lucide-react';

const BACKOFFICE_ICONS = { analytics: BarChart3, pos: Banknote, purchasing: Truck, inventory: Package, recipes: BookOpen, finance: Wallet, overview: LayoutDashboard, delivery: Bike, guests: Heart, team: CalendarClock, audit: History, my_work: Contact };

export const DashboardLayout = ({ defaultSlug = 'asr-royale' } = {}) => {
  const [isAuthenticated, setIsAuthenticated] = useState(() =>
    Boolean(sessionStorage.getItem('admin_session_token'))
  );
  const [restaurants, setRestaurants] = useState([]);
  const [selectedSlug, setSelectedSlug] = useState(defaultSlug || 'asr-royale');
  const [menuData, setMenuData] = useState(null);
  const [requestedTab, setRequestedTab] = useState(() => tabFromHash(window.location.hash));
  const [isNavOpen, setIsNavOpen] = useState(false);
  const [isOffline, setIsOffline] = useState(false);
  const [menuError, setMenuError] = useState(null);
  const [loginNotice, setLoginNotice] = useState(null);
  const [isDishModalOpen, setIsDishModalOpen] = useState(false);
  const [isCreateRestaurantOpen, setIsCreateRestaurantOpen] = useState(false);
  const [isPasswordOpen, setIsPasswordOpen] = useState(false);
  const [editingDish, setEditingDish] = useState(null);
  const [initialCategoryId, setInitialCategoryId] = useState(null);
  const [selectedCategoryFilter, setSelectedCategoryFilter] = useState('all');

  const [serviceRequests, setServiceRequests] = useState([]);
  const [pendingReservationsCount, setPendingReservationsCount] = useState(0);

  // Ответ по прежнему заведению не должен лечь поверх нового
  const slugRef = useRef(selectedSlug);
  slugRef.current = selectedSlug;

  // Права доступа: вкладка лицензий доступна только владельцу платформы (SuperAdmin)
  const currentAdminRole = sessionStorage.getItem('admin_session_role') || 'manager';
  const isSuperAdmin = currentAdminRole === 'superadmin';
  let adminPermissions = [];
  try {
    adminPermissions = JSON.parse(sessionStorage.getItem('admin_session_permissions')) || [];
  } catch (_) { /* повреждённая запись: остаются только права роли */ }
  const can = (permission) => canOpen({ permission }, currentAdminRole, adminPermissions);

  const endSession = (notice = null) => {
    ['role', 'token', 'permissions', 'slug', 'notice'].forEach((key) => sessionStorage.removeItem(`admin_session_${key}`));
    setLoginNotice(notice);
    setIsAuthenticated(false);
  };

  /** Фоновая загрузка: истёкший вход возвращает на форму, обрыв связи виден в шапке. */
  const loadInBackground = async (request, apply) => {
    const slug = selectedSlug;
    try {
      const data = await request(slug);
      setIsOffline(false);
      if (slugRef.current === slug) apply(data);
    } catch (err) {
      if (err.status === 401) endSession('Сеанс закончился. Войдите ещё раз');
      else if (!err.status || err.status >= 500) setIsOffline(true);
    }
  };

  // Официант не смотрит на экран постоянно: новый вызов, заказ или бронь должны быть слышны
  const knownRef = useRef({});
  const soundOnRef = useRef(true);
  const ringForNew = (kind, rows) => {
    if (newIds(knownRef.current[kind], rows).length > 0 && soundOnRef.current) playChime();
    knownRef.current[kind] = new Set([...(knownRef.current[kind] || []), ...rows.map((r) => r.id)]);
  };
  useEffect(unlockSoundOnTouch, []);

  const loadServiceRequests = () => can('resolve_requests') && loadInBackground(
    (slug) => menuService.getServiceRequests(slug), (data) => { ringForNew('requests', (data || []).filter((r) => r.status === 'PENDING')); setServiceRequests(data || []); });

  const loadPendingReservationsCount = () => can('manage_reservations') && loadInBackground(
    (slug) => menuService.getAdminReservations(slug, null, 'PENDING'),
    (data) => { ringForNew('bookings', data || []); setPendingReservationsCount(Array.isArray(data) ? data.length : 0); });

  const loadMenu = async () => {
    const slug = selectedSlug;
    setMenuError(null);
    try {
      const res = await menuService.getFullMenu(slug, true);
      if (slugRef.current === slug) setMenuData(res);
    } catch (err) {
      if (slugRef.current === slug) setMenuError(err.message);
    }
    await Promise.all([loadServiceRequests(), loadPendingReservationsCount()]);
  };

  const loadRestaurants = async () => {
    try {
      const data = await menuService.getRestaurants();
      if (Array.isArray(data) && data.length > 0) {
        setRestaurants(data);
      }
    } catch (err) {
      console.error('Failed to load restaurants list:', err);
    }
  };

  useEffect(() => {
    if (isAuthenticated) loadRestaurants();
  }, [isAuthenticated]);

  useEffect(() => {
    if (!isAuthenticated) return undefined;
    loadMenu();
    const interval = setInterval(() => {
      loadServiceRequests();
      loadPendingReservationsCount();
    }, 6000);
    return () => clearInterval(interval);
  }, [selectedSlug, isAuthenticated]);

  useEffect(() => {
    const onHash = () => setRequestedTab(tabFromHash(window.location.hash));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const setActiveTab = useCallback((id) => {
    setRequestedTab(id);
    setIsNavOpen(false);
    window.scrollTo(0, 0);
    if (tabFromHash(window.location.hash) !== id) window.location.hash = id;
  }, []);

  const selectSlug = (slug) => {
    if (slug === selectedSlug) return;
    setMenuData(null);
    setServiceRequests([]);
    knownRef.current = {};
    setPendingReservationsCount(0);
    setSelectedCategoryFilter('all');
    setSelectedSlug(slug);
    window.history.replaceState(null, '', `/admin/${slug}${window.location.hash}`);
  };

  const restaurant = menuData?.restaurant;
  const categories = menuData?.categories || [];

  useEffect(() => {
    if (restaurant?.theme_config?.colors) {
      const colors = restaurant.theme_config.colors;
      const root = document.documentElement;
      if (colors.background) root.style.setProperty('--bg-core', colors.background);
      if (colors.primary_accent) root.style.setProperty('--accent-gold', colors.primary_accent);
      if (colors.text_primary) root.style.setProperty('--text-main', colors.text_primary);
    }
  }, [restaurant]);

  const handleToggleStopList = async (dishId) => {
    try {
      await menuService.toggleStopList(dishId);
      loadMenu();
    } catch (err) {
      notify('Ошибка переключения стоп-листа: ' + err.message);
    }
  };

  const handleDeleteDish = async (dish) => {
    if (!window.confirm(`Удалить «${dish.name?.ru || dish.name?.en || 'блюдо'}» из меню?`)) return;
    try {
      await menuService.deleteDish(dish.id);
      loadMenu();
    } catch (err) {
      notify('Ошибка при удалении: ' + err.message);
    }
  };

  const handleReorderDishes = async (items) => {
    try {
      await menuService.reorderDishes(items);
      await loadMenu();
    } catch (err) {
      notify('Порядок блюд не сохранён: ' + err.message);
    }
  };

  const allDishes = categories.flatMap((c) =>
    c.dishes.map((d) => ({ ...d, categoryName: c.name?.ru || c.name?.en }))
  );

  const pendingRequestsCount = serviceRequests.filter((r) => r.status === 'PENDING').length;

  const handleResolveServiceRequest = async (req) => {
    if (hasModule('kds') && isOnKitchen(req)
      && !window.confirm('Кухня ещё не отметила заказ готовым. Завершить его и убрать с экрана кухни?')) return;
    try {
      await menuService.updateServiceRequestStatus(selectedSlug, req.id, 'COMPLETED');
      loadServiceRequests();
    } catch (err) {
      notify('Ошибка обновления статуса: ' + err.message);
    }
  };

  const handleCloseShift = async () => {
    if (!window.confirm('Завершить все вызовы и заказы? Незаконченные заказы исчезнут с экрана кухни. Кассовая смена останется открытой.')) {
      return;
    }
    try {
      await menuService.closeServiceShift(selectedSlug);
      notify('Все вызовы и заказы завершены', 'good');
      await loadServiceRequests();
    } catch (err) {
      notify('Не удалось завершить вызовы: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleClearAllRequests = async () => {
    if (!window.confirm('Убрать из списка все вызовы и заказы? Незаконченные завершатся и исчезнут с экрана кухни. В отчётах всё останется.')) {
      return;
    }
    try {
      const res = await menuService.clearServiceRequests(selectedSlug, 'all');
      notify(res.message || 'Список очищен', 'good');
      await loadServiceRequests();
    } catch (err) {
      notify('Ошибка очистки: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleLogout = async () => {
    try {
      await menuService.logoutAdmin(sessionStorage.getItem('admin_session_token'));
    } catch (_) { /* выход на этом устройстве важнее ответа сервера */ }
    endSession();
  };

  const enabledModules = restaurant?.enabled_modules || DEFAULT_MODULES;
  const hasModule = (key) => enabledModules.includes(key);

  const ui = useUI();
  const effectiveUI = restaurant?.theme_config?.ui_config || restaurant?.ui_config || ui || {};
  const adminTabsUI = effectiveUI?.admin_tabs || {};
  soundOnRef.current = adminTabsUI.sound_new_requests !== false;

  const canOpenBackoffice = (tab) =>
    hasModule(tab.module) && adminTabsUI[tab.flag] !== false && canOpen(tab, currentAdminRole, adminPermissions);

  const backofficeItems = BACKOFFICE_TABS.map((tab) => ({
    id: tab.id, label: tab.label, icon: BACKOFFICE_ICONS[tab.id], enabled: canOpenBackoffice(tab)
  }));
  const AVAILABLE_TABS = [
    ...backofficeItems,
    {
      id: 'dishes',
      label: 'Блюда и стоп-лист',
      icon: Utensils,
      count: allDishes.length,
      enabled: adminTabsUI.show_dishes_tab !== false
    },
    {
      id: 'reservations',
      label: 'Брони и столы',
      icon: Calendar,
      count: pendingReservationsCount,
      highlight: pendingReservationsCount > 0,
      enabled: can('manage_reservations') && hasModule('reservations') && adminTabsUI.show_reservations_tab !== false
    },
    {
      id: 'service_requests',
      label: 'Вызовы и заказы',
      icon: Bell,
      count: pendingRequestsCount,
      highlight: pendingRequestsCount > 0,
      enabled: can('resolve_requests') && (hasModule('service_dispatch') || hasModule('ordering')) && adminTabsUI.show_service_requests_tab !== false
    },
    {
      id: 'staff',
      label: 'Сотрудники и доступ',
      icon: Users,
      enabled: can('manage_staff') && adminTabsUI.show_staff_tab !== false
    },
    {
      id: 'ui_config',
      label: 'Конструктор интерфейса',
      icon: Sliders,
      enabled: can('manage_settings') && adminTabsUI.show_ui_config_tab !== false
    },
    {
      id: 'categories',
      label: 'Разделы меню',
      icon: Layers,
      count: categories.length,
      enabled: can('edit_dish') && adminTabsUI.show_categories_tab !== false
    },
    {
      id: 'settings',
      label: 'Заведение',
      icon: Building2,
      enabled: can('manage_settings') && adminTabsUI.show_settings_tab !== false
    },
    {
      id: 'licenses',
      label: 'Модули и тариф',
      icon: ShieldCheck,
      enabled: isSuperAdmin // Скрыто от ресторатора, видно только тебе по мастер-паролю
    },
    {
      id: 'theme',
      label: 'Оформление',
      icon: Palette,
      enabled: can('manage_settings') && adminTabsUI.show_theme_tab !== false
    },
    {
      id: 'preview',
      label: 'QR-коды и ссылки',
      icon: QrCode,
      enabled: adminTabsUI.show_preview_tab !== false
    }
  ].filter((tab) => tab.enabled);

  const navGroups = groupTabs(AVAILABLE_TABS);
  // Конструктор открывается и при выключенной вкладке: иначе панель можно заблокировать самому себе
  const activeTab = requestedTab === 'ui_config' && can('manage_settings') ? 'ui_config' : resolveTab(requestedTab, navGroups);
  const pageTitle = AVAILABLE_TABS.find((tab) => tab.id === activeTab)?.label || (activeTab ? 'Конструктор интерфейса' : 'Нет доступных разделов');
  const newCount = AVAILABLE_TABS.reduce((sum, tab) => sum + (tab.highlight ? tab.count : 0), 0);

  useEffect(() => {
    document.title = isAuthenticated
      ? `${newCount > 0 ? `(${newCount}) ` : ''}${pageTitle}${restaurant?.name ? ` — ${restaurant.name}` : ''}`
      : 'Вход в панель управления';
  }, [isAuthenticated, newCount, pageTitle, restaurant?.name]);

  // Сотрудник одного заведения не видит остальные: сервер всё равно ответил бы отказом
  const ownSlug = isSuperAdmin ? null : sessionStorage.getItem('admin_session_slug');
  const visibleRestaurants = ownSlug ? restaurants.filter((r) => r.slug === ownSlug) : restaurants;

  if (!isAuthenticated) {
    return (
      <AdminLogin
        restaurantSlug={selectedSlug}
        notice={loginNotice}
        onAuthenticated={(_token, session) => {
          setIsAuthenticated(true);
          // Сотрудник филиала сразу попадает в свой ресторан
          if (session?.restaurant_slug) selectSlug(session.restaurant_slug);
        }}
      />
    );
  }

  const openDish = (dish, categoryId = null) => {
    setEditingDish(dish);
    setInitialCategoryId(categoryId);
    setIsDishModalOpen(true);
  };

  return (
    <ModuleProvider enabledModules={enabledModules}>
    <div className="admin ad-shell">
      <AdminSidebar
        groups={navGroups}
        activeTab={activeTab}
        onOpenTab={setActiveTab}
        restaurant={restaurant}
        restaurants={visibleRestaurants}
        slug={selectedSlug}
        onSelectSlug={selectSlug}
        onAddBranch={isSuperAdmin ? () => setIsCreateRestaurantOpen(true) : null}
        showKiosk={hasModule('kiosk')}
        showKds={hasModule('kds')}
        showRescue={can('manage_settings') && adminTabsUI.show_ui_config_tab === false}
        onLogout={handleLogout}
        onPassword={isSuperAdmin ? null : () => { setIsNavOpen(false); setIsPasswordOpen(true); }}
        isOpen={isNavOpen}
        onClose={() => setIsNavOpen(false)}
      />

      <main className="ad-main">
      <header className="ad-top no-print">
        <button type="button" className="ad-icon ad-burger" data-new={newCount > 0 || undefined} onClick={() => setIsNavOpen(true)}
          aria-label="Открыть меню" aria-controls="admin-nav" aria-expanded={isNavOpen}>
          <Menu size={20} strokeWidth={1.5} />
        </button>
        <h1>{pageTitle}</h1>
        {isOffline && <span className="ad-tag bad" role="status">Нет связи, данные могут устареть</span>}
      </header>

      <div className="ad-body">
      {sessionStorage.getItem('admin_session_notice') && <div style={{ marginBottom: 16 }}><Banner>{sessionStorage.getItem('admin_session_notice')}</Banner></div>}
      {!menuData && (menuError
        ? <div className="ad-stack"><Banner>Не удалось загрузить заведение: {menuError}</Banner><div><Button onClick={loadMenu}>Повторить</Button></div></div>
        : <p style={{ color: 'var(--text-muted)' }}>Загрузка…</p>)}

      {menuData && <>
      {activeTab === 'dishes' && (
        <DishesPanel
          dishes={allDishes}
          categories={categories}
          filter={selectedCategoryFilter}
          onFilter={setSelectedCategoryFilter}
          canEdit={can('edit_dish')}
          canStop={can('toggle_stop_list')}
          showCategories={adminTabsUI.show_categories_tab !== false}
          onAdd={() => openDish(null)}
          onEdit={openDish}
          onDelete={handleDeleteDish}
          onToggleStop={handleToggleStopList}
          onOpenCategories={() => setActiveTab('categories')}
          onReorder={handleReorderDishes}
        />
      )}

      {activeTab === 'categories' && adminTabsUI.show_categories_tab !== false && (
        <CategoryManager
          restaurantId={restaurant?.id}
          categories={categories}
          onCategoriesChanged={loadMenu}
          onAddDishToCategory={(catId) => {
            openDish(null, catId);
          }}
          onViewDishesOfCategory={(catId) => {
            setSelectedCategoryFilter(String(catId));
            setActiveTab('dishes');
          }}
        />
      )}

      {activeTab === 'settings' && adminTabsUI.show_settings_tab !== false && (
        <RestaurantSettings
          restaurant={restaurant}
          onRestaurantUpdated={(updated) => {
            if (updated?.slug && updated.slug !== selectedSlug) {
              selectSlug(updated.slug);
            }
            loadMenu();
          }}
        />
      )}

      {activeTab === 'theme' && adminTabsUI.show_theme_tab !== false && (
        <ThemeCustomizer
          restaurantSlug={selectedSlug}
          initialTheme={restaurant?.theme}
          onSaved={loadMenu}
        />
      )}

      {activeTab === 'ui_config' && (
        <UIConfigManager
          restaurantSlug={selectedSlug}
          initialConfig={restaurant?.ui_config || restaurant?.theme?.ui_config}
          serviceChargePercent={restaurant?.service_charge_percent}
          onSaved={loadMenu}
        />
      )}

      {activeTab === 'preview' && (
        <LinksPanel restaurant={restaurant} slug={selectedSlug} showKiosk={hasModule('kiosk')} showKds={hasModule('kds')} />
      )}

      {activeTab === 'service_requests' && (
        <ServiceRequestsPanel
          requests={serviceRequests}
          currency={restaurant?.currency}
          canClear={can('manage_settings')}
          onRefresh={loadServiceRequests}
          onResolve={handleResolveServiceRequest}
          onResolveAll={handleCloseShift}
          onClear={handleClearAllRequests}
        />
      )}

      {activeTab === 'reservations' && adminTabsUI.show_reservations_tab !== false && (
        <ReservationManager restaurantSlug={selectedSlug} />
      )}

      {activeTab === 'staff' && adminTabsUI.show_staff_tab !== false && (
        <StaffManager restaurantSlug={selectedSlug} />
      )}

      {BACKOFFICE_TABS.filter((tab) => tab.id === activeTab && canOpenBackoffice(tab))
        .map(({ id, Component }) => (
          <Suspense key={`${id}-${selectedSlug}`} fallback={<p style={{ color: 'var(--text-muted)' }}>Загрузка…</p>}>
            <Component slug={selectedSlug} dishes={allDishes} currency={restaurant?.currency} restaurantName={restaurant?.name}
              onOpenTab={setActiveTab} availableTabs={AVAILABLE_TABS.map((t) => t.id)} isOwner={isSuperAdmin} can={can} ui={adminTabsUI} showLaunch={adminTabsUI.show_launch_steps !== false}
              showReports={can('manage_settings') && adminTabsUI.show_telegram_reports !== false} />
          </Suspense>
        ))}

      {activeTab === 'licenses' && isSuperAdmin && (
        <LicenseModuleManager restaurant={restaurant} onSaved={loadMenu} />
      )}

      </>}
      </div>
      </main>

      {isDishModalOpen && (
        <DishFormModal
          restaurantId={restaurant?.id}
          defaultCurrency={restaurant?.currency || 'TJS'}
          categories={categories}
          allDishes={allDishes}
          dishToEdit={editingDish}
          initialCategoryId={initialCategoryId}
          supportedLocales={restaurant?.supported_locales || ['ru', 'tj', 'en']}
          onClose={() => {
            setIsDishModalOpen(false);
            setEditingDish(null);
            setInitialCategoryId(null);
          }}
          onSaved={() => {
            setIsDishModalOpen(false);
            setEditingDish(null);
            setInitialCategoryId(null);
            loadMenu();
          }}
        />
      )}

      {isPasswordOpen && <PasswordModal onClose={() => setIsPasswordOpen(false)} />}

      {isCreateRestaurantOpen && (
        <CreateRestaurantModal
          existingRestaurants={restaurants}
          onClose={() => setIsCreateRestaurantOpen(false)}
          onCreated={(newRest) => {
            setIsCreateRestaurantOpen(false);
            loadRestaurants();
            if (newRest?.slug) {
              selectSlug(newRest.slug);
            }
          }}
        />
      )}
      <Toaster />
    </div>
    </ModuleProvider>
  );
};
