import React, { useState } from 'react';

/** Столбцы одной серии. extra — дополнение к подсказке, например число чеков. tick — короткая подпись под каждым столбцом. */
export const Bars = ({ rows, label, value, format, name, extra, tick, empty = 'Данных за период нет' }) => {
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
      {tick ? <div className="bo-axis bo-ticks">{rows.map((r) => <span key={label(r)}>{tick(r)}</span>)}</div>
        : <div className="bo-axis"><span>{label(rows[0])}</span>{rows.length > 1 && <span>{label(rows[rows.length - 1])}</span>}</div>}
    </div>
  );
};

/** Линии остатка по дням. series: [{ name, value, quiet }], нулевая черта видна всегда: ради неё график и нужен. */
export const Lines = ({ rows, label, series, format, name }) => {
  const [hover, setHover] = useState(null);
  if (rows.length < 2) return <p className="bo-hint">Данных за период нет</p>;
  const all = rows.flatMap((r) => series.map((s) => s.value(r)));
  const top = Math.max(0, ...all);
  const bottom = Math.min(0, ...all);
  const x = (i) => (i / (rows.length - 1)) * 100;
  const y = (v) => ((top - v) / (top - bottom || 1)) * 100;
  const pick = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    setHover(Math.min(rows.length - 1, Math.max(0, Math.round(((e.clientX - box.left) / box.width) * (rows.length - 1)))));
  };
  const step = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (move) setHover((h) => Math.min(rows.length - 1, Math.max(0, (h ?? 0) + move)));
  };
  return (
    <div>
      <div className="bo-legend">{series.map((s) => <span key={s.name} className={s.quiet ? 'quiet' : ''}><i />{s.name}</span>)}</div>
      <div className="bo-axis" style={{ margin: '0 0 6px' }}><span>{format(top)}</span></div>
      <div className="bo-lines" role="group" tabIndex={0} aria-label={`${name}. Стрелки влево и вправо переключают дни`}
        onMouseMove={pick} onClick={pick} onKeyDown={step} onMouseLeave={() => setHover(null)} onBlur={() => setHover(null)}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <line x1="0" x2="100" y1={y(0)} y2={y(0)} className="zero" />
          {series.map((s) => <polyline key={s.name} className={s.quiet ? 'quiet' : ''} points={rows.map((r, i) => `${x(i)},${y(s.value(r))}`).join(' ')} />)}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1="0" y2="100" className="cursor" />}
        </svg>
        {hover !== null && (
          <div className="bo-tip" role="status" style={{ left: `clamp(120px, ${x(hover)}%, calc(100% - 120px))` }}>
            {label(rows[hover])}{series.map((s) => <div key={s.name}>{s.name}: <b>{format(s.value(rows[hover]))}</b></div>)}
          </div>
        )}
      </div>
      <div className="bo-axis"><span>{label(rows[0])}</span>{bottom < 0 && <span>Минимум {format(bottom)}</span>}<span>{label(rows[rows.length - 1])}</span></div>
    </div>
  );
};
