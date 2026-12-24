import { describe, expect, it } from 'vitest';
import { deliveryStatusText, deliveryTotals, missingField } from '../deliveryCheckout';

const cart = [{ totalPrice: 40, quantity: 2 }, { totalPrice: 20 }];
const config = { delivery_fee: 15, delivery_free_from: 200, delivery_min_total: 120 };

describe('доставка из корзины', () => {
  it('считает стоимость, бесплатный порог и минимум', () => {
    expect(deliveryTotals(cart, config, 'DELIVERY')).toEqual({ items: 100, fee: 15, total: 115, short: 20 });
    expect(deliveryTotals(cart, { ...config, delivery_free_from: 0 }, 'DELIVERY').fee).toBe(0);
    expect(deliveryTotals(cart, { ...config, delivery_free_from: null }, 'DELIVERY').fee).toBe(15);
    expect(deliveryTotals(cart, config, 'PICKUP')).toEqual({ items: 100, fee: 0, total: 100, short: 0 });
  });
  it('адрес нужен только для доставки', () => {
    const form = { guest_name: 'Али', guest_phone: '+992 90 000 11 22', address: ' ' };
    expect(missingField(form, 'DELIVERY')).toBe('address');
    expect(missingField(form, 'PICKUP')).toBeNull();
    expect(missingField({ ...form, guest_phone: '12' }, 'PICKUP')).toBe('guest_phone');
  });
  it('различает готовый самовывоз и готовую доставку', () => {
    expect(deliveryStatusText({ status: 'CONFIRMED', kitchen_ready: true, kind: 'PICKUP' }).ru).toContain('забирать');
    expect(deliveryStatusText({ status: 'CONFIRMED', kitchen_ready: false, kind: 'PICKUP' }).ru).toBe('Готовим');
  });
});
