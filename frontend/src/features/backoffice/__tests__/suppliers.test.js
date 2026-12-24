import { describe, expect, it } from 'vitest';
import { byPlace, inventorySheetHtml } from '../inventorySheet';
import { collectLines } from '../lines';
import { supplierMessages, whatsappLink } from '../supplierMessages';

const supplier = { id: 1, name: 'Двор', phone: '+992 90 000-11-22', contact_person: 'Карим' };

describe('поставщики и склад', () => {
  it('предлагает только уместные сообщения', () => {
    const base = supplierMessages({ supplier, restaurant: 'Дом', score: { debt: 0 } });
    expect(base.map((m) => m.id)).toEqual(['price', 'discount', 'papers']);
    const full = supplierMessages({ supplier, restaurant: 'Дом', score: { debt: '100.00' },
      claims: [{ status: 'OPEN', name: 'Лук', quantity: 2, unit: 'кг', reason: 'гниль' }, { status: 'CLOSED', name: 'Рис' }],
      purchases: [{ id: 7, supplier_id: 1, status: 'PARTIAL', expected_date: '2026-12-25', lines: [{ name: 'Лук', quantity: 5, received_quantity: 2, unit: 'кг' }, { name: 'Рис', quantity: 1, received_quantity: 1, unit: 'кг' }] }, { id: 8, supplier_id: 2, status: 'SENT', lines: [] }] });
    expect(full.map((m) => m.id)).toEqual(['price', 'where', 'claim', 'delay', 'discount', 'papers']);
    expect(full[1].text).toContain('№7 на 25.12.2026');
    expect(full[1].text).toContain('Лук: 3 кг');
    expect(full[1].text).not.toContain('Рис');
    expect(full[2].text).not.toContain('Рис');
  });
  it('ссылка WhatsApp требует полный номер', () => {
    expect(whatsappLink(supplier.phone, 'а б')).toBe('https://wa.me/992900001122?text=%D0%B0%20%D0%B1');
    expect(whatsappLink('12', 'x')).toBeNull();
  });
  it('брак требует причину и допускает ноль принятого', () => {
    const line = { ingredient_id: '1', quantity: '0', price: '5', defect_quantity: '2' };
    expect(() => collectLines([line], { withPrice: true })).toThrow('что не так');
    expect(collectLines([{ ...line, defect_reason: ' гниль ', expires_at: '2027-01-01' }], { withPrice: true }))
      .toEqual([{ ingredient_id: 1, quantity: 0, price: 5, expires_at: '2027-01-01', defect_quantity: 2, defect_reason: 'гниль' }]);
    expect(() => collectLines([{ ingredient_id: '1', quantity: '0', price: '5' }], { withPrice: true })).toThrow('количество');
  });
  it('лист подсчёта идёт по местам и экранирует названия', () => {
    const items = [{ name: 'Сыр', unit: 'кг' }, { name: '<b>Рис', unit: 'кг', storage_place: 'Полка 10' }, { name: 'Лук', unit: 'кг', storage_place: 'Полка 2' }];
    expect(byPlace(items).map((i) => i.name)).toEqual(['Лук', '<b>Рис', 'Сыр']);
    const html = inventorySheetHtml(items, new Date(2026, 11, 24));
    expect(html).toContain('&lt;b&gt;Рис');
    expect(html).toContain('Место не указано');
  });
});
