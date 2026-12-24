import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../../services/api';
import { kdsAccessMessage } from '../access';

afterEach(() => vi.unstubAllGlobals());

const failWith = async (status) => {
  vi.stubGlobal('sessionStorage', { getItem: () => null });
  vi.stubGlobal('localStorage', { getItem: () => null });
  vi.stubGlobal('fetch', async () => ({ ok: false, status, statusText: '', json: async () => ({ detail: 'x' }) }));
  return api.get('/kds').catch((e) => e);
};

describe('Доступ к экрану кухни', () => {
  it('просит войти без сессии и при чужом ресторане', async () => {
    expect(kdsAccessMessage(await failWith(401))).toContain('Войдите');
    expect(kdsAccessMessage(await failWith(403))).toContain('нет доступа');
  });
  it('сбой сервера или сети не выбрасывает повара на вход', async () => {
    expect(kdsAccessMessage(await failWith(500))).toBeNull();
    expect(kdsAccessMessage(new TypeError('Failed to fetch'))).toBeNull();
  });
});
