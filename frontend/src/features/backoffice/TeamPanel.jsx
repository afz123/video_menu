import React, { useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { downloadCsv } from './export';
import { formatMoney, formatNumber, parseAmount, toISODate } from './format';
import { Button, DataTable, Field, Input, Note, Panel, Select, Switcher, Tag, useAction, usePeriod, useRemote } from './shared';

const PAY_TYPES = [{ value: 'SHIFT', label: 'За смену' }, { value: 'HOUR', label: 'За час' }, { value: 'MONTH', label: 'Оклад в месяц' }];
const ENTRY = { BONUS: 'Премия', FINE: 'Штраф', PAYMENT: 'Выплата зарплаты', TIPS: 'Выдача чаевых' };
const EMPTY = { name: '', position: '', phone: '', login: '', pay_type: 'SHIFT', rate: '', sales_percent: '', is_active: true };
const DAY_NAMES = ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'];

const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
/** Понедельник недели, в которую попадает дата. */
export const weekStart = (d) => addDays(d, -((d.getDay() + 6) % 7));

const required = (raw, title) => {
  const value = parseAmount(raw);
  if (value === null || value < 0) throw new Error(`${title}: введите число`);
  return value;
};

const Members = ({ svc, team, reload }) => {
  const [form, setForm] = useState(null);
  const { busy, note, run } = useAction(() => { setForm(null); return reload(); });
  const set = (key) => (v) => setForm({ ...form, [key]: v });
  return (
    <Panel title="Сотрудники" actions={<Button kind="primary" onClick={() => setForm(EMPTY)}>Добавить сотрудника</Button>}>
      <Note note={note} />
      {form && (
        <div className="bo" style={{ gap: 12, marginBottom: 16 }}>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Имя"><Input value={form.name} onChange={set('name')} /></Field>
            <Field label="Должность"><Input value={form.position} onChange={set('position')} /></Field>
            <Field label="Телефон"><Input value={form.phone} onChange={set('phone')} inputMode="tel" /></Field>
            <Field label="Логин в системе (для продаж и чаевых)"><Select value={form.login} placeholder="Без логина" onChange={set('login')}
              options={team.logins.map((l) => ({ value: l, label: l }))} /></Field>
          </div>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Оплата"><Select value={form.pay_type} onChange={set('pay_type')} options={PAY_TYPES} /></Field>
            <Field label={`Ставка, ${team.currency}`}><Input value={form.rate} onChange={set('rate')} inputMode="decimal" /></Field>
            <Field label="Процент с продаж"><Input value={form.sales_percent} onChange={set('sales_percent')} inputMode="decimal" /></Field>
            <label className="bo-check"><input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active')(e.target.checked)} />Работает</label>
          </div>
          <div className="bo-row">
            <Button kind="primary" disabled={busy || !form.name.trim()} onClick={() => run(async () => svc.saveMember(form.id, {
              ...form, login: form.login || null, rate: form.rate === '' ? 0 : required(form.rate, 'Ставка'),
              sales_percent: form.sales_percent === '' ? 0 : required(form.sales_percent, 'Процент')
            }), 'Сохранено')}>Сохранить</Button>
            <Button onClick={() => setForm(null)}>Не менять</Button>
          </div>
        </div>
      )}
      <DataTable rows={team.members} empty="Добавьте сотрудников, чтобы вести график и зарплату" isOff={(m) => !m.is_active} columns={[
        { title: 'Имя', render: (m) => m.name }, { title: 'Должность', render: (m) => m.position || '—' },
        { title: 'Логин', render: (m) => m.login || '—' },
        { title: 'Ставка', num: true, render: (m) => `${formatMoney(m.rate, team.currency)}, ${PAY_TYPES.find((p) => p.value === m.pay_type).label.toLowerCase()}` },
        { title: 'С продаж', num: true, render: (m) => (m.sales_percent ? `${formatNumber(m.sales_percent)}%` : '—') },
        { title: '', render: (m) => <Button small onClick={() => setForm({ ...EMPTY, ...m, position: m.position || '', phone: m.phone || '', login: m.login || '' })}>Изменить</Button> }
      ]} />
    </Panel>
  );
};

const TIMES = [['plan_start', 'По графику с'], ['plan_end', 'По графику до'], ['fact_start', 'Пришёл'], ['fact_end', 'Ушёл']];

const Schedule = ({ svc, team }) => {
  const [monday, setMonday] = useState(() => weekStart(new Date()));
  const [cell, setCell] = useState(null); // { member, date, ...times }
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDays(monday, i)), [monday]);
  const [from, to] = [toISODate(days[0]), toISODate(days[6])];
  const shifts = useRemote(() => svc.shifts(from, to), [svc, from, to]);
  const { busy, note, run } = useAction(() => { setCell(null); return shifts.reload(); });
  const members = team.members.filter((m) => m.is_active);
  const today = toISODate(new Date());
  const find = (m, d) => shifts.data?.find((s) => s.member_id === m.id && s.work_date === d);
  const open = (member, date) => {
    const s = find(member, date);
    setCell({ member, date, ...Object.fromEntries(TIMES.map(([k]) => [k, s?.[k] || ''])) });
  };
  const save = (times) => run(async () => svc.saveShift({
    member_id: cell.member.id, work_date: cell.date, ...Object.fromEntries(TIMES.map(([k]) => [k, times[k] || null]))
  }), 'Сохранено');
  const copyWeek = () => run(async () => {
    const previous = await svc.shifts(toISODate(addDays(monday, -7)), toISODate(addDays(monday, -1)));
    const active = new Set(members.map((m) => m.id));
    let copied = 0;
    for (const s of previous.filter((x) => x.plan_start && active.has(x.member_id))) {
      const [y, m, d] = s.work_date.split('-').map(Number);
      const date = toISODate(addDays(new Date(y, m - 1, d), 7));
      if (!shifts.data?.some((x) => x.member_id === s.member_id && x.work_date === date)) {
        await svc.saveShift({ member_id: s.member_id, work_date: date, plan_start: s.plan_start, plan_end: s.plan_end });
        copied += 1;
      }
    }
    return copied;
  }, (n) => (n === true || !n ? 'На прошлой неделе графика не было или он уже перенесён' : `Перенесено смен: ${n}`));

  if (!members.length) return <Panel title="График"><p className="bo-hint">Сначала добавьте сотрудников.</p></Panel>;
  return (
    <>
      <Panel title="Кто на смене сегодня">
        <Note note={note} error={shifts.error} />
        <div className="bo-row">
          {members.map((m) => {
            const s = find(m, today);
            const working = Boolean(s?.fact_start && !s.fact_end);
            return (
              <Button key={m.id} active={working} disabled={busy || Boolean(s?.fact_end)}
                onClick={() => run(async () => svc.clock({ member_id: m.id, action: working ? 'out' : 'in' }), working ? `${m.name}: уход отмечен` : `${m.name}: приход отмечен`)}>
                {m.name}, {s?.fact_end ? `отработал до ${s.fact_end}` : working ? `с ${s.fact_start}, отметить уход` : 'отметить приход'}
              </Button>
            );
          })}
        </div>
      </Panel>
      <Panel title={`График и табель, ${from.split('-').reverse().join('.')} — ${to.split('-').reverse().join('.')}`} actions={<>
        <Button small onClick={() => setMonday(addDays(monday, -7))}>Прошлая неделя</Button>
        <Button small onClick={() => setMonday(weekStart(new Date()))}>Текущая</Button>
        <Button small onClick={() => setMonday(addDays(monday, 7))}>Следующая</Button>
        <Button small disabled={busy} onClick={copyWeek}>Повторить прошлую неделю</Button>
      </>}>
        <div className="bo-scroll">
          <table className="bo-table bo-schedule">
            <thead><tr><th>Сотрудник</th>{days.map((d) => <th key={d}>{DAY_NAMES[d.getDay()]} {d.getDate()}</th>)}</tr></thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id}>
                  <td>{m.name}<div className="bo-hint">{m.position}</div></td>
                  {days.map((d) => {
                    const date = toISODate(d);
                    const s = find(m, date);
                    const late = s?.late_minutes > 0;
                    const missed = s?.plan_start && !s.fact_start && date < today;
                    return (
                      <td key={date}>
                        <button type="button" className={`bo-cell ${cell?.member.id === m.id && cell.date === date ? 'active' : ''}`}
                          aria-label={`${m.name}, ${date}`} onClick={() => open(m, date)}>
                          {!s && <span className="bo-hint">+</span>}
                          {s?.plan_start && <span className="bo-hint">{s.plan_start}–{s.plan_end}</span>}
                          {s?.fact_start && <span>{s.fact_start}–{s.fact_end || '…'}</span>}
                          {late && <Tag tone="warning">Опоздал на {s.late_minutes} мин</Tag>}
                          {missed && <Tag tone="critical">Не вышел</Tag>}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {cell && (
          <div className="bo" style={{ gap: 10, marginTop: 14 }}>
            <p>{cell.member.name}, {cell.date.split('-').reverse().join('.')}</p>
            <div className="bo-row" style={{ alignItems: 'flex-end' }}>
              {TIMES.map(([key, label]) => <Field key={key} label={label}><Input type="time" value={cell[key]} onChange={(v) => setCell({ ...cell, [key]: v })} /></Field>)}
            </div>
            <div className="bo-row">
              <Button kind="primary" disabled={busy} onClick={() => save(cell)}>Сохранить</Button>
              <Button kind="danger" disabled={busy} onClick={() => save({})}>Убрать смену</Button>
              <Button onClick={() => setCell(null)}>Не менять</Button>
            </div>
          </div>
        )}
      </Panel>
    </>
  );
};

const Payroll = ({ svc, team }) => {
  const { from, to, control } = usePeriod('this_month');
  const pay = useRemote(() => svc.payroll(from, to), [svc, from, to]);
  const [form, setForm] = useState(null);
  const { busy, note, run } = useAction(() => { setForm(null); return pay.reload(); });
  const money = (v) => formatMoney(v, team.currency);
  const today = toISODate(new Date());
  const open = (kind, row, amount) => setForm({
    kind, member_id: row?.member_id || '', amount: amount > 0 ? String(amount) : '', comment: '',
    account_id: team.accounts[0]?.id || '', entry_date: to < today ? to : today
  });
  const withMoney = form && ['PAYMENT', 'TIPS'].includes(form.kind);
  const rows = pay.data?.rows || [];
  const COLUMNS = [
    ['Сотрудник', 'name'], ['Смен', 'shifts'], ['Часов', 'hours'], ['Ставка', 'base'], ['С продаж', 'percent'], ['Премии', 'bonus'],
    ['Штрафы', 'fine'], ['Начислено', 'accrued'], ['Выплачено', 'paid'], ['К выплате', 'due'], ['Чаевые', 'tips'], ['Чаевые к выдаче', 'tips_due']
  ];
  return (
    <>
      {control}
      <Note note={note} error={pay.error} />
      <Panel title="Зарплата за период" actions={<>
        <Button onClick={() => open('BONUS')}>Премия</Button>
        <Button onClick={() => open('FINE')}>Штраф</Button>
        {rows.length > 0 && <Button onClick={() => downloadCsv(`Зарплата ${from} — ${to}`, COLUMNS.map(([t]) => t), rows.map((r) => COLUMNS.map(([, k]) => r[k])))}>Скачать для Excel</Button>}
      </>}>
        {form && (
          <div className="bo" style={{ gap: 10, marginBottom: 16 }}>
            <div className="bo-row" style={{ alignItems: 'flex-end' }}>
              <Field label={ENTRY[form.kind]}><Select value={form.member_id} placeholder="Сотрудник" onChange={(v) => setForm({ ...form, member_id: v })}
                options={team.members.map((m) => ({ value: m.id, label: m.name }))} /></Field>
              <Field label="Сумма"><Input value={form.amount} inputMode="decimal" onChange={(v) => setForm({ ...form, amount: v })} /></Field>
              {withMoney && <Field label="Со счёта"><Select value={form.account_id} onChange={(v) => setForm({ ...form, account_id: v })}
                options={team.accounts.map((a) => ({ value: a.id, label: a.name }))} /></Field>}
              <Field label="За какой день"><Input type="date" value={form.entry_date} onChange={(v) => setForm({ ...form, entry_date: v })} /></Field>
              <Field label="Комментарий"><Input value={form.comment} onChange={(v) => setForm({ ...form, comment: v })} /></Field>
            </div>
            {withMoney && <p className="bo-hint">Выплата сразу спишется со счёта и попадёт в финансы.</p>}
            <div className="bo-row">
              <Button kind="primary" disabled={busy || !form.member_id || !form.entry_date} onClick={() => run(async () => svc.addPayrollEntry({
                ...form, member_id: Number(form.member_id), amount: required(form.amount, 'Сумма'),
                account_id: withMoney ? Number(form.account_id) : null, comment: form.comment || null
              }), 'Записано')}>Записать</Button>
              <Button onClick={() => setForm(null)}>Не менять</Button>
            </div>
          </div>
        )}
        <DataTable rows={rows} rowKey={(r) => r.member_id} isOff={(r) => !r.is_active} empty="Добавьте сотрудников и отметьте смены" columns={[
          ...COLUMNS.map(([title, key], i) => ({ title, num: i > 0, render: (r) => (i === 0 ? r.name : i < 3 ? formatNumber(r[key], 1) : money(r[key])) })),
          { title: '', render: (r) => (
            <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
              {r.due > 0 && <Button small onClick={() => open('PAYMENT', r, r.due)}>Выплатить</Button>}
              {r.tips_due > 0 && <Button small onClick={() => open('TIPS', r, r.tips_due)}>Выдать чаевые</Button>}
            </div>
          ) }
        ]} />
      </Panel>
      <Panel title="Премии, штрафы и выплаты">
        <DataTable rows={pay.data?.entries || []} empty="За период записей нет" columns={[
          { title: 'Дата', render: (e) => e.entry_date.split('-').reverse().join('.') }, { title: 'Сотрудник', render: (e) => e.member },
          { title: 'Что', render: (e) => ENTRY[e.kind] }, { title: 'Сумма', num: true, render: (e) => money(e.amount) },
          { title: 'Комментарий', render: (e) => e.comment || '—' }, { title: 'Записал', render: (e) => e.created_by },
          { title: '', render: (e) => <Button small kind="danger" disabled={busy} onClick={() => window.confirm('Удалить запись? Деньги по выплате вернутся на счёт.')
            && run(async () => svc.deletePayrollEntry(e.id), 'Запись удалена')}>Удалить</Button> }
        ]} />
      </Panel>
    </>
  );
};

export const TeamPanel = ({ slug }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('schedule');
  const team = useRemote(() => svc.team(), [svc]);
  return (
    <div className="bo">
      <Switcher value={view} onChange={setView} items={[{ id: 'schedule', label: 'График и табель' }, { id: 'payroll', label: 'Зарплата' }, { id: 'members', label: 'Сотрудники' }]} />
      <Note error={team.error} />
      {team.data && view === 'schedule' && <Schedule svc={svc} team={team.data} />}
      {team.data && view === 'payroll' && <Payroll svc={svc} team={team.data} />}
      {team.data && view === 'members' && <Members svc={svc} team={team.data} reload={team.reload} />}
    </div>
  );
};
