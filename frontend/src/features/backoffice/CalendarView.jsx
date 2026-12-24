import React, { useState } from 'react';
import { Button, DataTable, Field, Input, Note, Panel, Select, Stat, Switcher, Tag, useAction, useRemote } from './shared';
import { Lines } from './charts';
import { formatMoney, parseAmount } from './format';

const REPEAT = [{ value: 'NONE', label: 'Один раз' }, { value: 'WEEK', label: 'Каждую неделю' }, { value: 'MONTH', label: 'Каждый месяц' }];
const HORIZON = [{ id: 14, label: '2 недели' }, { id: 30, label: '30 дней' }, { id: 60, label: '60 дней' }, { id: 90, label: '90 дней' }];
const day = (iso) => iso.split('-').reverse().slice(0, 2).join('.');

/** Что платить, когда и хватит ли денег. */
export const CalendarView = ({ svc, accounts, categories, onChanged }) => {
  const [days, setDays] = useState(30);
  const [form, setForm] = useState(null);
  const [paying, setPaying] = useState(null);
  const { data, error, reload } = useRemote(async () => {
    const [ahead, planned] = await Promise.all([svc.calendar(days), svc.planned()]);
    return { ...ahead, planned };
  }, [svc, days]);
  const { busy, note, run } = useAction(async () => { await reload(); await onChanged?.(); });
  const money = (v) => formatMoney(v, data?.currency);
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));

  const save = () => run(async () => {
    const amount = parseAmount(form.amount);
    if (!form.title?.trim()) throw new Error('Напишите, за что платёж');
    if (!form.category_id) throw new Error('Выберите статью');
    if (!(amount > 0)) throw new Error('Введите сумму больше нуля');
    if (!form.due_date) throw new Error('Укажите дату');
    await svc.savePlanned(form.id, { title: form.title.trim(), category_id: Number(form.category_id), amount, direction: form.direction, due_date: form.due_date, repeat: form.repeat });
    setForm(null);
  }, 'Платёж в календаре');

  const startPay = (e) => setPaying({ ...e, amount: String(Math.abs(e.amount)), account: '' });
  const pay = () => run(async () => {
    const amount = parseAmount(paying.amount);
    if (!paying.account) throw new Error('Выберите счёт');
    if (!(amount > 0)) throw new Error('Введите сумму больше нуля');
    const account_id = Number(paying.account);
    if (paying.kind === 'supplier') await svc.paySupplier({ supplier_id: paying.id, account_id, amount, comment: paying.title });
    else await svc.payPlanned(paying.id, { account_id, amount, due_date: paying.due });
    setPaying(null);
  }, 'Платёж проведён');

  const remove = (p) => {
    if (window.confirm(`Убрать из календаря «${p.title}»? Прошлые операции останутся.`)) run(() => svc.cancelPlanned(p.id), 'Платёж убран из календаря');
  };
  const gap = data?.gap_likely;
  const shown = (data?.days || []).flatMap((d) => d.events.map((e) => ({ ...e, date: d.date })));
  const fits = categories.filter((c) => !c.is_system && (form?.direction === 'in' ? ['other_income', 'owner'] : ['opex', 'payroll', 'tax', 'capex', 'owner']).includes(c.kind));

  return (
    <>
      <div className="bo-row bo-between">
        <Switcher value={days} onChange={setDays} items={HORIZON} />
        <Button kind="primary" onClick={() => setForm(form ? null : { direction: 'out', repeat: 'MONTH' })}>Добавить платёж</Button>
      </div>
      <Note error={error} note={note} />
      {form && (
        <Panel title={form.id ? 'Изменить платёж' : 'Новый платёж'} actions={<Button onClick={() => setForm(null)}>Закрыть</Button>}>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Что это"><Select value={form.direction} onChange={(v) => setForm({ ...form, direction: v, category_id: '' })} options={[{ value: 'out', label: 'Заплатим' }, { value: 'in', label: 'Получим' }]} /></Field>
            <Field label="За что"><Input value={form.title} placeholder="Аренда зала" onChange={set('title')} /></Field>
            <Field label="Статья"><Select value={form.category_id} placeholder="Выберите" onChange={set('category_id')} options={fits.map((c) => ({ value: c.id, label: c.name }))} /></Field>
            <Field label="Сумма"><Input value={form.amount} inputMode="decimal" onChange={set('amount')} /></Field>
            <Field label="Срок"><Input type="date" value={form.due_date} onChange={set('due_date')} /></Field>
            <Field label="Повторять"><Select value={form.repeat} onChange={set('repeat')} options={REPEAT} /></Field>
            <Button kind="primary" disabled={busy} onClick={save}>Сохранить</Button>
          </div>
        </Panel>
      )}
      {paying && (
        <Panel title={`Оплатить: ${paying.title}`} actions={<Button onClick={() => setPaying(null)}>Закрыть</Button>}>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Счёт"><Select value={paying.account} placeholder="Выберите" onChange={(v) => setPaying({ ...paying, account: v })} options={accounts} /></Field>
            <Field label="Сумма"><Input value={paying.amount} inputMode="decimal" onChange={(v) => setPaying({ ...paying, amount: v })} /></Field>
            <Button kind="primary" disabled={busy} onClick={pay}>Провести</Button>
          </div>
        </Panel>
      )}
      {data && <>
        {gap && <div className="bo-note" role="alert">{`${day(gap.date)} денег не хватит. За период недостача дойдёт до ${money(gap.amount)}.`}</div>}
        <div className="bo-stats">
          <Stat label="Денег сейчас" value={money(data.start)} />
          <Stat label="Нужно заплатить" value={money(data.to_pay)} />
          <Stat label="Уже просрочено" value={money(data.overdue)} />
          <Stat label="Ждём поступлений" value={money(data.to_receive)} note="Без продаж" />
        </div>
        <Panel title="Сколько денег останется">
          <Lines name="Остаток денег по дням" rows={data.days} label={(d) => day(d.date)} format={money} series={[
            { name: 'С обычными продажами', value: (d) => d.balance_likely }, { name: 'Если продаж не будет', value: (d) => d.balance_known, quiet: true }]} />
          <p className="bo-hint" style={{ marginTop: 10 }}>{data.has_sales
            ? 'Обычные продажи — средняя выручка этого дня недели за четыре недели без сырья и других расходов, которые растут с продажами. Долги поставщикам берутся из накладных. Зарплату и аренду добавьте сами.'
            : 'Продаж за четыре недели нет, поэтому прогноз учитывает только платежи.'}</p>
        </Panel>
        <Panel title="Ближайшие платежи">
          <DataTable rows={shown} rowKey={(e) => `${e.kind}-${e.id}-${e.due}-${e.title}`} empty="На это время платежей нет" columns={[
            { title: 'Срок', render: (e) => (e.overdue ? <Tag tone="critical">Просрочен с {day(e.due)}</Tag> : day(e.due)) },
            { title: 'За что', render: (e) => e.title }, { title: 'Сумма', num: true, render: (e) => money(e.amount) },
            { title: '', num: true, render: (e) => e.is_next && <Button small onClick={() => startPay(e)}>{e.amount < 0 ? 'Оплатить' : 'Получено'}</Button> }]} />
        </Panel>
        <Panel title="Все плановые платежи">
          <DataTable rows={data.planned} empty="Добавьте аренду, налоги и зарплату: прогноз учтёт их заранее" columns={[
            { title: 'За что', render: (p) => p.title }, { title: 'Статья', render: (p) => p.category }, { title: 'Следующий срок', render: (p) => p.due_date.split('-').reverse().join('.') },
            { title: 'Повтор', render: (p) => REPEAT.find((r) => r.value === p.repeat).label }, { title: 'Сумма', num: true, render: (p) => money(p.direction === 'in' ? p.amount : -p.amount) },
            { title: '', num: true, render: (p) => <div className="bo-row" style={{ justifyContent: 'flex-end' }}>
              <Button small onClick={() => setForm({ ...p, amount: String(p.amount), category_id: String(p.category_id) })}>Изменить</Button>
              <Button small kind="danger" disabled={busy} onClick={() => remove(p)}>Убрать</Button></div> }]} />
        </Panel>
      </>}
    </>
  );
};
