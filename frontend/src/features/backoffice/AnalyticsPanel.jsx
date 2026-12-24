import React, { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle, Info, XCircle } from 'lucide-react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, Note, Panel, Select, Stat, Switcher, Tag, useAction, usePeriod, useRemote } from './shared';
import { Bars } from './charts';
import { DeepView } from './DeepViews';
import { saveBlob } from './export';
import { ReportBuilder } from './ReportBuilder';
import { changePercent, formatDateTime, formatMoney, formatNumber, formatPercent, parseAmount } from './format';

const SEVERITY = {
  critical: { label: 'Срочно', tone: 'critical', icon: XCircle }, warning: { label: 'Внимание', tone: 'warning', icon: AlertTriangle },
  good: { label: 'Хорошо', tone: 'good', icon: CheckCircle }, info: { label: 'Идея', tone: '', icon: Info }
};
const MENU_CLASS = {
  star: ['Звезда', 'good'], workhorse: ['Рабочая лошадка', ''], puzzle: ['Загадка', 'warning'], dog: ['Слабое звено', 'critical']
};

const Shares = ({ rows, name, value, format }) => {
  const max = Math.max(...rows.map(value), 0);
  return rows.length ? rows.map((r) => (
    <div className="bo-hbar" key={name(r)}><span>{name(r)}</span><i style={{ width: `${max > 0 ? Math.max(0, (value(r) / max) * 100) : 0}%` }} /><span>{format(value(r))}</span></div>
  )) : <p className="bo-hint">Данных за период нет</p>;
};

const SETTINGS = [
  ['timezone', 'Часовой пояс', 'text'], ['day_start_hour', 'Учётный день начинается в, час', 'number'],
  ['target_food_cost_percent', 'Целевой фудкост, %', 'number'], ['target_labour_percent', 'Целевая зарплата, % выручки', 'number'], ['price_growth_alert_percent', 'Сообщать о росте цен от, %', 'number'],
  ['cancel_alert_percent', 'Сообщать об отменах от, % оборота', 'number'], ['default_cook_minutes', 'Норматив блюда по умолчанию, минут', 'number'],
  ['purchase_cover_days', 'Закупать с запасом на, дней', 'number'], ['expiry_alert_days', 'Предупреждать о сроке годности за, дней', 'number']
];

const SettingsForm = ({ svc, onSaved }) => {
  const [form, setForm] = useState(null);
  const loaded = useRemote(async () => { const s = await svc.settings(); setForm(s); return s; }, [svc]);
  const { busy, note, run } = useAction(onSaved);
  // Склады видит не каждый, кому открыты параметры: тогда поля просто нет
  const { data: warehouses } = useRemote(() => svc.warehouses().catch(() => []), [svc]);
  if (!form) return <Note error={loaded.error} />;
  return (
    <Panel title="Параметры учёта">
      <Note note={note} />
      <div className="bo" style={{ gap: 12 }}>
        <div className="bo-row" style={{ alignItems: 'flex-end' }}>{SETTINGS.map(([key, label, type]) => <Field key={key} label={label}><Input type={type} value={form[key]} onChange={(v) => setForm({ ...form, [key]: v })} /></Field>)}</div>
        <label className="bo-check"><input type="checkbox" checked={form.auto_stop_list} onChange={(e) => setForm({ ...form, auto_stop_list: e.target.checked })} />Ставить блюдо на стоп, когда продуктов не хватает на порцию</label>
        <p className="bo-hint">Цеха кухни</p>
        {form.kitchen_stations.map((s, i) => (
          <div className="bo-row" key={i} style={{ alignItems: 'flex-end' }}>
            {[['code', 'Код'], ['name', 'Название']].map(([key, label]) => (
              <Field key={key} label={label}><Input value={s[key]} onChange={(v) => setForm({ ...form, kitchen_stations: form.kitchen_stations.map((x, j) => (j === i ? { ...x, [key]: v } : x)) })} /></Field>
            ))}
            {warehouses?.length > 1 && <Field label="Списывать со склада"><Select value={s.warehouse_id} placeholder="Основной" options={warehouses.map((w) => ({ value: w.id, label: w.name }))}
              onChange={(v) => setForm({ ...form, kitchen_stations: form.kitchen_stations.map((x, j) => (j === i ? { ...x, warehouse_id: v ? Number(v) : null } : x)) })} /></Field>}
            <Button kind="danger" onClick={() => setForm({ ...form, kitchen_stations: form.kitchen_stations.filter((_, j) => j !== i) })}>Убрать</Button>
          </div>
        ))}
        <div className="bo-row">
          <Button onClick={() => setForm({ ...form, kitchen_stations: [...form.kitchen_stations, { code: '', name: '' }] })}>Добавить цех</Button>
          <Button kind="primary" disabled={busy} onClick={() => run(() => svc.saveSettings(Object.fromEntries(Object.entries(form).map(([k, v]) =>
            [k, SETTINGS.find((s) => s[0] === k)?.[2] === 'number' ? parseAmount(v) : v]))), 'Параметры сохранены')}>Сохранить</Button>
        </div>
      </div>
    </Panel>
  );
};

