import React from 'react';
import { DataTable, Note, Panel, Stat, Tag, useRemote } from './shared';
import { Bars } from './charts';
import { formatMoney, formatNumber, formatPercent } from './format';

const MONTHS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const SHORT = { Понедельник: 'Пн', Вторник: 'Вт', Среда: 'Ср', Четверг: 'Чт', Пятница: 'Пт', Суббота: 'Сб', Воскресенье: 'Вс' };
const minutes = (v) => (v === null ? '—' : `${formatNumber(v, 0)} мин`);

const Hall = ({ data, money }) => {
  const { seating: s, retention: g } = data;
  return <>
    <div className="bo-stats">
      <Stat label="Оборот стола за день" value={formatNumber(s.turnover)} note={`Столов ${s.tables}, мест ${s.seats}`} />
      <Stat label="Занято мест" value={formatPercent(s.occupancy_percent)} note={s.hours ? `Из ${formatNumber(s.hours, 1)} ч работы в день` : 'Укажите часы работы в настройках'} />
      <Stat label="Выручка места за час" value={money(s.revpash)} note="Главный показатель зала" />
      <Stat label="Гости сидят" value={minutes(s.avg_minutes)} note="В среднем за столом" />
      <Stat label="Вернувшиеся гости" value={formatPercent(g.returning_percent)} note={g.guests ? `${g.returning} из ${g.guests}` : 'Гостей к счетам не привязывали'} />
    </div>
    <div className="bo-grid">
      <Panel title="Средняя выручка по дням недели"><Bars name="Средняя выручка по дням недели" rows={data.weekdays} label={(w) => w.weekday} tick={(w) => SHORT[w.weekday] || w.weekday} value={(w) => w.revenue} format={money} extra={(w) => `, счетов ${formatNumber(w.orders, 1)}`} empty="Продаж за период нет" /></Panel>
      <Panel title="Сколько мест занято по часам"><Bars name="Занятость мест по часам" rows={s.by_hour} label={(h) => `${h.hour}:00`} tick={(h) => h.hour} value={(h) => h.percent} format={formatPercent} empty={s.seats ? 'Гостей за период не было' : 'Добавьте столы в разделе «Брони столов»'} /></Panel>
      <Panel title="Откуда заказы"><DataTable rows={data.sources} rowKey={(r) => r.source} empty="Закрытых счетов нет" columns={[
        { title: 'Источник', render: (r) => r.source }, { title: 'Счетов', num: true, render: (r) => r.orders }, { title: 'Средний чек', num: true, render: (r) => money(r.avg_check) },
        { title: 'Выручка', num: true, render: (r) => money(r.revenue) }, { title: 'Доля', num: true, render: (r) => formatPercent(r.share) }]} /></Panel>
      <Panel title="Возвращаются ли гости">
        {g.known ? <>
          <div className="bo-total"><span>Пришли впервые, {g.new}</span><span>{money(g.revenue_new)}</span></div>
          <div className="bo-total"><span>Вернулись, {g.returning}</span><span>{money(g.revenue_returning)}</span></div>
          <div className="bo-total"><span>Визитов на гостя за период</span><span>{formatNumber(g.visits_per_guest, 1)}</span></div>
          <div className="bo-total"><span>Были больше одного раза за всё время</span><span>{formatPercent(g.repeat_ever_percent)}</span></div>
          <div className="bo-total"><span>Не приходили дольше {g.lost_days} дней</span><span>{g.lost} из {g.known}</span></div>
        </> : <p className="bo-hint">Указывайте телефон гостя при оплате на кассе. Тогда здесь появится доля вернувшихся и список тех, кого давно не было, в разделе «Гости и бонусы».</p>}
      </Panel>
    </div>
    <Panel title="Столы"><DataTable rows={s.by_table} rowKey={(t) => t.table} empty="Столы ещё не добавлены" columns={[
      { title: 'Стол', render: (t) => t.table }, { title: 'Зал', render: (t) => t.zone || '—' }, { title: 'Мест', num: true, render: (t) => t.seats ?? '—' },
      { title: 'Счетов', num: true, render: (t) => t.orders }, { title: 'Оборот за день', num: true, render: (t) => formatNumber(t.turnover) }, { title: 'Сидят', num: true, render: (t) => minutes(t.avg_minutes) },
      { title: 'Выручка', num: true, render: (t) => money(t.revenue) }, { title: 'На место', num: true, render: (t) => money(t.revenue_per_seat) }]} /></Panel>
  </>;
};

