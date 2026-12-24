const pad = (n) => String(n).padStart(2, '0');

export const formatNumber = (value, digits = 2) =>
  value === null || value === undefined || value === ''
    ? '—'
    : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: digits }).format(Number(value));

export const formatMoney = (value, currency) =>
  value === null || value === undefined ? '—' : `${formatNumber(value)} ${currency || ''}`.trim();

export const formatPercent = (value) => (value === null || value === undefined ? '—' : `${formatNumber(value, 1)}%`);

/** Пользователь вводит дробь с запятой или точкой. Пустое и нечисло — null, а не 0. */
export const parseAmount = (raw) => {
  const text = String(raw ?? '').replace(/[\s\u00a0]/g, '').replace(',', '.');
  if (!text) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
};

export const toISODate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export const PERIODS = [
  { id: 'today', label: 'Сегодня' },
  { id: 'yesterday', label: 'Вчера' },
  { id: 'week', label: '7 дней' },
  { id: 'month', label: '30 дней' },
  { id: 'this_month', label: 'Этот месяц' }
];

export const periodRange = (id, now = new Date()) => {
  const shift = (days) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);
  switch (id) {
    case 'yesterday': return { from: toISODate(shift(-1)), to: toISODate(shift(-1)) };
    case 'week': return { from: toISODate(shift(-6)), to: toISODate(now) };
    case 'month': return { from: toISODate(shift(-29)), to: toISODate(now) };
    case 'this_month': return { from: toISODate(new Date(now.getFullYear(), now.getMonth(), 1)), to: toISODate(now) };
    default: return { from: toISODate(now), to: toISODate(now) };
  }
};

/** Сервер хранит UTC. Старые ответы приходят без Z, и браузер принял бы их за местное время. */
export const parseServerTime = (value) => {
  if (!value) return null;
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`);
};

export const formatDateTime = (value) => {
  const d = parseServerTime(value);
  return d ? d.toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—';
};

export const minutesSince = (value, now = Date.now()) => {
  const d = parseServerTime(value);
  return d ? Math.max(0, Math.floor((now - d.getTime()) / 60000)) : 0;
};

export const changePercent = (current, previous) =>
  Number(previous) ? Math.round(((current - previous) / previous) * 1000) / 10 : null;
