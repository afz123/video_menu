import { api } from './api';

const CACHE_PREFIX = 'luxury_menu_cache_';

/** Удаляет сохранённые копии меню всех заведений из localStorage этого браузера. */
export const clearMenuCache = () => {
  if (typeof window === 'undefined') return;
  try {
    Object.keys(localStorage)
      .filter((key) => key.startsWith(CACHE_PREFIX))
      .forEach((key) => localStorage.removeItem(key));
  } catch (_) {}
};

// Сохранение настроек ресторана: после успешного ответа старая копия меню больше не нужна
const saveSettings = async (path, data) => {
  const result = await api.put(path, data);
  clearMenuCache();
  return result;
};

export const menuService = {
  // Restaurants
  getRestaurants: () => api.get('/restaurants'),
  getRestaurant: (slug) => api.get(`/restaurants/${slug}`),
  createRestaurant: (data) => api.post('/restaurants', data),
  updateRestaurant: (slug, data) => saveSettings(`/restaurants/${slug}`, data),
  cloneMenu: (targetSlug, sourceSlug) => api.post(`/restaurants/${targetSlug}/clone-menu-from/${sourceSlug}`),
  
  getCachedMenu: (slug, includeUnavailable = false) => {
    if (typeof window === 'undefined') return null;
    const cacheKey = `${CACHE_PREFIX}${slug}_${includeUnavailable}`;
    try {
      const cached = localStorage.getItem(cacheKey);
      return cached ? JSON.parse(cached) : null;
    } catch (_) {
      return null;
    }
  },

  // Resilient Full Menu with Stale-While-Revalidate strategy
  getFullMenu: async (slug, includeUnavailable = false) => {
    const cacheKey = `${CACHE_PREFIX}${slug}_${includeUnavailable}`;
    try {
      const data = await api.get(`/restaurants/${slug}/full-menu?include_unavailable=${includeUnavailable}`);
      if (typeof window !== 'undefined' && data) {
        try {
          localStorage.setItem(cacheKey, JSON.stringify(data));
        } catch (_) {}
      }
      return data;
    } catch (err) {
      if (typeof window !== 'undefined') {
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
          try {
            const parsed = JSON.parse(cached);
            parsed._isOffline = true;
            return parsed;
          } catch (_) {}
        }
      }
      throw err;
    }
  },

  updateTheme: (slug, themeConfig) => 
    saveSettings(`/restaurants/${slug}/theme`, themeConfig),

  updateUIConfig: (slug, uiConfig) =>
    saveSettings(`/restaurants/${slug}/ui-config`, uiConfig),

  // Categories
  getCategories: (restaurantId) => 
    api.get(`/categories?restaurant_id=${restaurantId}`),
  createCategory: (data) => 
    api.post('/categories', data),
  updateCategory: (id, data) => 
    api.put(`/categories/${id}`, data),
  deleteCategory: (id) => 
    api.delete(`/categories/${id}`),
  reorderDishes: (items) => api.post('/dishes/reorder', items),
  reorderCategories: (items) => 
    api.post('/categories/reorder', items),

  // Dishes
  getDishes: (restaurantId, categoryId) => {
    let url = `/dishes?restaurant_id=${restaurantId}`;
    if (categoryId) url += `&category_id=${categoryId}`;
    return api.get(url);
  },
  createDish: (data) => api.post('/dishes', data),
  updateDish: (id, data) => api.put(`/dishes/${id}`, data),
  deleteDish: (id) => api.delete(`/dishes/${id}`),
  toggleStopList: (id) => api.patch(`/dishes/${id}/toggle-stop-list`),
  reorderDishes: (items) => api.post('/dishes/reorder', items),

  // Video Upload
  uploadVideo: (file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post('/dishes/upload-video', formData);
  },
  getMediaStatus: (mediaId) => api.get(`/media/${mediaId}`),

  // Kiosk
  getKioskConfig: (slug) => api.get(`/kiosk/${slug}/config`),

  // Kitchen Display System (KDS)
  getKDSOrders: (slug, status) =>
    api.get(`/restaurants/${slug}/kds/orders${status ? `?status=${status}` : ''}`),
  updateKDSOrderStatus: (slug, reqId, status, chefName = null) =>
    api.patch(`/restaurants/${slug}/kds/orders/${reqId}/status`, { status, chef_name: chefName }),
  updateKDSItemStatus: (slug, reqId, itemIndex, status) =>
    api.patch(`/restaurants/${slug}/kds/orders/${reqId}/items/${itemIndex}`, { status }),

  getKitchenBoard: (slug) => api.get(`/restaurants/${slug}/kds/board`),
  getKitchenRecipe: (slug, dishId) => api.get(`/restaurants/${slug}/kds/recipes/${dishId}`),

  // Доставка и самовывоз гостя
  getDeliveryConfig: (slug) => api.get(`/delivery/${slug}/config`),
  createDeliveryOrder: (slug, data) => api.post(`/delivery/${slug}/orders`, data),
  getDeliveryStatus: (token) => api.get(`/delivery/orders/${encodeURIComponent(token)}`),

  // Счётчик посещений для отчётов. Сбой счётчика не должен мешать гостю
  countUsage: (slug, event) => api.post(`/restaurants/${slug}/usage`, { event }).catch(() => null),

  // Smart Table Service (Waiters, Bills, Guest Orders)
  createServiceRequest: (slug, data) => 
    api.post(`/restaurants/${slug}/service-requests`, data),
  getGuestOrders: (slug, sessionId) =>
    api.get(`/restaurants/${slug}/guest-orders?guest_session_id=${encodeURIComponent(sessionId)}`),
  getTableBill: (slug, { table, token = '', sessionId = '' }) =>
    api.get(`/guest/${slug}/table-bill?${new URLSearchParams({ table, token, guest_session_id: sessionId })}`),
  syncTableCart: (slug, data) => api.put(`/guest/${slug}/table-cart`, data),
  rateVisit: (slug, data) => api.post(`/guest/${slug}/feedback`, data),
  findBooking: (slug, data) => api.post(`/guest/${slug}/booking`, data),
  cancelBooking: (slug, data) => api.post(`/guest/${slug}/booking/cancel`, data),
  getServiceRequests: (slug, status) => 
    api.get(`/restaurants/${slug}/service-requests${status ? `?status=${status}` : ''}`),
  updateServiceRequestStatus: (slug, reqId, status) => 
    api.patch(`/restaurants/${slug}/service-requests/${reqId}/status`, { status }),
  closeServiceShift: (slug) =>
    api.post(`/restaurants/${slug}/service-requests/close-shift`),
  clearServiceRequests: (slug, scope = 'all') =>
    api.delete(`/restaurants/${slug}/service-requests/clear-all?scope=${scope}`),
  getTelegramSettings: (slug) => api.get(`/restaurants/${slug}/telegram-settings`),
  testTelegram: (slug) => api.post(`/restaurants/${slug}/test-telegram`),
  getTableSignature: (slug, table) => 
    api.get(`/restaurants/${slug}/table-signature?table=${encodeURIComponent(table)}`),
  getTableSignatures: (slug, count = 50, tables = '') => 
    api.get(`/restaurants/${slug}/table-signatures?count=${count}${tables ? `&tables=${encodeURIComponent(tables)}` : ''}`),
  getEngineConfig: (slug) => 
    api.get(`/restaurants/${slug}/engine-config`),

  // Translation Service
  translateTexts: (data) => api.post('/translate', data),

  // Table Reservations Engine
  getReservationSlots: (slug, date, guests = 2, zoneId = null) => {
    let url = `/reservations/slots?restaurant_slug=${encodeURIComponent(slug)}&date=${encodeURIComponent(date)}&guests=${guests}`;
    if (zoneId) url += `&zone_id=${zoneId}`;
    return api.get(url);
  },
  getReservationZones: (slug) =>
    api.get(`/reservations/zones?restaurant_slug=${encodeURIComponent(slug)}`),
  createReservation: (data) =>
    api.post('/reservations', data),
  getAdminReservations: (slug, date = null, status = null, dateFrom = null) => {
    let url = `/reservations/admin/list?restaurant_slug=${encodeURIComponent(slug)}`;
    if (date) url += `&date=${encodeURIComponent(date)}`;
    if (dateFrom) url += `&date_from=${encodeURIComponent(dateFrom)}`;
    if (status && status !== 'ALL') url += `&status=${encodeURIComponent(status)}`;
    return api.get(url);
  },
  createHostBooking: (slug, data) => api.post(`/reservations/admin?restaurant_slug=${encodeURIComponent(slug)}`, data),
  // Передаём только то, что меняется: лишний table_id: null снял бы бронь со стола
  updateReservation: (reservationId, changes) => api.patch(`/reservations/${reservationId}/status`, changes),
  getAdminZones: (slug) => api.get(`/reservations/admin/zones?restaurant_slug=${encodeURIComponent(slug)}`),

  // Table & Zone Floor Management
  createZone: (slug, data) => api.post('/reservations/admin/zones', { restaurant_slug: slug, ...data }),
  updateZone: (zoneId, data) => api.put(`/reservations/admin/zones/${zoneId}`, data),
  deleteZone: (zoneId) => api.delete(`/reservations/admin/zones/${zoneId}`),
  createTable: (slug, data) => api.post('/reservations/admin/tables', { restaurant_slug: slug, ...data }),
  updateTable: (tableId, data) => api.put(`/reservations/admin/tables/${tableId}`, data),
  deleteTable: (tableId) => api.delete(`/reservations/admin/tables/${tableId}`),


  // Admin Auth & Staff Management
  loginAdmin: (password, slug = 'asr-royale', username = undefined) =>
    api.post('/auth/login', { password, slug, username }),
  getStaffMembers: (slug) => api.get(`/auth/staff?restaurant_slug=${encodeURIComponent(slug)}`),
  createStaffMember: (data) => api.post('/auth/staff', data),
  updateStaffMember: (id, data) => api.put(`/auth/staff/${id}`, data),
  deleteStaffMember: (id) => api.delete(`/auth/staff/${id}`),
  verifyAdminToken: (token) => api.post('/auth/verify', { token }),
  changeAdminPassword: (data) => api.post('/auth/change-password', data),
  logoutAdmin: (token) => api.post('/auth/logout', { token })
};

