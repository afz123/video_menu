/** Правила меню гостя без разметки: часы разделов, поиск, свежие цены в корзине, чей стол. */

/** Местное время ресторана «ЧЧ:ММ». Меню бывает из кеша, поэтому считаем от сдвига, а не от присланного времени. */
export const venueTime = (offsetMinutes, now = new Date()) => {
  if (!Number.isFinite(offsetMinutes)) return `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  return new Date(now.getTime() + offsetMinutes * 60000).toISOString().slice(11, 16);
};

/** Подают ли раздел сейчас. Конец раньше начала — до утра. То же правило, что на сервере (orders.in_hours). */
export const isServedNow = (category, time) => {
  const start = category?.schedule_start;
  const end = category?.schedule_end;
  if (!start || !end || start === end) return true;
  return start < end ? time >= start && time <= end : time >= start || time <= end;
};

const texts = (value) => {
  if (!value) return [];
  if (typeof value === 'string') return [value];
  return Object.values(value).flatMap((v) => (typeof v === 'string' ? [v] : texts(v)));
};
const plain = (value) => value.toLowerCase().replace(/ё/g, 'е').trim();

export const hasBadge = (dish, badge) => badge === 'ALL' || (dish.badges || []).some((b) => typeof b === 'string' && plain(b).includes(plain(badge)));

export const allergensOf = (categories) => [...new Set(categories.flatMap((c) => (c.dishes || []).flatMap((d) => d.allergens || [])))]
  .filter((a) => typeof a === 'string' && a.trim()).sort((a, b) => a.localeCompare(b));

/** Поиск по всему меню на любом языке: каждое слово запроса есть в названии, описании или разделе. */
export const searchDishes = (categories, query, without = []) => {
  const words = plain(query).split(/\s+/).filter(Boolean);
  return categories.flatMap((category) => (category.dishes || [])
    .filter((dish) => !(dish.allergens || []).some((a) => without.includes(a)))
    .filter((dish) => {
      const hay = plain([...texts(dish.name), ...texts(dish.description), ...texts(category.name)].join(' '));
      return words.every((word) => hay.includes(word));
    })
    .map((dish) => ({ dish, category })));
};

const optionPrice = (dish, chosen) => {
  const name = chosen.name || chosen.optionName;
  const group = chosen.group || chosen.modifierName;
  const groups = (dish.modifiers || []).filter((g) => !group || g.name === group);
  const found = groups.flatMap((g) => g.options || []).find((o) => o.name === name);
  return found ? Number(found.price) || 0 : null;
};

/**
 * Корзина лежит в телефоне до следующего визита, а меню меняется. Возвращает корзину по сегодняшнему меню
 * и названия блюд, которые убраны или подорожали: гость узнаёт об этом до отправки, а не из счёта.
 */
export const refreshCart = (cart, categories) => {
  const menu = new Map(categories.flatMap((c) => (c.dishes || []).map((d) => [String(d.id), d])));
  const removed = [];
  const repriced = [];
  const items = cart.flatMap((item) => {
    if (!item?.dish) return [];
    if (String(item.dish.id).startsWith('pairing_')) return [item];
    const dish = menu.get(String(item.dish.id));
    const extras = dish ? (item.chosenOptions || []).map((o) => optionPrice(dish, o)) : [];
    if (!dish || dish.is_available === false || extras.includes(null)) {
      removed.push(item.dish.name);
      return [];
    }
    const totalPrice = Number(dish.price) + extras.reduce((a, b) => a + b, 0);
    if (Math.abs(totalPrice - Number(item.totalPrice)) > 0.004) repriced.push(dish.name);
    return [{ ...item, dish, totalPrice }];
  });
  return { items, removed, repriced };
};

/** Подпись QR годится только для своего стола: с другим номером сервер отклонит заказ. */
export const tokenForTable = (table, tableNumber, signature) => (signature && table.trim() === String(tableNumber).trim() ? signature : undefined);

/**
 * Что гость может сделать с номером стола: locked — показать, input — ввести, scan — только отсканировать QR.
 */
export const tableMode = ({ tableNumber, signature, tableCheck, editing }) => {
  if (tableCheck === 'signed') return signature && tableNumber ? 'locked' : 'scan';
  return tableNumber && !editing ? 'locked' : 'input';
};

const CALL_KIND = { waiter: 'waiter', sommelier: 'sommelier', hookah: 'hookah', admin: 'admin' };

/** Кнопки вызова: свои кнопки ресторана остаются, стандартные — только из включённых видов вызова. */
export const allowedCalls = (buttons, enabled) => buttons.filter((b) => !CALL_KIND[b.id] || !Array.isArray(enabled) || enabled.includes(CALL_KIND[b.id]));
