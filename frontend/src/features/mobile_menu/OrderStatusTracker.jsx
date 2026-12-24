import React, { useEffect, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import { ORDER_STEPS, orderStep } from './orderStatus';

const POLL_MS = 7000;

/** Живой статус последних заказов гостя: шаг берётся с сервера, а не рисуется заранее. */
export const OrderStatusTracker = ({ restaurantSlug, guestSessionId }) => {
  const { say } = useLanguage();
  const [orders, setOrders] = useState([]);

  useEffect(() => {
    if (!restaurantSlug || !guestSessionId) return undefined;
    let active = true;
    const load = async () => {
      try {
        const rows = await menuService.getGuestOrders(restaurantSlug, guestSessionId);
        if (active) setOrders(rows);
      } catch (_) { /* следующий опрос повторит запрос */ }
    };
    load();
    const timer = setInterval(load, POLL_MS);
    return () => { active = false; clearInterval(timer); };
  }, [restaurantSlug, guestSessionId]);

  return orders.slice(0, 3).map((order) => {
    const step = orderStep(order.status);
    return (
      <div key={order.id} role="status" style={{ backgroundColor: 'rgba(255, 255, 255, 0.04)', border: '1px solid rgba(212, 175, 55, 0.25)', borderRadius: '16px', padding: '14px', marginBottom: '14px', textAlign: 'start' }}>
        <div style={{ fontSize: '13px', color: '#fff', marginBottom: '10px' }}>{say('Заказ №{n}', { n: order.id })}</div>
        {order.items?.length > 0 && <div style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '10px' }}>{order.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}</div>}
        {step < 0 ? (
          <div style={{ fontSize: '13px', color: '#fca5a5' }}>{say('Заказ отменён. Уточните у официанта.')}</div>
        ) : (
          <div style={{ display: 'flex', gap: '6px' }}>
            {ORDER_STEPS.map((label, i) => (
              <div key={label} style={{ flex: 1 }}>
                <div style={{ height: '4px', borderRadius: '2px', background: i <= step ? 'var(--accent-gold)' : 'rgba(255, 255, 255, 0.14)' }} />
                <div style={{ fontSize: '12px', marginTop: '6px', color: i === step ? 'var(--accent-gold)' : i < step ? '#fff' : 'rgba(255, 255, 255, 0.55)', fontWeight: i === step ? 700 : 500 }}>{say(label)}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  });
};
