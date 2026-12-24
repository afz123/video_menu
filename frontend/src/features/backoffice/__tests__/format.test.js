import { describe, expect, it } from 'vitest';
import { changePercent, minutesSince, parseAmount, parseServerTime, periodRange } from '../format';
import { collectLines } from '../lines';

describe('Ввод чисел', () => {
  it('понимает запятую, пробелы и отличает пусто от нуля', () => {
    expect(parseAmount('1 250,5')).toBe(1250.5);
    expect(parseAmount('0')).toBe(0);
    expect(parseAmount('')).toBeNull();
    expect(parseAmount('12abc')).toBeNull();
  });
});

describe('Время сервера', () => {
  it('читает UTC одинаково с суффиксом Z и без него', () => {
    const utc = Date.UTC(2026, 0, 1, 10, 0, 0);
    expect(parseServerTime('2026-01-01T10:00:00').getTime()).toBe(utc);
    expect(parseServerTime('2026-01-01T10:00:00Z').getTime()).toBe(utc);
    expect(parseServerTime('2026-01-01T15:00:00+05:00').getTime()).toBe(utc);
    expect(minutesSince('2026-01-01T10:00:00', utc + 18 * 60000)).toBe(18);
  });
});

describe('Периоды и сравнение', () => {
  it('считает границы включительно и переходит через год', () => {
    const now = new Date(2026, 0, 3, 15);
    expect(periodRange('week', now)).toEqual({ from: '2025-12-28', to: '2026-01-03' });
    expect(periodRange('this_month', now)).toEqual({ from: '2026-01-01', to: '2026-01-03' });
  });
  it('не делит на ноль', () => {
    expect(changePercent(100, 0)).toBeNull();
    expect(changePercent(150, 100)).toBe(50);
  });
});

describe('Строки документов', () => {
  it('пропускает пустые, но не теряет недозаполненные', () => {
    expect(collectLines([{ ingredient_id: '3', quantity: '1,5', price: '10' }, { ingredient_id: '', quantity: '' }], { withPrice: true }))
      .toEqual([{ ingredient_id: 3, quantity: 1.5, price: 10 }]);
    expect(() => collectLines([{ ingredient_id: '3', quantity: '' }])).toThrow('количество');
    expect(() => collectLines([{ ingredient_id: '3', quantity: '1', price: '' }], { withPrice: true })).toThrow('цену');
    expect(() => collectLines([])).toThrow('строку');
  });
  it('разрешает ноль только в инвентаризации', () => {
    expect(() => collectLines([{ ingredient_id: '1', quantity: '0' }])).toThrow();
    expect(collectLines([{ ingredient_id: '1', quantity: '0' }], { allowZero: true })).toEqual([{ ingredient_id: 1, quantity: 0 }]);
  });
});
