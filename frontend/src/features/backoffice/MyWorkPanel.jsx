import React, { useMemo } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Note, Panel, Stat, useAction, usePeriod, useRemote } from './shared';
import { formatMoney, formatNumber } from './format';

const KIND = { BONUS: 'Премия', FINE: 'Штраф', PAYMENT: 'Выплата зарплаты', TIPS: 'Выплата чаевых' };
const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString('ru-RU', { weekday: 'short', day: 'numeric', month: 'long' });

/** Личная страница сотрудника: своя смена, свой график и свои деньги. Чужих данных сервер сюда не отдаёт. */
export const MyWorkPanel = ({ slug }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const { from, to, control } = usePeriod('this_month');
  const { data, error, reload } = useRemote(() => svc.myWork(from, to), [svc, from, to]);
  const { busy, note, run } = useAction(reload);
  const money = (v) => formatMoney(v, data?.currency);
  return (
    <div className="bo">
      <Note error={error} note={note} />
      {data && <>
        <Panel title={data.working_since ? `На смене с ${data.working_since}` : data.finished_today ? 'Смена на сегодня закончена' : 'Вы не на смене'}
          actions={data.can_clock && (data.working_since
            ? <Button kind="primary" disabled={busy} onClick={() => window.confirm('Закончить смену?') && run(() => svc.myClock('out'), 'Уход отмечен')}>Ушёл со смены</Button>
            : !data.finished_today && <Button kind="primary" disabled={busy} onClick={() => run(() => svc.myClock('in'), 'Приход отмечен')}>Пришёл на смену</Button>)}>
          <p className="bo-hint">{[data.name, data.position].filter(Boolean).join(', ')}{data.can_clock ? '' : '. Приход и уход отмечает управляющий'}</p>
        </Panel>
        <Panel title="Мой график">
          <DataTable rows={data.upcoming.filter((s) => s.plan_start)} empty="Смены на ближайшие дни ещё не поставили" columns={[
            { title: 'День', render: (s) => day(s.work_date) }, { title: 'Время', render: (s) => `${s.plan_start}–${s.plan_end || ''}` }]} />
        </Panel>
        {control}
        {data.pay && <div className="bo-stats">
          <Stat label="Начислено" value={money(data.pay.accrued)} note={`Смен ${data.pay.shifts}, часов ${formatNumber(data.pay.hours, 1)}`} />
          <Stat label="К выплате" value={money(data.pay.due)} note={`Выдано ${money(data.pay.paid)}`} />
          <Stat label="Чаевые" value={money(data.pay.tips)} note={`Ещё не выданы ${money(data.pay.tips_due)}`} />
          <Stat label="Мои продажи" value={money(data.pay.sales)} note={`Чеков ${data.pay.checks}`} />
        </div>}
        <div className="bo-grid">
          <Panel title="Отработанные смены">
            <DataTable rows={data.shifts.filter((s) => s.fact_start)} empty="За период смен нет" columns={[
              { title: 'День', render: (s) => day(s.work_date) }, { title: 'Пришёл', render: (s) => s.fact_start }, { title: 'Ушёл', render: (s) => s.fact_end || 'на смене' },
              { title: 'Часов', num: true, render: (s) => formatNumber(s.minutes / 60, 1) }, { title: 'Опоздание', num: true, render: (s) => (s.late_minutes > 0 ? `${s.late_minutes} мин` : '—') }]} />
          </Panel>
          <Panel title="Премии, штрафы и выплаты">
            <DataTable rows={data.entries} empty="Записей за период нет" columns={[
              { title: 'День', render: (e) => day(e.entry_date) }, { title: 'Что', render: (e) => KIND[e.kind] || e.kind }, { title: 'Комментарий', render: (e) => e.comment || '—' },
              { title: 'Сумма', num: true, render: (e) => money(e.kind === 'FINE' ? -e.amount : e.amount) }]} />
          </Panel>
        </div>
      </>}
    </div>
  );
};
