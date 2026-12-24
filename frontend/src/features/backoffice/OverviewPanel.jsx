import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowDown, ArrowUp, CheckCircle, Circle, Info, Lock, Settings, XCircle } from 'lucide-react';
import { backofficeService } from '../../services/backofficeService';
import { Bars } from './charts';
import { downloadCsv } from './export';
import { changePercent, formatDateTime, formatMoney, formatNumber, formatPercent } from './format';
import { ReportsPanel } from './ReportsPanel';
import { Button, DataTable, Note, Panel, Switcher, Tag, usePeriod, useRemote } from './shared';

const STATUS = {
  ok: ['Работает', 'good', CheckCircle], attention: ['Нужно внимание', 'warning', AlertTriangle],
  setup: ['Донастройте', '', Settings], off: ['Не подключён', '', Lock]
};
const SEVERITY = { critical: ['Срочно', 'critical', XCircle], warning: ['Внимание', 'warning', AlertTriangle], info: ['Совет', '', Info] };
const REFRESH_MS = 60000;

const day = (iso) => (iso ? iso.split('-').reverse().slice(0, 2).join('.') : '—');

export const formatValue = (value, kind, currency) => {
  if (value === null || value === undefined || value === '') return '—';
  switch (kind) {
    case 'money': return formatMoney(value, currency);
    case 'percent': return formatPercent(value);
    case 'minutes': return `${formatNumber(value, 1)} мин`;
    case 'rating': return `${formatNumber(value, 1)} из 5`;
    case 'date': return day(value);
    case 'datetime': return formatDateTime(value);
    case 'number': return formatNumber(value);
    default: return String(value);
  }
};

/** Изменение к прошлому периоду. Проценты сравниваются в пунктах, остальное — в процентах. */
export const changeOf = (metric) => {
  if (metric.previous === null || metric.previous === undefined || metric.value === null || metric.value === undefined) return null;
  const points = metric.kind === 'percent' || metric.kind === 'rating';
  const diff = points ? Math.round((metric.value - metric.previous) * 10) / 10 : changePercent(Number(metric.value), Number(metric.previous));
  if (diff === null || diff === 0) return null;
  const good = metric.better ? (diff > 0) === (metric.better === 'up') : null;
  return { up: diff > 0, good, text: `${formatNumber(Math.abs(diff), 1)}${points ? (metric.kind === 'percent' ? ' п.п.' : '') : '%'}` };
};

const StatusTag = ({ map, id }) => {
  const [label, tone, Icon] = map[id];
  return <Tag tone={tone}><Icon size={13} aria-hidden="true" />{label}</Tag>;
};

const Metric = ({ metric, currency }) => {
  const change = changeOf(metric);
  const Arrow = change?.up ? ArrowUp : ArrowDown;
  return (
    <div className="bo-stat">
      <span>{metric.label}</span>
      <strong>{formatValue(metric.value, metric.kind, currency)}</strong>
      {change
        ? <small className={change.good === null ? '' : change.good ? 'bo-good' : 'bo-bad'}>
          <Arrow size={12} aria-hidden="true" /> {change.up ? 'больше' : 'меньше'} на {change.text}
        </small>
        : <small>{metric.previous === null || metric.previous === undefined ? '\u00a0' : 'как в прошлом периоде'}</small>}
    </div>
  );
};

const Alerts = ({ rows, onOpen }) => rows.map((a, i) => (
  <div className="bo-insight" key={i}>
    <div>
      <StatusTag map={SEVERITY} id={a.severity} />
      <p>{a.module_title ? `${a.module_title}: ` : ''}{a.text}</p>
      {a.action && <span className="bo-hint">{a.action}</span>}
    </div>
    {onOpen && <Button small onClick={() => onOpen(a.module)}>Отчёт</Button>}
  </div>
));

