import { api } from './api';

/** Клиент операционного контура ресторана: /backoffice/{slug}/... */
export const backofficeService = (slug) => {
  const base = `/backoffice/${encodeURIComponent(slug)}`;
  const period = (from, to) => `date_from=${from}&date_to=${to}`;
  return {
    // Обзор
    overview: (from, to) => api.get(`${base}/overview?${period(from, to)}`),
    branches: (from, to) => api.get(`${base}/overview/branches?${period(from, to)}`),
    // Персонал
    team: () => api.get(`${base}/team/members`),
    saveMember: (id, data) => (id ? api.put(`${base}/team/members/${id}`, data) : api.post(`${base}/team/members`, data)),
    shifts: (from, to) => api.get(`${base}/team/shifts?${period(from, to)}`),
    saveShift: (data) => api.put(`${base}/team/shifts`, data),
    clock: (data) => api.post(`${base}/team/shifts/clock`, data),
    payroll: (from, to) => api.get(`${base}/team/payroll?${period(from, to)}`),
    addPayrollEntry: (data) => api.post(`${base}/team/entries`, data),
    deletePayrollEntry: (id) => api.delete(`${base}/team/entries/${id}`),
    myWork: (from, to) => api.get(`${base}/team/me?${period(from, to)}`),
    myClock: (action) => api.post(`${base}/team/me/clock`, { action }),
    // Гости и бонусы
    guests: (query) => api.get(`${base}/guests?query=${encodeURIComponent(query || '')}`),
    guest: (id) => api.get(`${base}/guests/${id}`),
    saveGuest: (id, data) => (id ? api.put(`${base}/guests/${id}`, data) : api.post(`${base}/guests`, data)),
    adjustBonus: (id, data) => api.post(`${base}/guests/${id}/adjust`, data),
    bonusRules: () => api.get(`${base}/guests/rules`),
    saveBonusRules: (data) => api.put(`${base}/guests/rules`, data),
    linkGuest: (orderId, data) => api.post(`${base}/pos/orders/${orderId}/guest`, data),
    spendBonus: (orderId, amount) => api.post(`${base}/pos/orders/${orderId}/bonus`, { amount }),
    // Доставка
    deliveries: (history) => api.get(`${base}/delivery/orders?history=${Boolean(history)}`),
    createDelivery: (data) => api.post(`${base}/delivery/orders`, data),
    deliveryAction: (id, data) => api.post(`${base}/delivery/orders/${id}/action`, data),
    deliveryRules: () => api.get(`${base}/delivery/rules`),
    saveDeliveryRules: (data) => api.put(`${base}/delivery/rules`, data),
    // Касса
    floor: () => api.get(`${base}/pos/floor`),
    orders: ({ search = '', from, to } = {}) => api.get(`${base}/pos/orders?search=${encodeURIComponent(search)}${from ? `&date_from=${from}` : ''}${to ? `&date_to=${to}` : ''}`),
    assignTables: (tables, waiter) => api.put(`${base}/pos/tables/waiter`, { tables, waiter }),
    order: (id) => api.get(`${base}/pos/orders/${id}`),
    addItems: (data) => api.post(`${base}/pos/orders`, data),
    updateOrder: (id, data) => api.patch(`${base}/pos/orders/${id}`, data),
    pay: (id, data) => api.post(`${base}/pos/orders/${id}/pay`, data),
    discount: (id, data) => api.post(`${base}/pos/orders/${id}/discount`, data),
    cancelItem: (id, itemId, data) => api.post(`${base}/pos/orders/${id}/items/${itemId}/cancel`, data),
    cancelOrder: (id, data) => api.post(`${base}/pos/orders/${id}/cancel`, data),
    refund: (id, data) => api.post(`${base}/pos/orders/${id}/refund`, data),
    cashShifts: () => api.get(`${base}/pos/shifts`),
    openShift: (data) => api.post(`${base}/pos/shifts/open`, data),
    closeShift: (data) => api.post(`${base}/pos/shifts/close`, data),
    cashMove: (data) => api.post(`${base}/pos/shifts/cash-move`, data),
    cashCategories: () => api.get(`${base}/pos/cash-categories`),
    // Закупки
    suppliers: () => api.get(`${base}/suppliers`),
    saveSupplier: (id, data) => (id ? api.put(`${base}/suppliers/${id}`, data) : api.post(`${base}/suppliers`, data)),
    purchasePlan: () => api.get(`${base}/purchase-plan`),
    purchases: () => api.get(`${base}/purchase-orders`),
    createPurchase: (data) => api.post(`${base}/purchase-orders`, data),
    purchaseAction: (id, action) => api.post(`${base}/purchase-orders/${id}/${action}`, {}),
    supplierControl: () => api.get(`${base}/supplier-control`),
    supplierPrices: () => api.get(`${base}/supplier-prices`),
    supplierCard: (id) => api.get(`${base}/suppliers/${id}/card`),
    readPriceList: (id, text) => api.post(`${base}/suppliers/${id}/price-list`, { text }),
    savePrices: (id, rows) => api.put(`${base}/suppliers/${id}/prices`, { rows }),
    deletePrice: (id) => api.delete(`${base}/supplier-prices/${id}`),
    createClaim: (id, data) => api.post(`${base}/suppliers/${id}/claims`, data),
    claimAction: (id, data) => api.post(`${base}/supplier-claims/${id}`, data),
    createSupplierNote: (id, data) => api.post(`${base}/suppliers/${id}/notes`, data),
    toggleSupplierNote: (id) => api.post(`${base}/supplier-notes/${id}/done`, {}),
    // Отчёты в Telegram
    reportSettings: () => api.get(`${base}/reports/settings`),
    saveReportSettings: (data) => api.put(`${base}/reports/settings`, data),
    sendReport: (target) => api.post(`${base}/reports/send`, { target }),
    previewReport: (target) => api.get(`${base}/reports/preview?target=${target}`),
    // Склад
    ingredients: () => api.get(`${base}/ingredients`),
    saveIngredient: (id, data) => (id ? api.put(`${base}/ingredients/${id}`, data) : api.post(`${base}/ingredients`, data)),
    saveSemiRecipe: (id, lines) => api.put(`${base}/ingredients/${id}/recipe`, { lines }),
    movements: (id) => api.get(`${base}/ingredients/${id}/movements`),
    warehouses: () => api.get(`${base}/warehouses`),
    createWarehouse: (data) => api.post(`${base}/warehouses`, data),
    documents: () => api.get(`${base}/documents`),
    createDocument: (data) => api.post(`${base}/documents`, data),
    documentAction: (id, action) => api.post(`${base}/documents/${id}/${action}`, {}),
    // Техкарты
    recipes: () => api.get(`${base}/recipes`),
    recipe: (dishId) => api.get(`${base}/recipes/${dishId}`),
    saveRecipe: (dishId, data) => api.put(`${base}/recipes/${dishId}`, data),
    // Финансы
    finance: (from, to) => api.get(`${base}/finance/overview?${period(from, to)}`),
    transactions: (from, to) => api.get(`${base}/finance/transactions?${period(from, to)}`),
    addTransaction: (data) => api.post(`${base}/finance/transactions`, data),
    reverseTransaction: (id, reason) => api.post(`${base}/finance/transactions/${id}/reverse`, { reason }),
    paySupplier: (data) => api.post(`${base}/finance/supplier-payments`, data),
    transfer: (data) => api.post(`${base}/finance/transfers`, data),
    createAccount: (data) => api.post(`${base}/finance/accounts`, data),
    createCategory: (data) => api.post(`${base}/finance/categories`, data),
    updateMethod: (id, data) => api.put(`${base}/finance/payment-methods/${id}`, data),
    createMethod: (data) => api.post(`${base}/finance/payment-methods`, data),
    audit: ({ from, to, action, search, before }) => api.get(`${base}/audit?${period(from, to)}&action=${action}&search=${encodeURIComponent(search)}${before ? `&before_id=${before}` : ''}`),
    // Аналитика
    dashboard: (from, to) => api.get(`${base}/analytics/dashboard?${period(from, to)}`),
    settings: () => api.get(`${base}/analytics/settings`),
    saveSettings: (data) => api.put(`${base}/analytics/settings`, data)
  };
};
