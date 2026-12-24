/** Цех блюда: из техкарты, а без неё — догадка по названию. */
export const itemDepartment = (item) => {
  if (item.station) return item.station;
  const name = (item.name || '').toLowerCase();
  const course = (item.course || '').toLowerCase();
  if (['вино', 'сок', 'чай', 'кофе', 'коктейль', 'вода', 'напиток'].some((w) => name.includes(w))) return 'BAR';
  if (course.includes('закуск') || ['салат', 'тартар', 'карпаччо', 'брускет', 'холод'].some((w) => name.includes(w))) return 'COLD';
  return 'HOT';
};

export const isDone = (item) => item.status === 'READY' || item.status === 'CANCELLED';

/** Доставка и самовывоз подписаны не номером стола */
export const ticketTitle = (order) => (order.is_table === false ? String(order.table_number) : `Стол № ${order.table_number}`);

export const dishId = (item) => Number(item.dish_id ?? item.id) || null;

/** Тикеты цеха. ticketIndex — место блюда в исходном тикете: после фильтра номер указывал бы на чужое. */
export const departmentTickets = (orders, department) => {
  if (department === 'ALL') return orders;
  const own = orders.map((order) => ({
    ...order,
    cart_items: (order.cart_items || []).map((item, index) => ({ ...item, ticketIndex: index })).filter((item) => itemDepartment(item) === department)
  })).filter((order) => order.cart_items.length > 0);
  // Готовое цехом уходит в конец ленты: впереди только работа
  return [...own.filter((o) => !o.cart_items.every(isDone)), ...own.filter((o) => o.cart_items.every(isDone))];
};

/** Сколько всего порций каждого блюда ждут кухню: повар готовит их одной закладкой. */
export const cookingSummary = (orders) => {
  const totals = new Map();
  orders.forEach((order) => (order.cart_items || []).filter((i) => !isDone(i)).forEach((item) => {
    const options = (item.chosen_options || []).map((o) => (typeof o === 'string' ? o : o.name)).filter(Boolean).sort();
    const key = [item.name, ...options].join(' + ');
    totals.set(key, (totals.get(key) || 0) + (Number(item.quantity) || 1));
  }));
  return [...totals].map(([name, quantity]) => ({ name, quantity })).sort((a, b) => b.quantity - a.quantity || a.name.localeCompare(b.name, 'ru'));
};

const courseNumber = (item) => Number(/Курс\s*(\d+)/i.exec(item.course || '')?.[1]) || null;
const MIN_WAIT = 2; // меньше двух минут ждать незачем

/**
 * Темп стола: сколько блюд готово, кого ждём и когда начинать каждое, чтобы стол получил всё вместе.
 * minutes — сколько готовится блюдо по техкарте. Без этого числа совета нет: догадка хуже молчания.
 */
export const tablePace = (orders, order, minutes = {}, elapsed = 0) => {
  const table = order.is_table === false ? [order] : orders.filter((o) => o.is_table !== false && o.table_number === order.table_number);
  const lines = table.flatMap((o) => (o.cart_items || []).filter((i) => i.status !== 'CANCELLED'));
  const left = lines.filter((i) => !isDone(i));
  const waiting = new Map();
  left.forEach((i) => waiting.set(itemDepartment(i), (waiting.get(itemDepartment(i)) || 0) + 1));
  const first = left.filter(courseNumber).sort((a, b) => courseNumber(a) - courseNumber(b))[0];
  const own = (order.cart_items || []).filter((i) => i.status !== 'CANCELLED');
  const cook = (item) => Number(minutes[dishId(item)]) || null;
  const hint = (item) => {
    if (isDone(item)) return null;
    if (first && courseNumber(item) > courseNumber(first)) return { after: first.course };
    if (!cook(item)) return null;
    const together = own.filter((i) => !isDone(i) && (i.course || '') === (item.course || ''));
    const later = Math.max(...together.map((i) => cook(i) || 0)) - cook(item);
    // Следующий курс начинают не от заказа, а когда повар решит: подсказываем только разницу
    if (own.some((i) => courseNumber(i) && courseNumber(i) < courseNumber(item))) return later >= MIN_WAIT ? { later } : null;
    const wait = Math.round(later - elapsed);
    return wait >= MIN_WAIT ? { wait } : null;
  };
  return { total: lines.length, ready: lines.length - left.length, waiting: [...waiting].sort((a, b) => b[1] - a[1]), hint };
};

/** Есть ли тикеты, которых не было. known = null — экран только открыли, звонить не о чем. */
export const hasNewTickets = (known, orders) => known !== null && orders.some((o) => !known.has(o.id));
