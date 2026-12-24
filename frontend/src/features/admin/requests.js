/** Вызовы и заказы гостей: подписи и состояния для экрана администратора. */
export const REQUEST_STATUS = {
  PENDING: { label: 'Ожидает', active: true, tone: 'bad' },
  ACKNOWLEDGED: { label: 'Принят', active: true, tone: '' },
  COOKING: { label: 'Готовится', active: true, tone: 'warn' },
  READY: { label: 'Готов к подаче', active: true, tone: 'accent' },
  COMPLETED: { label: 'Выполнен', tone: 'good' },
  CANCELLED: { label: 'Отменён', tone: '' }
};

const TYPES = {
  call_waiter: 'Вызов официанта',
  call_sommelier: 'Вызов сомелье',
  call_hookah: 'Вызов кальянного мастера',
  call_admin: 'Вызов администратора',
  request_bill_card: 'Счёт, оплата картой',
  request_bill_cash: 'Счёт, оплата наличными',
  feedback: 'Оценка гостя'
};

export const isOrder = (req) => req.request_type === 'order' || req.request_type === 'repeat_order';

export const requestTitle = (req) => {
  if (isOrder(req)) return req.guest_comment?.includes('ДОЗАКАЗ') ? 'Дозаказ' : 'Заказ';
  if (req.request_type?.startsWith('custom_')) {
    return req.guest_comment?.split('.')[0]?.replace(/^\s*🔔?\s*Запрос:/u, '').trim() || 'Особая просьба';
  }
  return TYPES[req.request_type] || 'Вызов';
};

export const matchesFilter = (req, filter) => filter === 'ALL' || req.status === filter
  || (filter === 'ACTIVE' && req.status !== 'PENDING' && Boolean(REQUEST_STATUS[req.status]?.active));

/** Кухня ещё не закончила заказ: завершение уберёт его с её экрана. */
export const isOnKitchen = (req) => isOrder(req) && ['PENDING', 'ACKNOWLEDGED', 'COOKING'].includes(req.status);