const ModuleReport = ({ module, currency, period, onBack, onOpenTab, availableTabs }) => {
  const fmt = (kind) => (v) => formatValue(v, kind, currency);
  const exportTable = (t) => downloadCsv(`${module.title}, ${t.title}, ${period.from} — ${period.to}`,
    t.columns.map((c) => c.title), t.rows.map((r) => r.map((v, i) => (t.columns[i].kind === 'datetime' ? formatDateTime(v) : v))));
  const missing = module.setup.filter((s) => !s.done);
  return (
    <>
      <div className="bo-row bo-between">
        <div className="bo-row">
          <Button onClick={onBack}>Все модули</Button>
          <h2 className="bo-title">{module.title}</h2>
          <StatusTag map={STATUS} id={module.status} />
        </div>
        {availableTabs.includes(module.tab) && <Button kind="primary" onClick={() => onOpenTab(module.tab)}>Открыть раздел</Button>}
      </div>
      <p className="bo-hint">{module.about}</p>
      <div className="bo-stats">{module.metrics.map((m) => <Metric key={m.label} metric={m} currency={currency} />)}</div>
      {module.alerts.length > 0 && <Panel title="Что требует внимания"><Alerts rows={module.alerts} /></Panel>}
      {missing.length > 0 && (
        <Panel title={`Настройка: готово ${module.setup.length - missing.length} из ${module.setup.length}`}>
          {module.setup.map((s) => (
            <div className="bo-step" key={s.title}>
              {s.done ? <CheckCircle size={16} className="bo-good" aria-label="Готово" /> : <Circle size={16} aria-label="Не сделано" />}
              <span>{s.title}</span>
            </div>
          ))}
        </Panel>
      )}
      {module.series && (
        <Panel title={module.series.title}>
          <Bars name={module.series.title} rows={module.series.points} label={(p) => day(p.date)} value={(p) => Number(p.value)} format={fmt(module.series.kind)} />
        </Panel>
      )}
      <div className="bo-grid">
        {module.tables.map((t) => (
          <Panel key={t.title} title={t.title} actions={<Button small onClick={() => exportTable(t)}>Скачать для Excel</Button>}>
            <DataTable rows={t.rows} rowKey={() => undefined} columns={t.columns.map((c, i) => ({
              title: c.title, num: !['text', 'date', 'datetime'].includes(c.kind), render: (r) => fmt(c.kind)(r[i])
            }))} />
          </Panel>
        ))}
      </div>
      {module.tables.length === 0 && <p className="bo-hint">Подробные таблицы появятся, когда за период будут данные.</p>}
    </>
  );
};

const Branches = ({ svc, from, to }) => {
  const { data, error } = useRemote(() => svc.branches(from, to), [svc, from, to]);
  const sums = [
    ['Выручка', 'revenue', 'money'], ['Прошлый период', 'revenue_previous', 'money'], ['Чистая прибыль', 'net_profit', 'money'],
    ['Фудкост', 'food_cost_percent', 'percent'], ['Счетов', 'orders', 'number'], ['Средний чек', 'avg_check', 'money'],
    ['Заказов с телефона', 'guest_orders', 'number'], ['Броней', 'bookings', 'number'], ['Оценка', 'rating', 'rating']
  ];
  return (
    <Panel title="Филиалы за период" actions={data?.length > 0 && <Button small onClick={() => downloadCsv(`Филиалы ${from} — ${to}`,
      ['Филиал', 'Валюта', ...sums.map(([t]) => t)], data.map((r) => [r.name, r.currency, ...sums.map(([, k]) => r[k])]))}>Скачать для Excel</Button>}>
      <Note error={error} />
      <DataTable rows={data || []} rowKey={(r) => r.slug} columns={[{ title: 'Филиал', render: (r) => r.name },
        ...sums.map(([title, key, kind]) => ({ title, num: true, render: (r) => formatValue(r[key], kind, r.currency) }))]} />
      <p className="bo-hint">Выручка и прибыль есть у филиалов с подключённой кассой. Суммы не складываются: валюты могут отличаться.</p>
    </Panel>
  );
};

