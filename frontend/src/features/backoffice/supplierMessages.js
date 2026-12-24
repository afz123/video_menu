import { formatNumber } from './format';

const list = (rows, line) => rows.map((r, i) => `${i + 1}. ${line(r)}`).join('\n');
const date = (iso) => (iso ? iso.split('-').reverse().join('.') : '');

/** Готовые сообщения поставщику. Текст перед отправкой можно поправить. */
export const supplierMessages = ({ supplier, restaurant, purchases = [], claims = [], score }) => {
  const hello = `Здравствуйте${supplier.contact_person ? `, ${supplier.contact_person}` : ''}! Это ${restaurant || 'ресторан'}.`;
  const waiting = purchases.filter((p) => p.supplier_id === supplier.id && ['SENT', 'PARTIAL'].includes(p.status));
  const open = claims.filter((c) => c.status !== 'CLOSED');
  const debt = Number(score?.debt) || 0;
  return [
    { id: 'price', title: 'Запросить прайс', text: `${hello}\nПришлите, пожалуйста, актуальный прайс-лист с ценами и минимальным заказом.` },
    waiting.length && { id: 'where', title: 'Где поставка', text: `${hello}\n${waiting.map((p) => `Ждём заявку №${p.id}${p.expected_date ? ` на ${date(p.expected_date)}` : ''}:\n${
      list(p.lines.filter((l) => l.quantity > l.received_quantity), (l) => `${l.name}: ${formatNumber(l.quantity - l.received_quantity, 3)} ${l.unit}`)}`).join('\n')}\nКогда привезёте?` },
    open.length && { id: 'claim', title: 'Рекламация', text: `${hello}\nПри приёмке обнаружили брак:\n${
      list(open, (c) => `${c.name}, ${formatNumber(c.quantity, 3)} ${c.unit}: ${c.reason}`)}\nПросим заменить товар или вернуть деньги.` },
    debt > 0 && { id: 'delay', title: 'Попросить отсрочку', text: `${hello}\nПросим перенести срок оплаты. Когда сможем оплатить, напишем отдельно.` },
    { id: 'discount', title: 'Попросить скидку', text: `${hello}\nЗакупаем у вас регулярно. Какую скидку дадите при постоянном объёме?` },
    { id: 'papers', title: 'Запросить документы', text: `${hello}\nПришлите, пожалуйста, накладные и сертификаты на последнюю поставку.` }
  ].filter(Boolean);
};

/** Для ссылки нужен только набор цифр с кодом страны. */
export const whatsappLink = (phone, text) => {
  const digits = String(phone || '').replace(/\D/g, '');
  return digits.length >= 9 ? `https://wa.me/${digits}?text=${encodeURIComponent(text)}` : null;
};
