import { api } from './api';

/** Клиент операционного контура ресторана: /backoffice/{slug}/... */
export const backofficeService = (slug) => {
  const base = `/backoffice/${encodeURIComponent(slug)}`;
  const period = (from, to) => `date_from=${from}&date_to=${to}`;
  return {
    // Касса
    floor: () => api.get(`${base}/pos/floor`),
    orders: (status) => api.get(`${base}/pos/orders${status ? `?status=${status}` : ''}`),
    order: (id) => api.get(`${base}/pos/orders/${id}`),
    addItems: (data) => api.post(`${base}/pos/orders`, data),
    updateOrder: (id, data) => api.patch(`${base}/pos/orders/${id}`, data),
    pay: (id, data) => api.post(`${base}/pos/orders/${id}/pay`, data),
    discount: (id, data) => api.post(`${base}/pos/orders/${id}/discount`, data),
    cancelItem: (id, itemId, data) => api.post(`${base}/pos/orders/${id}/items/${itemId}/cancel`, data),
    cancelOrder: (id, data) => api.post(`${base}/pos/orders/${id}/cancel`, data),
    refund: (id, data) => api.post(`${base}/pos/orders/${id}/refund`, data),
    shifts: () => api.get(`${base}/pos/shifts`),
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
    paySupplier: (data) => api.post(`${base}/finance/supplier-payments`, data),
    transfer: (data) => api.post(`${base}/finance/transfers`, data),
    createAccount: (data) => api.post(`${base}/finance/accounts`, data),
    createCategory: (data) => api.post(`${base}/finance/categories`, data),
    createMethod: (data) => api.post(`${base}/finance/payment-methods`, data),
    // Аналитика
    dashboard: (from, to) => api.get(`${base}/analytics/dashboard?${period(from, to)}`),
    settings: () => api.get(`${base}/analytics/settings`),
    saveSettings: (data) => api.put(`${base}/analytics/settings`, data)
  };
};
