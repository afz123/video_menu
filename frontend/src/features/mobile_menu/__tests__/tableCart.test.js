import { describe, expect, it } from 'vitest';
import { applySent, orderLine, withUids } from '../tableCart';

const soup = { uid: 'line-soup', dish: { id: 1, name: 'Суп' }, quantity: 3, totalPrice: 40 };
const tea = { uid: 'line-tea1', dish: { id: 2, name: 'Чай' }, quantity: 1, totalPrice: 10 };

describe('общая корзина стола', () => {
  it('номер строки постоянен', () => {
    const cart = [soup, tea];
    expect(withUids(cart)).toBe(cart);
    const fresh = withUids([soup, { dish: { id: 3 } }]);
    expect(fresh[0]).toBe(soup);
    expect(fresh[1].uid.length).toBeGreaterThanOrEqual(8);
  });
  it('отправленное соседом уходит, добавленные порции остаются новой строкой', () => {
    const { items, byTable } = applySent([soup, tea], { 'line-soup': { quantity: 2, by_me: false }, 'line-tea1': { quantity: 1, by_me: false } });
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ dish: soup.dish, quantity: 1 });
    expect(items[0].uid).not.toBe('line-soup');
    expect(byTable).toEqual(['Суп', 'Чай']);
  });
  it('о своём заказе не сообщает', () => {
    expect(applySent([tea], { 'line-tea1': { quantity: 1, by_me: true } })).toEqual({ items: [], byTable: [] });
  });
  it('строка для сервера', () => {
    expect(orderLine(tea, 'Чай')).toEqual({ uid: 'line-tea1', dish_id: 2, name: 'Чай', quantity: 1, price: 10, course: 'По готовности кухни', comment: '', chosen_options: [] });
  });
});
