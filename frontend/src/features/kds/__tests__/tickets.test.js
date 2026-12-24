import { describe, expect, it } from 'vitest';
import { cookingSummary, departmentTickets, hasNewTickets, ticketTitle } from '../tickets';

const orders = [
  { id: 1, table_number: '3', cart_items: [{ name: 'Плов', station: 'HOT', quantity: 2, status: 'READY' }, { name: 'Чай', station: 'BAR' }] },
  { id: 2, table_number: 'Доставка 5', is_table: false, cart_items: [{ name: 'Чай', station: 'BAR', status: 'CANCELLED' }, { name: 'Плов', station: 'HOT', quantity: 3 }, { name: 'Плов', station: 'HOT', chosen_options: [{ name: 'Острый' }] }] }
];

describe('тикеты кухни', () => {
  it('сохраняет место блюда в тикете и ставит готовое цехом в конец', () => {
    const hot = departmentTickets(orders, 'HOT');
    expect(hot.map((o) => o.id)).toEqual([2, 1]);
    expect(hot[0].cart_items.map((i) => i.ticketIndex)).toEqual([1, 2]);
    expect(departmentTickets(orders, 'ALL')).toBe(orders);
  });
  it('складывает одинаковые блюда, опции считает отдельно', () => {
    expect(cookingSummary(orders)).toEqual([{ name: 'Плов', quantity: 3 }, { name: 'Плов + Острый', quantity: 1 }, { name: 'Чай', quantity: 1 }]);
  });
  it('звонит о первом заказе и о заказе вместо отданного', () => {
    expect(hasNewTickets(null, orders)).toBe(false);
    expect(hasNewTickets(new Set(), orders)).toBe(true);
    expect(hasNewTickets(new Set([1, 7]), orders)).toBe(true);
    expect(hasNewTickets(new Set([1, 2]), orders)).toBe(false);
  });
  it('доставку не называет столом', () => {
    expect(orders.map(ticketTitle)).toEqual(['Стол № 3', 'Доставка 5']);
  });
});
