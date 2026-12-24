import { describe, expect, it } from 'vitest';
import { REMOVE_TELEGRAM, telegramPayload } from '../telegramSettings';

describe('Сохранение настроек Telegram', () => {
  it('не отправляет пустые поля, чтобы не стереть сохранённый токен', () => {
    expect(telegramPayload({ telegram_enabled: true, telegram_bot_token: ' ', telegram_chat_id: '' })).toEqual({ telegram_enabled: true });
  });
  it('отправляет новые значения без пробелов', () => {
    expect(telegramPayload({ telegram_enabled: true, telegram_bot_token: ' 1:a ', telegram_chat_id: ' -100 ' }))
      .toEqual({ telegram_enabled: true, telegram_bot_token: '1:a', telegram_chat_id: '-100' });
  });
  it('удаляет только явным null', () => {
    expect(REMOVE_TELEGRAM.telegram_bot_token).toBeNull();
    expect(REMOVE_TELEGRAM.telegram_chat_id).toBeNull();
  });
});
