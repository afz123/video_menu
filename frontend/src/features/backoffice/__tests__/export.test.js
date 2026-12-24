import { describe, expect, it } from 'vitest';
import { toCsv } from '../export';
import { billHtml } from '../printBill';
import { changeOf } from '../OverviewPanel';
import { weekStart } from '../TeamPanel';

describe('Выгрузка и печать', () => {
  it('готовит CSV для русского Excel и не пропускает формулы гостей', () => {
    expect(toCsv(['Имя', 'Сумма'], [['=HYPERLINK("x")', 12.5], ['А;Б', null]]))
      .toBe('Имя;Сумма\r\n"\'=HYPERLINK(""x"")";12,5\r\n"А;Б";');
  });
  it('экранирует текст гостя в счёте и не печатает отменённые позиции', () => {
    const html = billHtml({ id: 7, table_number: '<b>4</b>', currency: 'TJS', opened_at: '2026-12-24T10:00:00Z', total: 50, discount_amount: 0,
      service_amount: 0, delivery_fee: 0, tip_amount: 0, bonus_amount: 0, items: [
        { quantity: 1, name: '<img src=x>', amount: 50, status: 'SERVED' }, { quantity: 1, name: 'Отменённое', amount: 9, status: 'CANCELLED' }] }, 'Ресторан');
    expect(html).toContain('&lt;img src=x&gt;');
    expect(html).not.toContain('<img');
    expect(html).not.toContain('Отменённое');
  });
});

describe('Обзор и график', () => {
  it('рост расходов плохой, рост выручки хороший, проценты сравнивает в пунктах', () => {
    expect(changeOf({ value: 120, previous: 100, kind: 'money', better: 'up' })).toMatchObject({ up: true, good: true });
    expect(changeOf({ value: 120, previous: 100, kind: 'money', better: 'down' }).good).toBe(false);
    expect(changeOf({ value: 32, previous: 30, kind: 'percent', better: 'down' }).text).toBe('2 п.п.');
    expect(changeOf({ value: 5, previous: null, kind: 'number' })).toBeNull();
  });
  it('неделя графика начинается с понедельника', () => {
    expect(weekStart(new Date(2026, 11, 27)).getDate()).toBe(21); // воскресенье
    expect(weekStart(new Date(2026, 11, 21)).getDate()).toBe(21);
  });
});
