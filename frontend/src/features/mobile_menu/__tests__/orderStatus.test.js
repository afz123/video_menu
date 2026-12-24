import { describe, expect, it } from 'vitest';
import { orderStep, pairingPrice } from '../orderStatus';

describe('Статус заказа гостя', () => {
  it('шаг берётся из ответа сервера', () => {
    expect(['PENDING', 'COOKING', 'READY', 'COMPLETED', 'CANCELLED'].map(orderStep)).toEqual([0, 1, 2, 3, -1]);
  });
});

describe('Цена рекомендации к блюду', () => {
  it('без цены рекомендацию нельзя добавить в заказ', () => {
    expect(pairingPrice({ price: 45 })).toBe(45);
    expect(pairingPrice({ text: 'Саперави (120 TJS)' })).toBe(120);
    expect(pairingPrice({ text: 'Идеально с Саперави' })).toBeNull();
    expect(pairingPrice('Саперави')).toBeNull();
  });
});
