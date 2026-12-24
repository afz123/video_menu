import React, { useState } from 'react';
import { Button, DataTable, Field, Input, Note, Panel, Stat, Tag, useAction, useRemote } from './shared';
import { formatMoney, formatPercent, parseAmount, toISODate } from './format';

const TONE = { critical: ['Больше плана', 'critical'], warning: ['Отстаёт от графика', 'warning'], good: ['По плану', 'good'] };
const INCOME = ['revenue', 'other_income'];

const toneTag = (row) => {
  if (!row.tone) return '—';
  const [label, tone] = TONE[row.tone];
  return <Tag tone={tone}>{row.tone === 'warning' && !INCOME.includes(row.kind) ? 'Расходуется быстрее' : label}</Tag>;
};

/** План на месяц против факта. Итоги и отставание считает сервер. */
export const BudgetView = ({ svc }) => {
  const [month, setMonth] = useState(() => toISODate(new Date()).slice(0, 7));
  const [form, setForm] = useState(null);
  const { data, error, reload } = useRemote(() => svc.budget(`${month}-01`), [svc, month]);
  const { busy, note, run } = useAction(reload);
  const money = (v) => formatMoney(v, data?.currency);
  const fill = (key) => setForm(Object.fromEntries(data.lines.map((l) => [l.line, l[key] ? String(l[key]) : ''])));
  const save = () => run(async () => {
    const lines = Object.entries(form).map(([line, raw]) => {
      const amount = parseAmount(raw);
      if (String(raw).trim() && !(amount >= 0)) throw new Error(`Проверьте сумму: ${data.lines.find((l) => l.line === line).name}`);
      return { line, amount };
    });
    await svc.saveBudget({ month: `${month}-01`, lines });
    setForm(null);
  }, 'План сохранён');

  return (
    <>
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <div style={{ width: 200 }}><Field label="Месяц"><Input type="month" value={month} onChange={(v) => { if (v) { setMonth(v); setForm(null); } }} /></Field></div>
        {data && !form && <Button kind="primary" onClick={() => fill('plan')}>{data.has_plan ? 'Изменить план' : 'Составить план'}</Button>}
        {form && <>
          <Button kind="primary" disabled={busy} onClick={save}>Сохранить план</Button>
          <Button onClick={() => fill('previous_plan')}>Взять план прошлого месяца</Button>
          <Button onClick={() => fill('previous_fact')}>Взять факт прошлого месяца</Button>
          <Button onClick={() => setForm(null)}>Отменить</Button>
        </>}
      </div>
      <Note error={error} note={note} />
      {data && <>
        <div className="bo-stats">
          <Stat label="Прибыль по плану" value={data.has_plan ? money(data.profit_plan) : '—'} />
          <Stat label="Прибыль по факту" value={money(data.profit_fact)} />
          <Stat label="Прошло дней месяца" value={formatPercent(data.elapsed_percent)} />
        </div>
        <Panel title="План и факт">
          <DataTable rows={data.lines} rowKey={(l) => l.line} columns={[
            { title: 'Статья', render: (l) => l.name },
            { title: 'План', num: true, render: (l) => (form
              ? <Input value={form[l.line]} inputMode="decimal" aria-label={`План: ${l.name}`} style={{ width: 140, textAlign: 'right' }} onChange={(v) => setForm({ ...form, [l.line]: v })} />
              : money(l.plan)) },
            { title: 'Факт', num: true, render: (l) => money(l.fact) },
            { title: 'Выполнено', num: true, render: (l) => formatPercent(l.percent) },
            { title: '', render: (l) => (l.plan ? <span className="bo-meter" aria-hidden="true"><i className={l.tone === 'critical' ? 'critical' : ''} style={{ width: `${Math.min(100, Math.max(0, l.percent))}%` }} /><b style={{ left: `${Math.min(99, data.elapsed_percent)}%` }} /></span> : null) },
            { title: 'Состояние', render: toneTag }]} />
          <p className="bo-hint" style={{ marginTop: 10 }}>Белая риска показывает, какая часть месяца прошла. Аренду и другие постоянные расходы с ней не сверяем: их платят один раз.</p>
        </Panel>
      </>}
    </>
  );
};
