const cents = (value) => Math.round(Number(value || 0) * 100);

/** Делит сумму поровну. Лишние копейки достаются первым, поэтому части всегда сходятся с итогом. */
export const splitEqually = (total, people) => {
  const all = cents(total);
  const part = Math.floor(all / people);
  return Array.from({ length: people }, (_, i) => (part + (i < all - part * people ? 1 : 0)) / 100);
};

/**
 * Сколько стоят выбранные блюда вместе с их долей скидки, сбора, доставки и бонусов.
 * picked: { [item.id]: количество }. Чаевые не делим: их каждый решает сам.
 */
export const shareOfItems = (order, picked) => {
  if (!Number(order.subtotal)) return 0;
  const chosen = order.items.reduce((sum, i) => sum + (i.status === 'CANCELLED' ? 0 : (picked[i.id] || 0) * Number(i.unit_price)), 0);
  return Math.round((chosen / Number(order.subtotal)) * cents(Number(order.total) - Number(order.tip_amount))) / 100;
};
