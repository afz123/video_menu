/**
 * Сервер не отдаёт сохранённый токен, поэтому пустое поле означает «не менять», а не «стереть».
 * Удаление — отдельное действие (REMOVE_TELEGRAM).
 */
export const telegramPayload = ({ telegram_enabled, telegram_bot_token, telegram_chat_id }) => {
  const token = (telegram_bot_token || '').trim();
  const chat = (telegram_chat_id || '').trim();
  return {
    telegram_enabled,
    ...(token && { telegram_bot_token: token }),
    ...(chat && { telegram_chat_id: chat })
  };
};

export const REMOVE_TELEGRAM = { telegram_enabled: false, telegram_bot_token: null, telegram_chat_id: null };
