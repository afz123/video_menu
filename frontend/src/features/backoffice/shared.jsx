import React, { useCallback, useEffect, useRef, useState } from 'react';
import './backoffice.css';
import { PERIODS, periodRange } from './format';

/** Загрузка данных с перезапросом. Ответ на устаревший запрос отбрасывается. */
export const useRemote = (loader, deps) => {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const ticket = useRef(0);
  const reload = useCallback(async () => {
    const own = ++ticket.current;
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await loader();
      if (own === ticket.current) setState({ data, error: null, loading: false });
    } catch (err) {
      if (own === ticket.current) setState((s) => ({ ...s, error: err.message, loading: false }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    reload();
    return () => { ticket.current += 1; };
  }, [reload]);
  return { ...state, reload };
};

/** Действие с защитой от двойного нажатия и показом ошибки сервера. */
export const useAction = (after) => {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const lock = useRef(false);
  const run = async (action, success) => {
    if (lock.current) return undefined;
    lock.current = true;
    setBusy(true);
    setNote(null);
    try {
      const result = await action();
      if (success) setNote({ ok: true, text: typeof success === 'function' ? success(result) : success });
      if (after) await after(result);
      return result ?? true;
    } catch (err) {
      setNote({ ok: false, text: err.message });
      return undefined;
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  return { busy, note, run };
};

export const Note = ({ note, error }) => {
  const text = error || note?.text;
  return text ? <div className={`bo-note ${!error && note?.ok ? 'ok' : ''}`} role="status">{text}</div> : null;
};

export const Panel = ({ title, actions, children }) => (
  <section className="bo-panel">
    {(title || actions) && <header><h3>{title}</h3><div className="bo-row">{actions}</div></header>}
    {children}
  </section>
);

export const Field = ({ label, children }) => <label className="bo-field"><span>{label}</span>{children}</label>;

export const Input = ({ value, onChange, ...rest }) => (
  <input className="bo-input" value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest} />
);

export const Select = ({ value, onChange, options, placeholder, ...rest }) => (
  <select className="bo-input" value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest}>
    {placeholder !== undefined && <option value="">{placeholder}</option>}
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
);

export const Button = ({ kind = '', small, active, ...rest }) => (
  <button type="button" className={`bo-btn ${kind} ${small ? 'small' : ''} ${active ? 'active' : ''}`} {...rest} />
);

export const Tag = ({ tone = '', children }) => <span className={`bo-tag ${tone}`}>{children}</span>;

export const Stat = ({ label, value, note }) => (
  <div className="bo-stat"><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>
);

/** columns: [{ title, render, num }] */
export const DataTable = ({ columns, rows, empty = 'Пока пусто', rowKey = (r) => r.id, onRow, isOff }) => (
  rows?.length ? (
    <div className="bo-scroll">
      <table className="bo-table">
        <thead><tr>{columns.map((c, i) => <th key={i} className={c.num ? 'num' : ''}>{c.title}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey(r) ?? i} className={`${onRow ? 'click' : ''} ${isOff?.(r) ? 'off' : ''}`} onClick={onRow ? () => onRow(r) : undefined}>
              {columns.map((c, j) => <td key={j} className={c.num ? 'num' : ''}>{c.render(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : <p className="bo-hint">{empty}</p>
);

export const Switcher = ({ items, value, onChange }) => (
  <div className="bo-row">
    {items.map((i) => <Button key={i.id} active={i.id === value} onClick={() => onChange(i.id)}>{i.label}</Button>)}
  </div>
);

export const usePeriod = (initial = 'week') => {
  const [id, setId] = useState(initial);
  const [range, setRange] = useState(() => periodRange(initial));
  const control = (
    <div className="bo-row">
      {PERIODS.map((p) => (
        <Button key={p.id} active={p.id === id} onClick={() => { setId(p.id); setRange(periodRange(p.id)); }}>{p.label}</Button>
      ))}
      {['from', 'to'].map((key) => (
        <input
          key={key} type="date" className="bo-input" style={{ width: 'auto' }} value={range[key]}
          aria-label={key === 'from' ? 'Начало периода' : 'Конец периода'}
          onChange={(e) => {
            const value = e.target.value;
            if (!value) return;
            setId('custom');
            // Границы не могут пересечься: сдвигаем вторую дату вслед за первой
            setRange((r) => (key === 'from'
              ? { from: value, to: r.to < value ? value : r.to }
              : { from: r.from > value ? value : r.from, to: value }));
          }}
        />
      ))}
    </div>
  );
  return { ...range, control };
};

/** Редактор строк «товар — количество — цена», общий для документов, заявок и техкарт. */
export const LinesEditor = ({ ingredients, lines, onChange, withPrice, withExpiry, withDefect, options, quantityLabel = 'Количество' }) => {
  const update = (i, patch) => onChange(lines.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  return (
    <div className="bo" style={{ gap: 10 }}>
      {lines.map((line, i) => {
        const item = ingredients.find((x) => String(x.id) === String(line.ingredient_id));
        return (
          <div className="bo-row" key={line.key} style={{ alignItems: 'flex-end' }}>
            <Field label="Товар">
              <Select
                value={line.ingredient_id} placeholder="Выберите"
                options={ingredients.map((x) => ({ value: x.id, label: x.name }))}
                onChange={(v) => {
                  const next = ingredients.find((x) => String(x.id) === v);
                  update(i, { ingredient_id: v, ...(withPrice && !line.price && next?.avg_cost ? { price: String(next.avg_cost) } : {}) });
                }}
              />
            </Field>
            <Field label={`${quantityLabel}${item ? `, ${item.unit}` : ''}`}>
              <Input value={line.quantity} inputMode="decimal" onChange={(v) => update(i, { quantity: v })} />
            </Field>
            {withPrice && <Field label="Цена за единицу"><Input value={line.price} inputMode="decimal" onChange={(v) => update(i, { price: v })} /></Field>}
            {withExpiry && <Field label="Годен до"><Input type="date" value={line.expires_at} onChange={(v) => update(i, { expires_at: v })} /></Field>}
            {withDefect && <Field label="Брак, не принято"><Input value={line.defect_quantity} inputMode="decimal" onChange={(v) => update(i, { defect_quantity: v })} /></Field>}
            {withDefect && String(line.defect_quantity || '').trim() && <Field label="Что не так"><Input value={line.defect_reason} onChange={(v) => update(i, { defect_reason: v })} /></Field>}
            {options?.length > 0 && (
              <Field label="Когда списывать">
                <Select value={line.modifier_option} placeholder="Всегда" options={options.map((o) => ({ value: o, label: `С опцией: ${o}` }))}
                  onChange={(v) => update(i, { modifier_option: v })} />
              </Field>
            )}
            <Button kind="danger" aria-label="Удалить строку" onClick={() => onChange(lines.filter((_, j) => j !== i))}>Убрать</Button>
          </div>
        );
      })}
      <div><Button onClick={() => onChange([...lines, newLine()])}>Добавить строку</Button></div>
    </div>
  );
};

let lineKey = 0;
export const newLine = (data = {}) => ({ key: ++lineKey, ingredient_id: '', quantity: '', price: '', modifier_option: '', expires_at: '', defect_quantity: '', defect_reason: '', ...data });
