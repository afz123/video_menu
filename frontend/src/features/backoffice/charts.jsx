import React, { useState } from 'react';

/** Столбцы одной серии. extra — дополнение к подсказке, например число чеков. */
export const Bars = ({ rows, label, value, format, name, extra, empty = 'Данных за период нет' }) => {
  const [hover, setHover] = useState(null);
  const max = Math.max(...rows.map(value), 0);
  if (!max) return <p className="bo-hint">{empty}</p>;
  return (
    <div role="group" aria-label={name}>
      <div className="bo-axis" style={{ margin: '0 0 6px' }}><span>Максимум {format(max)}</span></div>
      <div className="bo-bars" onMouseLeave={() => setHover(null)}>
        {rows.map((r, i) => (
          <button type="button" className="bo-bar" key={label(r)} aria-label={`${label(r)}: ${format(value(r))}`}
            onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
            <i style={{ height: `${Math.max(0, (value(r) / max) * 100)}%` }} />
          </button>
        ))}
        {hover !== null && rows[hover] && (
          <div className="bo-tip" style={{ left: `clamp(80px, ${((hover + 0.5) / rows.length) * 100}%, calc(100% - 80px))` }}>
            {label(rows[hover])}: <b>{format(value(rows[hover]))}</b>{extra?.(rows[hover])}
          </div>
        )}
      </div>
      <div className="bo-axis"><span>{label(rows[0])}</span>{rows.length > 1 && <span>{label(rows[rows.length - 1])}</span>}</div>
    </div>
  );
};
