import { describe, expect, it } from 'vitest';
import { allergensOf, allowedCalls, hasBadge, isServedNow, refreshCart, searchDishes, tableMode, tokenForTable, venueTime } from '../menuRules';

const menu = [
  { id: 1, name: { ru: 'Завтраки', en: 'Breakfast' }, dishes: [{ id: 10, name: { ru: 'Сырники', en: 'Pancakes' }, price: 30, allergens: ['лактоза'], badges: ['Халяль'] }] },
  { id: 2, name: { ru: 'Супы' }, dishes: [
    { id: 11, name: { ru: 'Борщ со сметаной' }, description: { ru: { ingredients: 'свёкла, говядина' } }, price: 40, badges: ['Халяль'] },
    { id: 12, name: { ru: 'Стейк' }, price: 100, modifiers: [{ name: 'Соус', options: [{ name: 'Перечный', price: 15 }] }] }
  ] }
];

describe('часы разделов', () => {
  it('считает время ресторана по сдвигу', () => {
    expect(venueTime(300, new Date('2026-01-05T21:30:00Z'))).toBe('02:30');
  });
  it('понимает смену до утра и раздел без часов', () => {
    const bar = { schedule_start: '16:00', schedule_end: '03:00' };
    expect([isServedNow(bar, '01:00'), isServedNow(bar, '10:00'), isServedNow({}, '10:00')]).toEqual([true, false, true]);
  });
});

describe('поиск', () => {
  it('ищет по всем языкам, составу и без учёта «ё»', () => {
    expect(searchDishes(menu, 'pancakes').map((r) => r.dish.id)).toEqual([10]);
    expect(searchDishes(menu, 'СВЕКЛА борщ').map((r) => r.dish.id)).toEqual([11]);
  });
  it('убирает блюда с аллергеном', () => {
    expect(allergensOf(menu)).toEqual(['лактоза']);
    expect(searchDishes(menu, '', ['лактоза']).map((r) => r.dish.id)).toEqual([11, 12]);
  });
  it('фильтрует по метке', () => {
    expect(menu.flatMap((c) => c.dishes).filter((d) => hasBadge(d, 'халяль')).map((d) => d.id)).toEqual([10, 11]);
  });
});

describe('корзина после смены меню', () => {
  const steak = { dish: { id: 12, name: 'Стейк', price: 90 }, totalPrice: 105, quantity: 2, chosenOptions: [{ group: 'Соус', name: 'Перечный', price: 15 }] };
  it('берёт сегодняшнюю цену вместе с опциями', () => {
    const { items, repriced } = refreshCart([steak], menu);
    expect([items[0].totalPrice, items[0].quantity, repriced.length]).toEqual([115, 2, 1]);
  });
  it('убирает блюдо, которого больше нет, и пропавшую опцию', () => {
    const gone = { dish: { id: 99, name: 'Уха' }, totalPrice: 10, quantity: 1 };
    const { items, removed } = refreshCart([gone, { ...steak, chosenOptions: [{ name: 'Трюфельный' }] }], menu);
    expect([items, removed]).toEqual([[], ['Уха', 'Стейк']]);
  });
  it('не трогает рекомендацию к блюду', () => {
    expect(refreshCart([{ dish: { id: 'pairing_12_1', name: 'Вино' }, totalPrice: 50 }], menu).items).toHaveLength(1);
  });
});

describe('номер стола', () => {
  it('не отправляет подпись чужого стола', () => {
    expect([tokenForTable('5', '5', 'abc'), tokenForTable('6', '5', 'abc'), tokenForTable('5', '5', '')]).toEqual(['abc', undefined, undefined]);
  });
  it('строгое правило просит отсканировать QR', () => {
    expect(tableMode({ tableNumber: '5', signature: '', tableCheck: 'signed' })).toBe('scan');
    expect(tableMode({ tableNumber: '', signature: '', tableCheck: 'any' })).toBe('input');
    expect(tableMode({ tableNumber: '5', signature: '', tableCheck: 'known', editing: true })).toBe('input');
  });
});

it('показывает только включённые виды вызова', () => {
  const buttons = [{ id: 'waiter' }, { id: 'hookah' }, { id: 'custom_1' }];
  expect(allowedCalls(buttons, ['waiter']).map((b) => b.id)).toEqual(['waiter', 'custom_1']);
});