/** Что ещё не настроено во всех подключённых модулях. Когда всё готово, блок исчезает. */
const LaunchSteps = ({ modules, onOpenTab, availableTabs }) => {
  const enabled = modules.filter((m) => m.enabled);
  const total = enabled.reduce((sum, m) => sum + m.setup.length, 0);
  const missing = enabled.flatMap((m) => m.setup.filter((s) => !s.done).map((s) => ({ ...s, module: m })));
  if (missing.length === 0) return null;
  return (
    <Panel title={`Что осталось настроить: готово ${total - missing.length} из ${total}`}>
      {missing.map((s) => (
        <div className="bo-step" key={`${s.module.id}-${s.title}`}>
          <Circle size={16} aria-hidden="true" />
          <span style={{ flex: 1 }}>{s.title}<span className="bo-hint">, {s.module.title}</span></span>
          {availableTabs.includes(s.module.tab) && <Button small onClick={() => onOpenTab(s.module.tab)}>Открыть</Button>}
        </div>
      ))}
    </Panel>
  );
};

export const OverviewPanel = ({ slug, onOpenTab, availableTabs = [], isOwner = false, showReports = false, showLaunch = true }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const { from, to, control } = usePeriod('week');
  const [view, setView] = useState('modules');
  const [openId, setOpenId] = useState(null);
  const { data, error, loading, reload } = useRemote(() => svc.overview(from, to), [svc, from, to]);

  // Обзор держат открытым весь день: цифры и предупреждения не должны устаревать
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) reload(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  const open = (id) => { setOpenId(id); window.scrollTo({ top: 0 }); };
  const views = [{ id: 'modules', label: 'Модули' }, isOwner && { id: 'branches', label: 'Филиалы' }, showReports && { id: 'reports', label: 'Telegram' }].filter(Boolean);
  const module = data?.modules.find((m) => m.id === openId && m.enabled);
  return (
    <div className="bo">
      <div className="bo-row bo-between">
        {view !== 'reports' || module ? control : <span />}
        {views.length > 1 && !module && <Switcher value={view} onChange={setView} items={views} />}
      </div>
      <Note error={error} />
      {!data && loading && <p className="bo-hint">Собираем отчёты…</p>}
      {view === 'branches' && !module && <Branches svc={svc} from={from} to={to} />}
      {view === 'reports' && !module && data && <ReportsPanel svc={svc} modules={data.modules} />}
      {data && module && <ModuleReport module={module} currency={data.currency} period={{ from, to }} onBack={() => setOpenId(null)}
        onOpenTab={onOpenTab} availableTabs={availableTabs} />}
      {data && !module && view === 'modules' && <>
        <Panel title={data.attention.length ? `Требует внимания: ${data.attention.length}` : 'Требует внимания'}>
          {data.attention.length ? <Alerts rows={data.attention} onOpen={open} /> : <p className="bo-hint">Срочных дел нет.</p>}
        </Panel>
        {showLaunch && <LaunchSteps modules={data.modules} onOpenTab={onOpenTab} availableTabs={availableTabs} />}
        <div className="bo-modules">
          {data.modules.map((m) => (
            <button type="button" key={m.id} className="bo-module" disabled={!m.enabled} onClick={() => open(m.id)}>
              <span className="bo-row bo-between"><b>{m.title}</b><StatusTag map={STATUS} id={m.status} /></span>
              {m.enabled
                ? <span className="bo-module-metrics">{m.metrics.slice(0, 3).map((x) => (
                  <span key={x.label}><small>{x.label}</small>{formatValue(x.value, x.kind, data.currency)}</span>))}</span>
                : <span className="bo-hint">{m.about}</span>}
              {m.alerts[0] && <span className="bo-hint">{m.alerts[0].text}</span>}
            </button>
          ))}
        </div>
      </>}
    </div>
  );
};
