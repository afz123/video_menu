import { newKey } from '../../services/sendKey';

/** У каждой строки корзины свой номер: по нему сервер узнаёт, что блюдо уже ушло с заказом стола. */
export const withUids = (cart) => (cart.every((i) => i.uid) ? cart : cart.map((i) => (i.uid ? i : { ...i, uid: newKey() })));

export const orderLine = (item, name) => ({
  uid: item.uid,
  dish_id: item.dish.id,
  name,
  quantity: item.quantity || 1,
  price: Number(item.totalPrice) || 0,
  course: item.course || 'По готовности кухни',
  comment: item.comment || '',
  chosen_options: item.chosenOptions || []
});

/**
 * Убирает из корзины то, что уже отправлено. Если гость успел добавить порций, лишние остаются новой строкой.
 * byTable — блюда, которые заказал за него сосед: о них гостю нужно сказать.
 */
export const applySent = (cart, sent) => {
  const byTable = [];
  const items = cart.flatMap((item) => {
    const gone = sent[item.uid];
    if (!gone) return [item];
    if (!gone.by_me) byTable.push(item.dish.name);
    const left = (item.quantity || 1) - gone.quantity;
    return left > 0 ? [{ ...item, quantity: left, uid: newKey() }] : [];
  });
  return { items, byTable };
};
