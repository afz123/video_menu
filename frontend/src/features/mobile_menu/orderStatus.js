export const ORDER_STEPS = ['Отправлен', 'Готовится', 'Готов', 'Подан'];

/** Шаг трекера по статусу сервера; -1 — заказ отменён. */
export const orderStep = (status) => {
  switch (status) {
    case 'COOKING': return 1;
    case 'READY': return 2;
    case 'COMPLETED': return 3;
    case 'CANCELLED': return -1;
    default: return 0;
  }
};

/** Цена рекомендации: из поля или из текста «(120 TJS)». null — цены нет, добавлять в заказ нельзя. */
export const pairingPrice = (pairing) => {
  const own = Number(pairing?.price) || 0;
  if (own > 0) return own;
  const match = typeof pairing?.text === 'string' ? pairing.text.match(/\((\d+(?:[.,]\d+)?)\s*[A-Za-zА-Яа-я]*\)/) : null;
  return match ? Number(match[1].replace(',', '.')) : null;
};
