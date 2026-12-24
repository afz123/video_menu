import { describe, expect, it } from 'vitest';
import { createSendKey } from '../sendKey';

describe('ключ отправки заказа', () => {
  it('повтор той же корзины идёт с прежним ключом, изменённой — с новым', () => {
    const key = createSendKey();
    const first = key.of({ items: [1] });
    expect(key.of({ items: [1] })).toBe(first);
    expect(key.of({ items: [1, 2] })).not.toBe(first);
    expect(first.length).toBeGreaterThanOrEqual(8);
  });
  it('после успешной отправки такой же заказ считается новым', () => {
    const key = createSendKey();
    const first = key.of({ items: [1] });
    key.reset();
    expect(key.of({ items: [1] })).not.toBe(first);
  });
});
