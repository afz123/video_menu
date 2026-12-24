export const newKey = () => (typeof crypto !== 'undefined' && crypto.randomUUID
  ? crypto.randomUUID()
  : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`);

/**
 * Ключ отправки заказа. Для тех же данных ключ прежний, поэтому двойное нажатие и повтор после обрыва связи
 * не создают второй заказ. После успеха вызовите reset(): такой же заказ через минуту — уже новый.
 */
export const createSendKey = () => {
  let last = null;
  return {
    of: (payload) => {
      const print = JSON.stringify(payload);
      if (last?.print !== print) last = { print, key: newKey() };
      return last.key;
    },
    reset: () => { last = null; }
  };
};