const Stock = ({ data, money }) => <>
  <Panel title="Сырьё: по техкартам и на самом деле">
    <p className="bo-hint" style={{ marginBottom: 10 }}>Факт складывается из продаж, списаний и расхождений инвентаризации. Большое отклонение означает неверную граммовку, порчу или пропажу.
      {data.consumption.some((c) => !c.counted) && ' Товары с прочерком в столбце «Недостача» за период не пересчитывали: проведите инвентаризацию, иначе видна только часть потерь.'}</p>
    <DataTable rows={data.consumption} rowKey={(c) => c.ingredient_id} empty="Расхода за период не было" columns={[
      { title: 'Товар', render: (c) => c.name },
      { title: 'По техкартам', num: true, render: (c) => `${formatNumber(c.planned, 3)} ${c.unit}` }, { title: 'Списано', num: true, render: (c) => formatNumber(c.written_off, 3) },
      { title: 'Недостача', num: true, render: (c) => (c.counted ? formatNumber(c.difference, 3) : '—') }, { title: 'Ушло', num: true, render: (c) => `${formatNumber(c.actual, 3)} ${c.unit}` },
      { title: 'Отклонение', num: true, render: (c) => (c.deviation_percent > 5 ? <Tag tone="critical">{formatPercent(c.deviation_percent)}</Tag> : formatPercent(c.deviation_percent)) },
      { title: 'Потеряно', num: true, render: (c) => money(c.amount) }]} />
  </Panel>
  <Panel title="Потери по причинам за полгода">
    <DataTable rows={data.losses.rows} rowKey={(r) => r.reason} empty="Потерь не было" columns={[
      { title: 'Причина', render: (r) => r.reason },
      ...data.losses.months.map((m, i) => ({ title: MONTHS[Number(m.slice(5, 7)) - 1], num: true, render: (r) => (r.amounts[i] ? formatNumber(r.amounts[i], 0) : '—') })),
      { title: 'Всего', num: true, render: (r) => money(r.total) }]} />
  </Panel>
</>;

const Modifiers = ({ data, money }) => (
  <Panel title="Что добавляют к блюдам"><DataTable rows={data.modifiers} rowKey={(m) => `${m.dish}-${m.option}`} empty="Опций в проданных блюдах не было" columns={[
    { title: 'Блюдо', render: (m) => m.dish }, { title: 'Опция', render: (m) => m.option }, { title: 'Раз', num: true, render: (m) => m.quantity },
    { title: 'Берут с блюдом', num: true, render: (m) => formatPercent(m.share) }, { title: 'Цена сейчас', num: true, render: (m) => money(m.price) }, { title: 'По цене сейчас', num: true, render: (m) => money(m.revenue) }]} /></Panel>
);

const PARTS = { hall: Hall, stock: Stock, modifiers: Modifiers };

/** Отчёты, которые дольше считать: загружаются только на своей странице. */
export const DeepView = ({ svc, from, to, part }) => {
  const { data, error } = useRemote(() => svc.deepReport(from, to), [svc, from, to]);
  const Part = PARTS[part];
  return <><Note error={error} />{data ? <Part data={data} money={(v) => formatMoney(v, data.currency)} /> : !error && <p className="bo-hint">Считаем…</p>}</>;
};
