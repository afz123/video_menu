import { describe, expect, it } from 'vitest';
import { shareOfItems, splitEqually } from '../split';

describe('деление счёта', () => {
  it('части сходятся с итогом до копейки', () => {
    expect(splitEqually(100, 3)).toEqual([33.34, 33.33, 33.33]);
    expect(splitEqually(0.05, 2)).toEqual([0.03, 0.02]);
    for (const people of [2, 5, 7]) {
      expect(splitEqually(1234.56, people).reduce((s, v) => s + Math.round(v * 100), 0)).toBe(123456);
    }
  });
  it('доля блюда включает скидку и сбор, но не чаевые', () => {
    const order = { subtotal: 200, total: 228, tip_amount: 30, items: [
      { id: 1, unit_price: 50, quantity: 2, status: 'SERVED' }, { id: 2, unit_price: 100, quantity: 1, status: 'SERVED' },
      { id: 3, unit_price: 90, quantity: 1, status: 'CANCELLED' }] };
    expect(shareOfItems(order, { 1: 1 })).toBe(49.5);
    expect(shareOfItems(order, { 1: 2, 2: 1, 3: 1 })).toBe(198);
    expect(shareOfItems({ ...order, subtotal: 0 }, { 1: 1 })).toBe(0);
  });
});
