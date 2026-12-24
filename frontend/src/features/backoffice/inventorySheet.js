import { esc, printHtml } from './printBill';

/** Порядок обхода склада: по местам хранения, внутри — по названию. Без места — в конце. */
export const byPlace = (items) => [...items].sort((a, b) =>
  (!a.storage_place - !b.storage_place)
  || (a.storage_place || '').localeCompare(b.storage_place || '', 'ru', { numeric: true })
  || a.name.localeCompare(b.name, 'ru'));

/** Лист для подсчёта на бумаге. Учётный остаток намеренно не печатаем: считать надо, а не списывать с листа. */
export const inventorySheetHtml = (items, date) => {
  let place;
  const rows = byPlace(items).map((i) => {
    const head = i.storage_place !== place ? `<tr><th colspan="3">${esc(i.storage_place || 'Место не указано')}</th></tr>` : '';
    place = i.storage_place;
    return `${head}<tr><td>${esc(i.name)}</td><td>${esc(i.unit)}</td><td></td></tr>`;
  }).join('');
  return `<!doctype html><meta charset="utf-8"><title>Лист подсчёта</title><style>
    body{font:14px system-ui,sans-serif;margin:24px}table{width:100%;border-collapse:collapse}
    td,th{border:1px solid #999;padding:6px 8px;text-align:left}th{background:#eee}td:last-child{width:30%}td:nth-child(2){width:12%}
    </style><h1 style="font-size:18px">Инвентаризация ${esc(date.toLocaleDateString('ru-RU'))}</h1>
    <table><tr><td><b>Товар</b></td><td><b>Ед.</b></td><td><b>По факту</b></td></tr>${rows}</table><p>Считал: ____________________</p>`;
};

export const printInventorySheet = (items, date) => printHtml(inventorySheetHtml(items, date));
