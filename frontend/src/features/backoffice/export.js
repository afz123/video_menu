/** Выгрузка таблиц для Excel: разделитель «;» и BOM, иначе русский Excel ломает столбцы и кириллицу. */
const cell = (value) => {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return String(value).replace('.', ',');
  let text = String(value);
  // Имена и комментарии вводят гости: Excel выполнил бы строку «=…» как формулу
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[";\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

export const toCsv = (header, rows) => [header, ...rows].map((row) => row.map(cell).join(';')).join('\r\n');

export const saveBlob = (blob, name) => {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name.replace(/[\\/:*?"<>|]+/g, ' ').trim();
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

export const downloadCsv = (name, header, rows) =>
  saveBlob(new Blob(['\ufeff', toCsv(header, rows)], { type: 'text/csv;charset=utf-8' }), `${name}.csv`);
