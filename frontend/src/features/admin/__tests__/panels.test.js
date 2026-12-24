import { describe, expect, it } from 'vitest';
import { findDishes } from '../DishesPanel';
import { isOnKitchen, matchesFilter, requestTitle } from '../requests';

describe('поиск блюд', () => {
  const dishes = [
    { id: 1, category_id: 7, categoryName: 'Стейки', name: { ru: 'Томагавк', en: 'Tomahawk' } },
    { id: 2, category_id: 8, categoryName: 'Бар', name: { ru: 'Негрони' } }
  ];
  const ids = (...args) => findDishes(dishes, ...args).map((d) => d.id);

  it('ищет по любому языку и разделу, без учёта регистра', () => {
    expect(ids('tomaH', 'all')).toEqual([1]);
    expect(ids('бар', 'all')).toEqual([2]);
  });
  it('раздел сужает поиск', () => {
    expect(ids('', '8')).toEqual([2]);
    expect(ids('томагавк', '8')).toEqual([]);
  });
});

describe('вызовы и заказы', () => {
  it('называет запрос без служебных значков', () => {
    expect(requestTitle({ request_type: 'custom_1', guest_comment: '🔔 Запрос: Плед. Стол 5' })).toBe('Плед');
    expect(requestTitle({ request_type: 'order', guest_comment: 'ДОЗАКАЗ' })).toBe('Дозаказ');
    expect(requestTitle({ request_type: 'new_type' })).toBe('Вызов');
  });
  it('«В работе» не включает ожидающие и завершённые', () => {
    const active = ['PENDING', 'COOKING', 'READY', 'COMPLETED'].filter((status) => matchesFilter({ status }, 'ACTIVE'));
    expect(active).toEqual(['COOKING', 'READY']);
  });
  it('готовый заказ и вызов официанта завершаются без вопроса', () => {
    expect(isOnKitchen({ request_type: 'order', status: 'COOKING' })).toBe(true);
    expect(isOnKitchen({ request_type: 'order', status: 'READY' })).toBe(false);
    expect(isOnKitchen({ request_type: 'call_waiter', status: 'PENDING' })).toBe(false);
  });
});
