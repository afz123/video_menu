export const TEXT = {
  HALL: { ru: 'В зале', en: 'At the table', tj: 'Дар толор' },
  DELIVERY: { ru: 'Доставка', en: 'Delivery', tj: 'Расонидан' },
  PICKUP: { ru: 'Самовывоз', en: 'Pickup', tj: 'Худам мегирам' },
  guest_name: { ru: 'Имя', en: 'Name', tj: 'Ном' },
  guest_phone: { ru: 'Телефон', en: 'Phone', tj: 'Телефон' },
  address: { ru: 'Адрес', en: 'Address', tj: 'Суроға' },
  due_time: { ru: 'Ко времени, если не сейчас', en: 'Time, if not now', tj: 'Вақт, агар ҳозир не' },
  comment: { ru: 'Комментарий', en: 'Comment', tj: 'Эзоҳ' },
  dishes: { ru: 'Блюда', en: 'Dishes', tj: 'Хӯрокҳо' },
  fee: { ru: 'Доставка', en: 'Delivery fee', tj: 'Нархи расонидан' },
  total: { ru: 'Итого', en: 'Total', tj: 'Ҳамагӣ' },
  minimum: { ru: 'Минимальная сумма доставки', en: 'Minimum delivery order', tj: 'Маблағи камтарини расонидан' },
  fill: { ru: 'Заполните поле', en: 'Please fill in', tj: 'Пур кунед' },
  send: { ru: 'Оформить заказ', en: 'Place order', tj: 'Фармоиш додан' },
  sending: { ru: 'Отправляем…', en: 'Sending…', tj: 'Фиристода мешавад…' },
  confirm: { ru: 'Ресторан проверит заказ и подтвердит его.', en: 'The restaurant will review and confirm your order.', tj: 'Тарабхона фармоишро месанҷад ва тасдиқ мекунад.' },
  hide: { ru: 'Скрыть', en: 'Hide', tj: 'Пинҳон кардан' }
};

const STATUS = {
  NEW: { ru: 'Ждём подтверждения ресторана', en: 'Waiting for confirmation', tj: 'Интизори тасдиқ' },
  CONFIRMED: { ru: 'Готовим', en: 'Cooking', tj: 'Тайёр мешавад' },
  READY_DELIVERY: { ru: 'Готов, передаём курьеру', en: 'Ready, handing to the courier', tj: 'Тайёр, ба курер медиҳем' },
  READY_PICKUP: { ru: 'Готов, можно забирать', en: 'Ready for pickup', tj: 'Тайёр, гирифтан мумкин' },
  ON_WAY: { ru: 'Курьер в пути', en: 'On the way', tj: 'Курер дар роҳ аст' },
  DONE: { ru: 'Заказ вручён', en: 'Delivered', tj: 'Фармоиш супорида шуд' },
  CANCELLED: { ru: 'Заказ отменён', en: 'Cancelled', tj: 'Фармоиш бекор шуд' }
};

export const deliveryStatusText = (order) => STATUS[order.status === 'CONFIRMED' && order.kitchen_ready ? `READY_${order.kind}` : order.status] || STATUS.NEW;

/** Предварительный расчёт для гостя. Окончательную сумму считает сервер. */
export const deliveryTotals = (cartItems, config, kind) => {
  const items = cartItems.reduce((sum, i) => sum + (Number(i.totalPrice) || 0) * (i.quantity || 1), 0);
  if (kind !== 'DELIVERY') return { items, fee: 0, total: items, short: 0 };
  const freeFrom = config?.delivery_free_from;
  const free = freeFrom !== null && freeFrom !== undefined && items >= Number(freeFrom);
  const fee = free ? 0 : Number(config?.delivery_fee) || 0;
  return { items, fee, total: items + fee, short: Math.max(0, (Number(config?.delivery_min_total) || 0) - items) };
};

export const missingField = (form, kind) => {
  if (!form.guest_name.trim()) return 'guest_name';
  if (form.guest_phone.replace(/\D/g, '').length < 7) return 'guest_phone';
  return kind === 'DELIVERY' && !form.address.trim() ? 'address' : null;
};

/** Опции с группой: «Двойной» может быть и у соуса, и у сыра, а цены у них разные. */
export const deliveryOptions = (chosen) => (chosen || [])
  .map((o) => (typeof o === 'string' ? { name: o } : { name: o.name || o.optionName, group: o.group || o.modifierName || null }))
  .filter((o) => typeof o.name === 'string' && o.name);
