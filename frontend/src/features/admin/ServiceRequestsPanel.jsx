import React, { useState } from 'react';
import { CheckCheck, RefreshCw, Trash2 } from 'lucide-react';
import { formatMoney, minutesSince, parseServerTime } from '../backoffice/format';
import { REQUEST_STATUS, matchesFilter, requestTitle } from './requests';
import { Button, Card, Empty, PageHead, Segments } from './ui';

const time = (value) => parseServerTime(value)?.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }) || '—';

const Details = ({ req }) => {
  if (!req.cart_items?.length) return <span style={{ color: 'var(--text-muted)' }}>{req.guest_comment || '—'}</span>;
  return (
    <>
      {req.cart_items.map((item, index) => (
        <div key={index}>
          {item.quantity} × {item.name}
          <span className="ad-sub">
            {[formatMoney(item.price, item.currency), item.course !== 'По готовности кухни' && item.course,
              item.chosen_options?.map((o) => o.name).join(', '), item.comment].filter(Boolean).join(' · ')}
          </span>
          {item.price_verified === false && <span className="ad-tag warn">Нет в меню, проверьте цену</span>}
        </div>
      ))}
      {req.guest_comment && <div className="ad-sub">«{req.guest_comment}»</div>}
    </>
  );
};

export const ServiceRequestsPanel = ({ requests, currency, canClear, onRefresh, onResolve, onResolveAll, onClear }) => {
  const [filter, setFilter] = useState('ALL');
  const visible = requests.filter((req) => matchesFilter(req, filter));
  const count = (id) => requests.filter((req) => matchesFilter(req, id)).length;
  const active = count('PENDING') + count('ACTIVE');

  return (
    <div className="ad-stack">
      <PageHead actions={(
        <>
          <Button variant="outline" icon={RefreshCw} onClick={onRefresh}>Обновить</Button>
          {active > 0 && <Button variant="outline" icon={CheckCheck} onClick={onResolveAll}>Завершить все</Button>}
          {canClear && <Button variant="danger" icon={Trash2} onClick={onClear}>Удалить историю</Button>}
        </>
      )}>
        Вызовы, просьбы и заказы со столов. Список обновляется сам
      </PageHead>

      <Segments label="Состояние" value={filter} onChange={setFilter} items={[
        { id: 'ALL', label: 'Все', count: requests.length },
        { id: 'PENDING', label: 'Ожидают', count: count('PENDING') },
        { id: 'ACTIVE', label: 'В работе', count: count('ACTIVE') },
        { id: 'COMPLETED', label: 'Выполненные', count: count('COMPLETED') }
      ]} />

      <Card style={{ padding: 0 }}>
        {visible.length === 0 ? <Empty title="Здесь пока пусто"><p>Вызов или заказ появится, как только гость отправит его со стола</p></Empty> : (
          <table className="ad-table cards">
            <thead><tr><th>Стол</th><th>Запрос</th><th>Детали</th><th className="num">Сумма</th><th>Время</th><th>Состояние</th><th /></tr></thead>
            <tbody>
              {visible.map((req) => {
                const status = REQUEST_STATUS[req.status];
                return (
                  <tr key={req.id} className={req.status === 'PENDING' ? 'fresh' : undefined}>
                    <td style={{ fontSize: '16px', fontWeight: 600 }}>№{req.table_number}</td>
                    <td style={{ fontWeight: 500 }}>{requestTitle(req)}</td>
                    <td className="wide"><Details req={req} /></td>
                    <td className="num">
                      {req.total_amount > 0 && (
                        <>
                          <b style={{ fontWeight: 600 }}>{formatMoney(req.total_amount, req.currency || currency)}</b>
                          {req.service_charge_amount > 0 && <span className="ad-sub">обслуживание {formatMoney(req.service_charge_amount)}</span>}
                          {req.tip_amount > 0 && <span className="ad-sub">чаевые {formatMoney(req.tip_amount)}</span>}
                        </>
                      )}
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {time(req.created_at)}
                      {status?.active && <span className="ad-sub">{minutesSince(req.created_at)} мин назад</span>}
                    </td>
                    <td><span className={`ad-tag ${status?.tone || ''}`}>{status?.label || req.status}</span></td>
                    <td className="num">{status?.active && <Button size="sm" onClick={() => onResolve(req)}>Выполнено</Button>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
};
