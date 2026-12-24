import React, { useEffect, useRef, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import { createSendKey } from '../../services/sendKey';
import { deliveryOptions, deliveryStatusText, deliveryTotals, missingField, TEXT } from './deliveryCheckout';

const STATUS_POLL_MS = 10000;
const tokenKey = (slug) => `guest_delivery_${slug}`;

const readToken = (slug) => { try { return localStorage.getItem(tokenKey(slug)); } catch (_) { return null; } };
const writeToken = (slug, token) => {
  try { if (token) localStorage.setItem(tokenKey(slug), token); else localStorage.removeItem(tokenKey(slug)); } catch (_) { /* приватный режим: статус просто не сохранится */ }
};

/** Условия доставки ресторана и ключ текущего заказа гостя. */
export const useDelivery = (slug, enabled) => {
  const [config, setConfig] = useState(null);
  const [token, setTokenState] = useState(() => (enabled ? readToken(slug) : null));
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    menuService.getDeliveryConfig(slug).then((c) => alive && setConfig(c)).catch(() => alive && setConfig(null));
    return () => { alive = false; };
  }, [slug, enabled]);
  const setToken = (value) => { writeToken(slug, value); setTokenState(value); };
  const kinds = [config?.delivery_enabled && 'DELIVERY', config?.pickup_enabled && 'PICKUP'].filter(Boolean);
  return { config, kinds, token, setToken };
};

const box = { width: '100%', minHeight: '44px', padding: '10px 12px', borderRadius: '10px', border: '1px solid rgba(255,255,255,0.18)', background: 'rgba(0,0,0,0.35)', color: '#fff', fontSize: '16px', colorScheme: 'dark' };
const button = { minHeight: '44px', borderRadius: '12px', padding: '10px 14px', fontWeight: 700, fontSize: '14px', cursor: 'pointer' };

export const DeliverySwitch = ({ kinds, value, onChange }) => {
  const { t } = useLanguage();
  return (
    <div style={{ display: 'grid', gridTemplateColumns: `repeat(${kinds.length + 1}, 1fr)`, gap: '8px', marginBottom: '14px' }}>
      {['HALL', ...kinds].map((kind) => (
        <button key={kind} type="button" aria-pressed={value === kind} onClick={() => onChange(kind)} style={{
          ...button, padding: '8px', background: value === kind ? 'rgba(212, 175, 55, 0.16)' : 'transparent',
          border: `1px solid ${value === kind ? 'var(--accent-gold)' : 'rgba(255,255,255,0.15)'}`, color: value === kind ? 'var(--accent-gold)' : '#fff'
        }}>{t(TEXT[kind])}</button>
      ))}
    </div>
  );
};

export const DeliveryCheckout = ({ slug, kind, config, cartItems, currency, onSent }) => {
  const { t } = useLanguage();
  const [form, setForm] = useState({ guest_name: '', guest_phone: '', address: '', due_time: '', comment: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const totals = deliveryTotals(cartItems, config, kind);
  const sendKey = useRef(null);
  if (!sendKey.current) sendKey.current = createSendKey();
  const field = (key, props = {}) => (
    <label style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px', color: 'var(--text-muted)' }}>
      {t(TEXT[key])}
      <input value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} style={box} {...props} />
    </label>
  );
  const row = (label, value, strong) => (
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: strong ? '18px' : '14px', fontWeight: strong ? 700 : 400, color: strong ? '#fff' : 'var(--text-muted)' }}>
      <span>{label}</span><span>{value.toFixed(2).replace(/\.00$/, '')} {currency}</span>
    </div>
  );
  const send = async () => {
    const missing = missingField(form, kind);
    if (missing) { setError(`${t(TEXT.fill)}: ${t(TEXT[missing]).toLowerCase()}`); return; }
    setBusy(true);
    setError(null);
    try {
      const data = {
        kind, guest_name: form.guest_name.trim(), guest_phone: form.guest_phone.trim(),
        address: kind === 'DELIVERY' ? form.address.trim() : null, comment: form.comment.trim() || null, due_time: form.due_time || null,
        items: cartItems.map((i) => ({ dish_id: i.dish.id, quantity: i.quantity || 1, options: deliveryOptions(i.chosenOptions), comment: i.comment || null }))
      };
      const order = await menuService.createDeliveryOrder(slug, { ...data, client_key: sendKey.current.of(data) });
      sendKey.current.reset();
      onSent(order);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', borderTop: '1px solid rgba(255,255,255,0.1)', paddingTop: '12px' }}>
      {field('guest_name', { autoComplete: 'name', maxLength: 128 })}
      {field('guest_phone', { type: 'tel', autoComplete: 'tel', maxLength: 32 })}
      {kind === 'DELIVERY' && field('address', { autoComplete: 'street-address', maxLength: 256 })}
      {field('due_time', { type: 'time' })}
      {field('comment', { maxLength: 500 })}
      {row(t(TEXT.dishes), totals.items)}
      {kind === 'DELIVERY' && row(t(TEXT.fee), totals.fee)}
      {row(t(TEXT.total), totals.total, true)}
      {totals.short > 0 && <p style={{ color: '#fcd34d', fontSize: '14px', margin: 0 }}>{t(TEXT.minimum)}: {config.delivery_min_total} {currency}</p>}
      {error && <p role="alert" style={{ color: '#fecaca', background: 'rgba(239,68,68,0.16)', padding: '10px 12px', borderRadius: '10px', fontSize: '14px', margin: 0 }}>{error}</p>}
      <button type="button" disabled={busy || totals.short > 0} onClick={send}
        style={{ ...button, border: 'none', background: 'var(--accent-gold)', color: '#09090b', opacity: busy || totals.short > 0 ? 0.5 : 1 }}>{t(busy ? TEXT.sending : TEXT.send)}</button>
      <p style={{ fontSize: '13px', color: 'var(--text-muted)', margin: 0 }}>{t(TEXT.confirm)}</p>
    </div>
  );
};

/** Где заказ сейчас. Ключ хранится в браузере гостя, имя и адрес — нет. */
export const DeliveryStatus = ({ token, currency, onClear }) => {
  const { t } = useLanguage();
  const [order, setOrder] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => menuService.getDeliveryStatus(token).then((o) => alive && setOrder(o)).catch((e) => { if (alive && e.status === 404) onClear(); });
    load();
    const timer = setInterval(load, STATUS_POLL_MS);
    return () => { alive = false; clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
  if (!order) return null;
  const finished = ['DONE', 'CANCELLED'].includes(order.status);
  return (
    <div role="status" style={{ border: '1px solid rgba(212,175,55,0.35)', borderRadius: '14px', padding: '14px 16px', marginBottom: '14px', color: '#fff', textAlign: 'left' }}>
      <div style={{ fontSize: '13px', color: 'var(--text-muted)' }}>{t(TEXT[order.kind])} №{order.id}, {order.total} {currency}</div>
      <div style={{ fontSize: '17px', fontWeight: 700, margin: '4px 0' }}>{t(deliveryStatusText(order))}</div>
      {order.cancel_reason && <div style={{ fontSize: '14px' }}>{order.cancel_reason}</div>}
      {finished && <button type="button" onClick={onClear} style={{ ...button, marginTop: '8px', background: 'transparent', border: '1px solid rgba(255,255,255,0.2)', color: '#fff' }}>{t(TEXT.hide)}</button>}
    </div>
  );
};
