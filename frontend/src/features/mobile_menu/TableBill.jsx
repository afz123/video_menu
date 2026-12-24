import React, { useEffect, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import { splitEqually } from '../backoffice/split';
import './guest.css';

const POLL_MS = 15000;
const PARTS = [1, 2, 3, 4, 5, 6];
const amount = (value) => Number(value).toFixed(2).replace(/\.00$/, '');

/** Общий счёт стола из кассы: всё, что заказали за столом с любых телефонов и через официанта. */
export const useTableBill = (slug, { enabled, table, token, sessionId }) => {
  const [bill, setBill] = useState(null);
  useEffect(() => {
    if (!enabled || !table) { setBill(null); return undefined; }
    let alive = true;
    const load = () => menuService.getTableBill(slug, { table, token, sessionId })
      .then((r) => alive && setBill(r.order)).catch(() => { /* следующий опрос повторит запрос */ });
    load();
    const timer = setInterval(load, POLL_MS);
    return () => { alive = false; clearInterval(timer); };
  }, [slug, enabled, table, token, sessionId]);
  return bill;
};

export const TableBill = ({ bill, canSplit = true, onSplitByDishes = null }) => {
  const { say } = useLanguage();
  const [parts, setParts] = useState(1);
  if (!bill) return null;
  const row = (label, value) => (Number(value) ? <div className="gs-row muted"><span>{label}</span><span>{amount(value)} {bill.currency}</span></div> : null);
  const shares = splitEqually(bill.total, parts);
  return (
    <section className="gs-card" aria-label={say('Счёт стола')}>
      <h3>{say('Счёт стола №{n}', { n: bill.table_number })}</h3>
      {bill.items.map((item, i) => (
        <div className="gs-row" key={i}>
          <span>{item.quantity} × {item.name}{item.options.length > 0 && <small>{item.options.join(', ')}</small>}</span>
          <span>{amount(item.amount)}</span>
        </div>
      ))}
      {row(say('Скидка'), -bill.discount_amount)}
      {row(say('Обслуживание {n}%', { n: Number(bill.service_percent) }), bill.service_amount)}
      {row(say('Чаевые'), bill.tip_amount)}
      {row(say('Оплачено бонусами'), -bill.bonus_amount)}
      <div className="gs-row total"><span>{say('К оплате')}</span><span>{amount(bill.total)} {bill.currency}</span></div>
      {bill.bonus && <p className="gs-note">{say('У вас {n} бонусов. За этот счёт начислим {m}.', { n: amount(bill.bonus.balance), m: amount(bill.bonus.will_earn) })}</p>}
      {canSplit && <>
        <div className="gs-label">{say('Разделить на гостей')}
          <div className="gs-chips">{PARTS.map((n) => <button key={n} type="button" className="gs-chip" aria-pressed={parts === n} onClick={() => setParts(n)}>{n}</button>)}</div>
        </div>
        {parts > 1 && <p className="gs-note" role="status">{shares[0] === shares[parts - 1]
          ? say('По {n} с каждого', { n: `${amount(shares[0])} ${bill.currency}` })
          : say('Первый платит {m}, остальные по {n}', { m: `${amount(shares[0])} ${bill.currency}`, n: `${amount(shares[parts - 1])} ${bill.currency}` })}</p>}
        {onSplitByDishes && <button type="button" className="gs-btn" onClick={onSplitByDishes}>{say('Разделить по блюдам')}</button>}
      </>}
    </section>
  );
};
