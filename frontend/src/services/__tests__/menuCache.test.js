import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api';
import { clearMenuCache, menuService } from '../menuService';

const CACHED = ['luxury_menu_cache_asr-royale_false', 'luxury_menu_cache_asr-royale_true'];

// Тесты идут в node: ключи — перечислимые свойства, как у настоящего localStorage
const createStorage = () => Object.defineProperties({}, {
  getItem: { value(key) { return Object.hasOwn(this, key) ? this[key] : null; } },
  setItem: { value(key, value) { this[key] = String(value); } },
  removeItem: { value(key) { delete this[key]; } }
});

describe('Сброс кеша меню после сохранения настроек', () => {
  beforeEach(() => {
    vi.stubGlobal('window', {});
    vi.stubGlobal('localStorage', createStorage());
    CACHED.forEach((key) => localStorage.setItem(key, '{"restaurant":{}}'));
    localStorage.setItem('admin_token', 'keep-me');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it.each([
    ['updateRestaurant', '/restaurants/asr-royale'],
    ['updateTheme', '/restaurants/asr-royale/theme'],
    ['updateUIConfig', '/restaurants/asr-royale/ui-config']
  ])('%s очищает кеш и возвращает ответ сервера', async (method, path) => {
    const put = vi.spyOn(api, 'put').mockResolvedValue({ id: 1 });

    await expect(menuService[method]('asr-royale', { a: 1 })).resolves.toEqual({ id: 1 });

    expect(put).toHaveBeenCalledWith(path, { a: 1 });
    CACHED.forEach((key) => expect(localStorage.getItem(key)).toBeNull());
    expect(localStorage.getItem('admin_token')).toBe('keep-me');
  });

  it('не трогает кеш, если сервер отклонил сохранение', async () => {
    vi.spyOn(api, 'put').mockRejectedValue(new Error('403'));

    await expect(menuService.updateRestaurant('asr-royale', {})).rejects.toThrow('403');

    CACHED.forEach((key) => expect(localStorage.getItem(key)).not.toBeNull());
  });

  it('clearMenuCache не падает, если хранилище запрещено браузером', () => {
    vi.stubGlobal('localStorage', null);
    expect(() => clearMenuCache()).not.toThrow();
  });
});
