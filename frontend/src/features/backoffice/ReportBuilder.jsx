import React, { useEffect, useState } from 'react';
import { Button, DataTable, Field, Input, Note, Panel, Select, useAction, useRemote } from './shared';
import { downloadCsv } from './export';
import { formatMoney, formatNumber, formatPercent } from './format';
import { keepMetrics, metricsFor } from './reportFields';

const START = { dimensions: ['waiter'], metrics: ['revenue', 'orders', 'avg_check'] };

/** Владелец сам выбирает разбивку и показатели. Список того и другого присылает сервер. */
export const ReportBuilder = ({ svc, from, to }) => {
  const [form, setForm] = useState(START);
  const [opened, setOpened] = useState(null); // сохранённый отчёт, который сейчас на экране
  const [name, setName] = useState('');
  const { data: fields, error, reload } = useRemote(() => svc.reports(), [svc]);
  const { data: result, error: failed, loading } = useRemote(() => svc.runReport({ ...form, date_from: from, date_to: to }), [svc, from, to, form]);
  const { busy, note, run } = useAction(reload);
  useEffect(() => { if (opened) setName(opened.name); }, [opened]);
  if (!fields) return <Note error={error} />;

  const setDimensions = (dimensions) => setForm({ dimensions, metrics: keepMetrics(fields, dimensions, form.metrics) });
  const toggle = (id) => {
    const metrics = form.metrics.includes(id) ? form.metrics.filter((m) => m !== id) : [...form.metrics, id];
    if (metrics.length) setForm({ ...form, metrics });
  };
  const options = (without) => fields.dimensions.filter((d) => d.id !== without).map((d) => ({ value: d.id, label: d.label }));
  const show = (value, kind) => (value === null ? '—' : kind === 'money' ? formatMoney(value, result.currency) : kind === 'percent' ? formatPercent(value) : formatNumber(value));
  const save = () => run(async () => {
    const saved = await svc.saveReport({ ...form, name });
    setOpened({ ...form, ...saved });
  }, 'Отчёт сохранён');
  const remove = () => run(async () => {
    await svc.deleteReport(opened.id);
    setOpened(null);
    setName('');
  }, 'Отчёт удалён');
  const download = () => downloadCsv(`${name.trim() || 'Отчёт'} ${from} — ${to}`, [...result.dimensions, ...result.metrics.map((m) => m.label)],
    [...result.rows.map((r) => [...r.keys, ...r.values.map((v) => (v === null ? null : Number(v)))]),
      ...(result.total ? [[...result.dimensions.map((_, i) => (i ? '' : 'Всего')), ...result.total.map((v) => (v === null ? null : Number(v)))]] : [])]);
  const rows = result ? [...(result.total ? [{ keys: ['Всего', ''], values: result.total, sum: true }] : []), ...result.rows] : [];

  return (
    <>
      {fields.saved.length > 0 && <div className="bo-row" aria-label="Сохранённые отчёты">
        {fields.saved.map((r) => <Button key={r.id} active={opened?.id === r.id} onClick={() => { setOpened(r); setForm({ dimensions: r.dimensions, metrics: r.metrics }); }}>{r.name}</Button>)}
      </div>}
      <Panel title="Что показать">
        <div className="bo" style={{ gap: 16 }}>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Строки"><Select value={form.dimensions[0]} options={options(form.dimensions[1])} onChange={(v) => setDimensions([v, ...form.dimensions.slice(1)])} /></Field>
            <Field label="Разделить ещё по"><Select value={form.dimensions[1]} placeholder="Не делить" options={options(form.dimensions[0])} onChange={(v) => setDimensions(v ? [form.dimensions[0], v] : [form.dimensions[0]])} /></Field>
          </div>
          <div className="bo-row" role="group" aria-label="Показатели">
            {metricsFor(fields, form.dimensions).map((m) => <label className="bo-check" key={m.id} style={{ minHeight: 40 }}>
              <input type="checkbox" checked={form.metrics.includes(m.id)} onChange={() => toggle(m.id)} />{m.label}</label>)}
          </div>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Название"><Input value={name} onChange={setName} maxLength={80} placeholder="Официанты по дням недели" /></Field>
            <Button kind="primary" disabled={busy || !name.trim()} onClick={save}>Сохранить отчёт</Button>
            {opened && <Button kind="danger" disabled={busy} onClick={remove}>Удалить «{opened.name}»</Button>}
          </div>
        </div>
      </Panel>
      <Note note={note} error={failed || error} />
      {result && <Panel title={opened?.name || 'Результат'} actions={<Button disabled={loading || !result.rows.length} onClick={download}>Скачать для Excel</Button>}>
        {result.row_count > result.rows.length && <p className="bo-hint" style={{ marginBottom: 10 }}>Показаны первые {formatNumber(result.rows.length)} строк из {formatNumber(result.row_count)}. Возьмите период короче, чтобы увидеть всё.</p>}
        <DataTable rows={rows} rowKey={() => null} empty="Закрытых счетов за период нет" columns={[
          ...result.dimensions.map((title, i) => ({ title, render: (r) => (r.sum ? <strong>{r.keys[i]}</strong> : r.keys[i]) })),
          ...result.metrics.map((m, i) => ({ title: m.label, num: true, render: (r) => (r.sum ? <strong>{show(r.values[i], m.kind)}</strong> : show(r.values[i], m.kind)) }))]} />
      </Panel>}
    </>
  );
};