export const AnalyticsPanel = ({ slug, can = () => true, ui = {}, restaurantName }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const { from, to, control } = usePeriod('this_month');
  const [view, setView] = useState('summary');
  const { data, error, reload } = useRemote(() => svc.dashboard(from, to), [svc, from, to]);
  const money = (v) => formatMoney(v, data?.currency);
  const delta = (key) => {
    const change = data && changePercent(data.totals[key], data.previous[key]);
    return change === null ? 'Нет данных для сравнения' : `${change > 0 ? '+' : ''}${formatNumber(change, 1)}% к прошлому периоду`;
  };
  const { busy, note, run } = useAction();
  const deep = ui.show_deep_analytics !== false;
  const exportAll = () => run(async () => saveBlob(await svc.exportAll(from, to), `${restaurantName || slug} ${from} — ${to}.xlsx`), 'Файл со всеми отчётами скачан');
  const station = (code) => data.stations.find((s) => s.code === code)?.name || 'Цех не указан';
  const day = (d) => d.date.split('-').reverse().slice(0, 2).join('.');

  return (
    <div className="bo">
      {control}
      <div className="bo-row bo-between">
      <Switcher value={view} onChange={setView} items={[{ id: 'summary', label: 'Сводка' }, { id: 'menu', label: 'Меню' }, deep && { id: 'hall', label: 'Зал и гости' },
        deep && { id: 'stock', label: 'Расход сырья' }, { id: 'team', label: 'Команда и кухня' }, ui.show_report_builder !== false && { id: 'own', label: 'Свой отчёт' }, can('manage_settings') && { id: 'settings', label: 'Параметры' }].filter(Boolean)} />
      {ui.show_export_all !== false && <Button disabled={busy} onClick={exportAll}>{busy ? 'Собираем файл…' : 'Скачать все отчёты, Excel'}</Button>}
      </div>
      <Note error={error} note={note} />
      {deep && ['hall', 'stock'].includes(view) && <DeepView key={view} part={view} svc={svc} from={from} to={to} />}
      {view === 'own' && <ReportBuilder svc={svc} from={from} to={to} />}
      {view === 'settings' && <SettingsForm svc={svc} onSaved={reload} />}
      {data && view === 'summary' && <>
        <div className="bo-stats">
          <Stat label="Выручка" value={money(data.totals.revenue)} note={delta('revenue')} />
          <Stat label="Чистая прибыль" value={money(data.pnl.net_profit)} note={`Рентабельность ${formatPercent(data.pnl.net_margin_percent)}`} />
          <Stat label="Фудкост" value={formatPercent(data.pnl.food_cost_percent)} note={`Себестоимость ${money(data.pnl.cogs)}`} />
          <Stat label="Зарплата" value={formatPercent(data.pnl.labour_percent)} note={`${money(data.pnl.payroll)}, доля выручки`} />
          <Stat label="Прайм-кост" value={formatPercent(data.pnl.prime_cost_percent)} note="Сырьё и зарплата вместе" />
          <Stat label="Точка безубыточности" value={money(data.pnl.break_even)} note={data.pnl.break_even === null ? 'Нужны продажи и постоянные расходы' : data.totals.revenue >= data.pnl.break_even ? 'Порог пройден' : `Осталось ${money(data.pnl.break_even - data.totals.revenue)}`} />
          <Stat label="Средний чек" value={money(data.totals.avg_check)} note={delta('avg_check')} />
          <Stat label="Чеков" value={data.totals.orders} note={delta('orders')} />
          <Stat label="Гостей" value={data.totals.guests} note={`На гостя ${money(data.totals.revenue_per_guest)}`} />
        </div>
        <Panel title="Что требует внимания">
          {data.insights.length === 0 && <p className="bo-hint">Отклонений за период не найдено.</p>}
          {data.insights.map((i) => {
            const s = SEVERITY[i.severity];
            const Icon = s.icon;
            return (
              <div className="bo-insight" key={i.title}>
                <div><div className="bo-row"><Tag tone={s.tone}><Icon size={13} />{s.label}</Tag><span className="bo-hint">{i.area}</span></div><p>{i.title}</p><span className="bo-hint">{i.action}</span></div>
                {i.impact !== null && <b style={{ whiteSpace: 'nowrap' }}>{money(i.impact)}</b>}
              </div>
            );
          })}
        </Panel>
        <div className="bo-grid">
          <Panel title="Выручка по дням"><Bars name="Выручка по дням" rows={data.by_day} label={day} value={(d) => d.revenue} format={money} extra={(d) => `, чеков ${d.orders}`} empty="Продаж за период нет" /></Panel>
          <Panel title="Выручка по часам открытия счёта"><Bars name="Выручка по часам" rows={data.by_hour.length ? data.by_hour : []} label={(h) => `${h.hour}:00`} value={(h) => h.revenue} format={money} extra={(h) => `, чеков ${h.orders}`} empty="Продаж за период нет" /></Panel>
          <Panel title="Разделы меню"><Shares rows={data.by_category} name={(c) => c.category} value={(c) => c.revenue} format={money} />
            {data.revenue_parts.length > 1 && <div style={{ marginTop: 12 }}>
              {data.revenue_parts.map((p) => <div className="bo-total" key={p.name}><span>{p.name}</span><span>{money(p.amount)}</span></div>)}
              <div className="bo-total" style={{ color: 'var(--text-main)', fontWeight: 600 }}><span>Выручка</span><span>{money(data.totals.revenue)}</span></div>
            </div>}</Panel>
          <Panel title="Способы оплаты, с чаевыми"><Shares rows={data.payments} name={(p) => p.method} value={(p) => p.amount} format={money} /></Panel>
        </div>
      </>}
      {data && view === 'menu' && <>
        <Panel title="Продажи и маржа блюд">
          <p className="bo-hint" style={{ marginBottom: 10 }}>ABC показывает вклад в выручку. Роль сочетает популярность и заработок с порции, она считается только для блюд с полной себестоимостью.</p>
          <DataTable rows={data.dishes} rowKey={(d) => d.dish_id ?? 'other'} empty="Продаж за период нет" columns={[
            { title: 'Блюдо', render: (d) => d.name }, { title: 'ABC', render: (d) => d.abc },
            { title: 'Роль', render: (d) => (d.menu_class ? <Tag tone={MENU_CLASS[d.menu_class][1]}>{MENU_CLASS[d.menu_class][0]}</Tag> : '—') },
            { title: 'Продано', num: true, render: (d) => d.quantity }, { title: 'Выручка', num: true, render: (d) => money(d.revenue) },
            { title: 'Себестоимость', num: true, render: (d) => money(d.cost) }, { title: 'Прибыль', num: true, render: (d) => money(d.profit) },
            { title: 'Фудкост', num: true, render: (d) => formatPercent(d.food_cost_percent) }]} />
        </Panel>
        {deep && <DeepView part="modifiers" svc={svc} from={from} to={to} />}
      </>}
      {data && view === 'team' && <div className="bo-grid">
        <Panel title="Официанты"><DataTable rows={data.by_waiter} rowKey={(w) => w.waiter} empty="Закрытых счетов нет" columns={[
          { title: 'Сотрудник', render: (w) => w.waiter }, { title: 'Чеков', num: true, render: (w) => w.orders }, { title: 'Средний чек', num: true, render: (w) => money(w.avg_check) },
          { title: 'Выручка', num: true, render: (w) => money(w.revenue) }, { title: 'Чаевые', num: true, render: (w) => money(w.tips) }]} /></Panel>
        <Panel title="Скорость кухни"><DataTable rows={data.kitchen} rowKey={(k) => k.station || 'none'} empty="Повара ещё не отмечали готовность на экране кухни" columns={[
          { title: 'Цех', render: (k) => station(k.station) }, { title: 'Блюд', num: true, render: (k) => k.items },
          { title: 'В среднем', num: true, render: (k) => `${formatNumber(k.avg_minutes, 1)} мин` }, { title: 'Дольше норматива', num: true, render: (k) => formatPercent(k.late_percent) }]} /></Panel>
        <Panel title={`Отменённые позиции, ${money(data.cancellations.amount)}`}><DataTable rows={data.cancellations.items} rowKey={() => null} empty="Отмен не было" columns={[
          { title: 'Когда', render: (c) => formatDateTime(c.created_at) }, { title: 'Позиция', render: (c) => `${c.quantity} × ${c.name}` }, { title: 'Причина', render: (c) => c.reason || '—' },
          { title: 'Кто', render: (c) => c.user || '—' }, { title: 'Сумма', num: true, render: (c) => money(c.amount) }]} /></Panel>
      </div>}
    </div>
  );
};
