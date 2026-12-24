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

/** Есть ли тикеты, которых не было. known = null — экран только открыли, звонить не о чем. */
export const hasNewTickets = (known, orders) => known !== null && orders.some((o) => !known.has(o.id));
