import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import './guest.css';

const POLL_MS = 10000;
const TYPING_MS = 400;
const amount = (value) => Number(value).toFixed(2).replace(/\.00$/, '');

/** Черновики остальных телефонов стола. Свой уходит на сервер при каждом изменении. */
export const useTableCart = (slug, { enabled, table, token, sessionId, lines, active, onSent }) => {
  const [others, setOthers] = useState([]);
  const latest = useRef(null);
  latest.current = { lines, onSent };
  const queue = useRef({ busy: false, again: false, shared: false });
  const print = JSON.stringify(lines);

  // Запросы идут по одному: опоздавший старый черновик не затрёт новый
  const sync = useCallback(async () => {
    const q = queue.current;
    if (q.busy) { q.again = true; return; }
    q.busy = true;
    try {
      const r = await menuService.syncTableCart(slug, { table, token, guest_session_id: sessionId, items: latest.current.lines });
      q.shared = true;
      setOthers(r.others);
      if (Object.keys(r.sent).length) latest.current.onSent(r.sent);
    } catch (_) { /* следующий опрос повторит запрос */ } finally {
      q.busy = false;
      if (q.again) { q.again = false; sync(); }
    }
  }, [slug, table, token, sessionId]);

  const needed = enabled && Boolean(table && token) && (active || lines.length > 0);
  useEffect(() => {
    if (!enabled || !table || !token) { setOthers([]); return undefined; }
    // Пустую корзину сообщаем, только если раньше показали полную
    if (!needed && !queue.current.shared) return undefined;
    const timer = setTimeout(sync, TYPING_MS);
    return () => clearTimeout(timer);
  }, [enabled, table, token, needed, print, sync]);
  useEffect(() => {
    if (!needed) return undefined;
    const timer = setInterval(() => { if (!document.hidden) sync(); }, POLL_MS);
    return () => clearInterval(timer);
  }, [needed, sync]);
  return others;
};

export const othersTotal = (others) => others.reduce((sum, guest) => sum + guest.total, 0);

/** Что выбирают соседи. onWhole есть, когда заказ стола можно отправить с этого телефона. */
export const TableCartOthers = ({ others, currency, whole = false, onWhole = null }) => {
  const { say } = useLanguage();
  if (!others.length) return null;
  return (
    <section className="gs-card" aria-label={say('За столом ещё выбирают')} style={{ marginBottom: '14px' }}>
      <h3>{say('За столом ещё выбирают')}</h3>
      {others.map((guest) => (
        <div key={guest.guest}>
          <div className="gs-row muted"><span>{say('Гость {n}', { n: guest.guest })}</span><span>{amount(guest.total)} {currency}</span></div>
          {guest.items.map((item, i) => (
            <div className="gs-row" key={i}>
              <span>{item.quantity} × {item.name}{item.options.length > 0 && <small>{item.options.join(', ')}</small>}</span>
              <span>{amount(item.price * item.quantity)}</span>
            </div>
          ))}
        </div>
      ))}
      {onWhole && <button type="button" className="gs-chip" aria-pressed={whole} onClick={() => onWhole(!whole)}>{say('Отправить всё одним заказом')}</button>}
    </section>
  );
};
