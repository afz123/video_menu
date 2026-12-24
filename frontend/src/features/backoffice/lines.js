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
    if (!line.ingredient_id) throw new Error('Выберите товар в каждой строке');
    if (quantity === null || quantity < 0 || (!allowZero && quantity === 0)) throw new Error('Укажите количество в каждой строке');
    const row = { ingredient_id: Number(line.ingredient_id), quantity };
    if (withPrice) {
      const price = parseAmount(line.price);
      if (price === null || price < 0) throw new Error('Укажите цену в каждой строке');
      row.price = price;
    }
    if (line.modifier_option) row.modifier_option = line.modifier_option;
    out.push(row);
  }
  if (!out.length) throw new Error('Добавьте хотя бы одну строку');
  return out;
};
