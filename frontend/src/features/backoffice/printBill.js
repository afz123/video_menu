import { formatDateTime, formatMoney } from './format';

const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ENTITIES[c]);

/** HTML счёта для принтера 80 мм. Все строки экранируются: комментарии и имена вводят гости. */
export const billHtml = (order, restaurantName) => {
  const money = (v) => esc(formatMoney(v, order.currency));
  const line = (name, value, cls = '') => `<tr class="${cls}"><td>${esc(name)}</td><td>${value}</td></tr>`;
  const items = order.items.filter((i) => i.status !== 'CANCELLED').map((i) => line(
    `${i.quantity} × ${i.name}${i.options?.length ? ` (${i.options.join(', ')})` : ''}`, money(i.amount))).join('');
  const totals = [
    ['Скидка', -order.discount_amount], ['Обслуживание', order.service_amount], ['Доставка', order.delivery_fee],
    ['Чаевые', order.tip_amount], ['Бонусы', -order.bonus_amount]
  ].filter(([, v]) => Number(v)).map(([name, v]) => line(name, money(v))).join('');
  return `<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Счёт №${esc(order.id)}</title><style>
@page{size:80mm auto;margin:4mm}body{font:12px/1.4 sans-serif;color:#000;margin:0;width:72mm}h1{font-size:15px;margin:0 0 4px}
p{margin:0 0 6px}table{width:100%;border-collapse:collapse}td{padding:3px 0;vertical-align:top}td:last-child{text-align:right;white-space:nowrap;padding-left:8px}
.total td{font-size:15px;font-weight:700;border-top:1px solid #000;padding-top:6px}</style></head><body>
<h1>${esc(restaurantName)}</h1><p>Счёт №${esc(order.id)}, ${['DELIVERY', 'PICKUP'].includes(order.source) ? '' : 'стол '}${esc(order.table_number)}<br>${esc(formatDateTime(order.opened_at))}${order.waiter ? `<br>Официант: ${esc(order.waiter)}` : ''}</p>
<table>${items}${totals}${line('Итого', money(order.total), 'total')}</table>
<p style="margin-top:10px">Не является фискальным чеком</p></body></html>`;
};

export const printHtml = (html) => {
  const frame = document.createElement('iframe');
  frame.style.cssText = 'position:fixed;width:0;height:0;border:0;right:0;bottom:0';
  frame.setAttribute('sandbox', 'allow-same-origin allow-modals');   // скрипты в счёте не нужны
  frame.onload = () => {
    frame.contentWindow.focus();
    frame.contentWindow.print();
    setTimeout(() => frame.remove(), 60000);
  };
  frame.srcdoc = html;
  document.body.appendChild(frame);
};

export const printBill = (order, restaurantName) => printHtml(billHtml(order, restaurantName));
