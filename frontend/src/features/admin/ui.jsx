import React, { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle, X } from 'lucide-react';

/**
 * Общие элементы админки. Гостевое меню и киоск берут GlassCard и GoldButton,
 * админка — эти: плоские поверхности, один акцент, без свечения.
 */
const classes = (...list) => list.filter(Boolean).join(' ');

export const Card = ({ children, className, style, ...rest }) => (
  <div className={classes('ad-card', className)} style={style} {...rest}>{children}</div>
);

export const Button = ({ children, variant = 'primary', size = 'md', icon: Icon, className, type = 'button', ...rest }) => (
  <button type={type} className={classes('ad-btn', variant, size === 'sm' && 'small', className)} {...rest}>
    {Icon && <Icon size={16} strokeWidth={1.5} aria-hidden="true" />}
    {children}
  </button>
);

export const Switch = ({ on, onChange, label, disabled }) => (
  <button type="button" role="switch" aria-checked={Boolean(on)} aria-label={label} disabled={disabled}
    className="ad-switch" onClick={(e) => { e.stopPropagation(); onChange(!on); }}>
    <i />
  </button>
);

/** Верх страницы: чем она занимается и главные действия. Название страницы показывает шапка. */
export const PageHead = ({ children, actions }) => (
  <div className="ad-head">
    <p>{children}</p>
    {actions && <div className="ad-row">{actions}</div>}
  </div>
);

export const SectionTitle = ({ children, hint }) => (
  <div className="ad-section">
    <h3>{children}</h3>
    {hint && <p>{hint}</p>}
  </div>
);

/** Переключатель вида или фильтра: [{ id, label, count }] */
export const Segments = ({ items, value, onChange, label }) => (
  <div className="ad-segments" role="group" aria-label={label}>
    {items.map((item) => (
      <button key={item.id} type="button" aria-pressed={value === item.id} onClick={() => onChange(item.id)}>
        {item.label}
        {item.count !== undefined && <small>{item.count}</small>}
      </button>
    ))}
  </div>
);

export const Empty = ({ title, children }) => (
  <div className="ad-empty">
    <b>{title}</b>
    {children}
  </div>
);

export const Banner = ({ kind = 'bad', children }) => {
  const Icon = kind === 'good' ? CheckCircle : AlertCircle;
  return (
    <div className={classes('ad-banner', kind)} role={kind === 'bad' ? 'alert' : 'status'}>
      <Icon size={16} strokeWidth={1.5} aria-hidden="true" />
      <span>{children}</span>
    </div>
  );
};

let showToast = null;

/** Сообщение внутри страницы вместо системного alert(): не блокирует работу. */
export const notify = (text, kind = 'bad') => {
  if (showToast) showToast({ text: String(text), kind, id: Date.now() + Math.random() });
  else window.alert(text);
};

const TOAST_MS = { good: 4000, bad: 9000 };

export const Toaster = () => {
  const [items, setItems] = useState([]);
  const drop = (id) => setItems((list) => list.filter((item) => item.id !== id));

  useEffect(() => {
    const timers = new Set();
    showToast = (toast) => {
      setItems((list) => [...list.slice(-2), toast]);
      const timer = setTimeout(() => { timers.delete(timer); drop(toast.id); }, TOAST_MS[toast.kind] || TOAST_MS.bad);
      timers.add(timer);
    };
    return () => { showToast = null; timers.forEach(clearTimeout); };
  }, []);

  return (
    <div className="ad-toasts" aria-live="polite">
      {items.map((item) => (
        <div key={item.id} className={classes('ad-toast', item.kind)}>
          <span>{item.text}</span>
          <button type="button" className="ad-icon" onClick={() => drop(item.id)} aria-label="Закрыть сообщение"><X size={16} strokeWidth={1.5} /></button>
        </div>
      ))}
    </div>
  );
};
