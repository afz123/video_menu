import { describe, expect, it } from 'vitest';
import { tablePace } from '../tickets';

const steak = { dish_id: 1, name: 'Стейк', station: 'HOT', course: 'Курс 2 (Горячее)' };
const fish = { dish_id: 2, name: 'Рыба', station: 'HOT', course: 'Курс 2 (Горячее)' };
const salad = { dish_id: 3, name: 'Салат', station: 'COLD', course: 'Курс 1 (Закуски)' };
const tea = { dish_id: 4, name: 'Чай', station: 'BAR' };
const minutes = { 1: 25, 2: 10, 4: 3 };

describe('темп стола', () => {
  it('считает все тикеты стола, кроме отменённого и чужого', () => {
    const own = { id: 1, table_number: '5', cart_items: [{ ...steak, status: 'READY' }, fish] };
    const orders = [own, { id: 2, table_number: '5', cart_items: [tea, { ...tea, status: 'CANCELLED' }] }, { id: 3, table_number: '6', cart_items: [fish] }];
    const pace = tablePace(orders, own, minutes);
    expect([pace.ready, pace.total]).toEqual([1, 3]);
    expect(pace.waiting).toEqual([['HOT', 1], ['BAR', 1]]);
  });
  it('второй курс ждёт первый, потом блюда выходят вместе', () => {
    const order = { id: 1, table_number: '5', cart_items: [steak, fish, salad] };
    expect(tablePace([order], order, minutes).hint(fish)).toEqual({ after: 'Курс 1 (Закуски)' });
    const served = { ...order, cart_items: [steak, fish, { ...salad, status: 'READY' }] };
    expect(tablePace([served], served, minutes, 40).hint(fish)).toEqual({ later: 15 });
    expect(tablePace([served], served, minutes, 40).hint(steak)).toBeNull();
  });
  it('без курсов считает минуты от заказа', () => {
    const order = { id: 1, table_number: '5', cart_items: [steak, fish] };
    const at = (elapsed) => tablePace([order], order, minutes, elapsed).hint(fish);
    expect([at(0), at(10), at(14)]).toEqual([{ wait: 15 }, { wait: 5 }, null]);
  });
  it('без времени в техкарте не советует, доставки не смешивает', () => {
    const order = { id: 1, table_number: 'Доставка', is_table: false, cart_items: [steak, tea] };
    const pace = tablePace([order, { ...order, id: 2 }], order, {});
    expect(pace.total).toBe(2);
    expect(pace.hint(tea)).toBeNull();
  });
});
