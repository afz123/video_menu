import { describe, expect, it } from 'vitest';
import { newIds } from '../chime';

describe('звонок о новых заявках', () => {
  it('молчит при первой загрузке и звонит только о новых', () => {
    expect(newIds(undefined, [{ id: 1 }])).toEqual([]);
    expect(newIds(new Set([1, 2]), [{ id: 2 }, { id: 3 }])).toEqual([3]);
  });
});
