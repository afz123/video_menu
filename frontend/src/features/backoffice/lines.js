import { parseAmount } from './format';

/**
 * Готовит строки редактора к отправке. Пустые строки пропускает, а недозаполненные
 * отклоняет: молча потерянная строка накладной дороже сообщения об ошибке.
 */
export const collectLines = (lines, { withPrice = false, allowZero = false } = {}) => {
  const out = [];
  for (const line of lines) {
    if (!line.ingredient_id && !String(line.quantity ?? '').trim()) continue;
    const quantity = parseAmount(line.quantity);
    const defect = parseAmount(line.defect_quantity) || 0;
    if (!line.ingredient_id) throw new Error('Выберите товар в каждой строке');
    if (quantity === null || quantity < 0 || (!allowZero && quantity === 0 && defect <= 0)) throw new Error('Укажите количество в каждой строке');
    const row = { ingredient_id: Number(line.ingredient_id), quantity };
    if (withPrice) {
      const price = parseAmount(line.price);
      if (price === null || price < 0) throw new Error('Укажите цену в каждой строке');
      row.price = price;
    }
    if (line.expires_at) row.expires_at = line.expires_at;
    if (defect > 0) {
      if (!String(line.defect_reason ?? '').trim()) throw new Error('Опишите, что не так с бракованным товаром');
      row.defect_quantity = defect;
      row.defect_reason = line.defect_reason.trim();
    }
    if (line.modifier_option) row.modifier_option = line.modifier_option;
    out.push(row);
  }
  if (!out.length) throw new Error('Добавьте хотя бы одну строку');
  return out;
};
