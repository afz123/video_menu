import React, { useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, Note, Panel, Select, Stat, Tag, useAction, usePeriod, useRemote } from './shared';
import { formatDateTime, formatMoney, formatPercent, parseAmount } from './format';

const FORMS = [
  { id: 'out', label: 'Расход' }, { id: 'in', label: 'Доход' }, { id: 'supplier', label: 'Оплатить поставщику' },
  { id: 'transfer', label: 'Перевод' }, { id: 'account', label: 'Новый счёт' }, { id: 'category', label: 'Новая статья' }, { id: 'method', label: 'Способ оплаты' }
];
const KINDS = [
  { value: 'opex', label: 'Операционные расходы' }, { value: 'payroll', label: 'Зарплата' }, { value: 'tax', label: 'Налоги' },
  { value: 'other_income', label: 'Прочие доходы' }, { value: 'capex', label: 'Вложения и оборудование' }, { value: 'owner', label: 'Расчёты с собственником' }
];

export const FinancePanel = ({ slug }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const { from, to, control } = usePeriod('this_month');
  const [form, setForm] = useState(null);
  const all = useRemote(async () => {
    const [overview, transactions] = await Promise.all([svc.finance(from, to), svc.transactions(from, to)]);
    return { ...overview, transactions };
  }, [svc, from, to]);
  const { busy, note, run } = useAction(all.reload);
  const data = all.data;
  const money = (v) => formatMoney(v, data?.currency);
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));
  const accounts = (data?.accounts || []).map((a) => ({ value: a.id, label: `${a.name}, ${money(a.balance)}` }));

  const reverse = (t) => {
    const reason = window.prompt(`Исправить операцию на ${money(t.amount)}? Журнал сохранится, добавится встречная запись. Укажите причину`);
    if (reason?.trim().length >= 2) run(() => svc.reverseTransaction(t.id, reason.trim()), 'Операция исправлена');
  };

  const submit = () => run(async () => {
    const need = (value, text) => { if (!value) throw new Error(text); return value; };
    const amount = () => { const v = parseAmount(form.amount); if (!(v > 0)) throw new Error('Введите сумму больше нуля'); return v; };
    const account = () => Number(need(form.account, 'Выберите счёт'));
    const name = () => need(form.name?.trim(), 'Введите название');
    if (form.type === 'supplier') await svc.paySupplier({ supplier_id: Number(need(form.supplier, 'Выберите поставщика')), account_id: account(), amount: amount(), comment: form.comment || null });
    else if (form.type === 'transfer') await svc.transfer({ from_account_id: account(), to_account_id: Number(need(form.target, 'Выберите счёт получения')), amount: amount(), comment: form.comment || null });
    else if (form.type === 'account') await svc.createAccount({ name: name(), kind: form.kind || 'bank', opening_balance: parseAmount(form.amount) || 0 });
    else if (form.type === 'category') await svc.createCategory({ name: name(), kind: need(form.kind, 'Выберите вид статьи') });
    else if (form.type === 'method') await svc.createMethod({ name: name(), account_id: account() });
    else await svc.addTransaction({ direction: form.type, account_id: account(), category_id: Number(need(form.category, 'Выберите статью')), amount: amount(), occurred_on: form.date || null, comment: form.comment || null });
    setForm(null);
  }, 'Записано');

  const saveMethod = (m, change) => run(() => svc.updateMethod(m.id, { name: m.name, account_id: m.account_id, is_active: m.is_active, ...change }), 'Способ оплаты изменён');
  const isMoney = form && ['in', 'out', 'supplier', 'transfer'].includes(form.type);
  const categories = (data?.categories || []).filter((c) => !c.is_system && (form?.type === 'in' ? ['other_income', 'owner'] : ['opex', 'payroll', 'tax', 'capex', 'owner']).includes(c.kind));
  const pnl = data?.pnl;

  return (
    <div className="bo">
      {control}
      <Note error={all.error} note={note} />
      {data && <>
        <div className="bo-stats">{data.accounts.map((a) => <Stat key={a.id} label={a.name} value={money(a.balance)} />)}</div>
        <div className="bo-row">{FORMS.map((f) => <Button key={f.id} active={form?.type === f.id} onClick={() => setForm(form?.type === f.id ? null : { type: f.id })}>{f.label}</Button>)}</div>
        {form && (
          <Panel title={FORMS.find((f) => f.id === form.type).label}>
            <div className="bo-row" style={{ alignItems: 'flex-end' }}>
              {!isMoney && <Field label="Название"><Input value={form.name} onChange={set('name')} /></Field>}
              {form.type === 'account' && <Field label="Вид"><Select value={form.kind || 'bank'} onChange={set('kind')} options={[{ value: 'bank', label: 'Банк или кошелёк' }, { value: 'cash', label: 'Наличные' }]} /></Field>}
              {form.type === 'category' && <Field label="Вид"><Select value={form.kind} placeholder="Выберите" onChange={set('kind')} options={KINDS} /></Field>}
              {form.type === 'supplier' && <Field label="Поставщик"><Select value={form.supplier} placeholder="Выберите" onChange={set('supplier')} options={data.suppliers.map((s) => ({ value: s.id, label: `${s.name}, долг ${money(s.debt)}` }))} /></Field>}
              {(isMoney || form.type === 'method') && <Field label={form.type === 'transfer' ? 'Со счёта' : 'Счёт'}><Select value={form.account} placeholder="Выберите" onChange={set('account')} options={accounts} /></Field>}
              {form.type === 'transfer' && <Field label="На счёт"><Select value={form.target} placeholder="Выберите" onChange={set('target')} options={accounts} /></Field>}
              {['in', 'out'].includes(form.type) && <Field label="Статья"><Select value={form.category} placeholder="Выберите" onChange={set('category')} options={categories.map((c) => ({ value: c.id, label: c.name }))} /></Field>}
              {(isMoney || form.type === 'account') && <Field label={form.type === 'account' ? 'Начальный остаток' : 'Сумма'}><Input value={form.amount} inputMode="decimal" onChange={set('amount')} /></Field>}
              {['in', 'out'].includes(form.type) && <Field label="Дата (пусто — сейчас)"><Input type="date" value={form.date} onChange={set('date')} /></Field>}
              {isMoney && <Field label="Комментарий"><Input value={form.comment} onChange={set('comment')} /></Field>}
              <Button kind="primary" disabled={busy} onClick={submit}>Записать</Button>
            </div>
          </Panel>
        )}
        <div className="bo-grid">
          <Panel title="Прибыль и убытки">
            <div className="bo-total"><span>Выручка без чаевых</span><span>{money(pnl.revenue)}</span></div>
            <div className="bo-total"><span>Себестоимость блюд, {formatPercent(pnl.food_cost_percent)}</span><span>{money(-pnl.cogs)}</span></div>
            <div className="bo-total"><span>Списания, потери, инвентаризация</span><span>{money(-pnl.losses)}</span></div>
            <div className="bo-total" style={{ color: 'var(--text-main)', fontWeight: 600 }}><span>Валовая прибыль</span><span>{money(pnl.gross_profit)}</span></div>
            {pnl.lines.map((l) => <div className="bo-total" key={`${l.kind}-${l.name}`}><span>{l.name}</span><span>{money(l.amount)}</span></div>)}
            <div className="bo-total main"><span>Чистая прибыль</span><span>{money(pnl.net_profit)}</span></div>
            <p className="bo-hint">Рентабельность {formatPercent(pnl.net_margin_percent)}. Закупки попадают сюда по мере продажи блюд, а не в день оплаты поставщику. Зарплата из раздела «График и зарплата» — когда заработана, а не когда выдана.</p>
          </Panel>
          <Panel title="Движение денег">
            <DataTable rows={data.cash_flow} rowKey={(r) => `${r.kind}-${r.name}`} empty="За период денег не двигали" columns={[
              { title: 'Статья', render: (r) => r.name }, { title: 'Сумма', num: true, render: (r) => money(r.amount) }]} />
          </Panel>
          <Panel title="Расчёты с поставщиками">
            <DataTable rows={data.suppliers} empty="Поставок ещё не было" columns={[
              { title: 'Поставщик', render: (s) => s.name }, { title: 'Долг', num: true, render: (s) => money(s.debt) },
              { title: 'Просрочено', num: true, render: (s) => (s.overdue > 0 ? <Tag tone="critical">{money(s.overdue)}</Tag> : '—') }]} />
          </Panel>
        </div>
        <Panel title="Способы оплаты на кассе">
          <DataTable rows={data.payment_methods} empty="Способов оплаты нет" isOff={(m) => !m.is_active} columns={[
            { title: 'Название', render: (m) => m.name },
            { title: 'Деньги приходят на счёт', render: (m) => <Select aria-label={`Счёт: ${m.name}`} value={m.account_id} disabled={busy} options={accounts} onChange={(v) => saveMethod(m, { account_id: Number(v) })} /> },
            { title: '', num: true, render: (m) => <Button small disabled={busy} onClick={() => saveMethod(m, { is_active: !m.is_active })}>{m.is_active ? 'Убрать с кассы' : 'Вернуть на кассу'}</Button> }]} />
        </Panel>
        <Panel title="Операции">
          <DataTable rows={data.transactions} empty="Операций за период нет" columns={[
            { title: 'Когда', render: (t) => formatDateTime(t.occurred_at) }, { title: 'Счёт', render: (t) => t.account }, { title: 'Статья', render: (t) => t.category },
            { title: 'Комментарий', render: (t) => t.comment || '—' }, { title: 'Кто', render: (t) => t.created_by || '—' }, { title: 'Сумма', num: true, render: (t) => money(t.amount) },
            { title: '', num: true, render: (t) => (t.is_reversed ? <Tag>Исправлена</Tag> : t.can_reverse && <Button small disabled={busy} onClick={() => reverse(t)}>Исправить</Button>) }]} />
        </Panel>
      </>}
    </div>
  );
};
