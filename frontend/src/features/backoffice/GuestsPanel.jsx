import React, { useEffect, useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { downloadCsv } from './export';
import { formatDateTime, formatMoney, formatNumber, parseAmount } from './format';
import { Button, DataTable, Field, Input, Note, Panel, Stat, Tag, useAction, useRemote } from './shared';

const KIND = { EARN: 'Начислено', SPEND: 'Списано', REVERT: 'Возврат счёта', ADJUST: 'Вручную' };
const ORDER_STATUS = { OPEN: 'Открыт', CLOSED: 'Оплачен', CANCELLED: 'Отменён', REFUNDED: 'Возврат' };
const BOOKING = { PENDING: 'Ждёт', CONFIRMED: 'Подтверждена', SEATED: 'За столом', COMPLETED: 'Завершена', NO_SHOW: 'Не пришёл', CANCELLED: 'Отменена' };
const EMPTY = { phone: '', name: '', birthday: '', notes: '' };

const GuestForm = ({ initial, busy, onSave, onCancel }) => {
  const [form, setForm] = useState({ ...EMPTY, ...Object.fromEntries(Object.entries(initial || {}).filter(([k, v]) => k in EMPTY && v)) });
  const set = (key) => (v) => setForm({ ...form, [key]: v });
  return (
    <div className="bo" style={{ gap: 10, marginBottom: 14 }}>
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <Field label="Телефон"><Input value={form.phone} onChange={set('phone')} inputMode="tel" /></Field>
        <Field label="Имя"><Input value={form.name} onChange={set('name')} /></Field>
        <Field label="День рождения"><Input type="date" value={form.birthday} onChange={set('birthday')} /></Field>
      </div>
      <Field label="Заметка для официанта: аллергии, любимый стол"><Input value={form.notes} onChange={set('notes')} /></Field>
      <div className="bo-row">
        <Button kind="primary" disabled={busy || !form.phone.trim()} onClick={() => onSave({ ...form, birthday: form.birthday || null, name: form.name || null, notes: form.notes || null })}>Сохранить</Button>
        <Button onClick={onCancel}>Не менять</Button>
      </div>
    </div>
  );
};

const GuestCard = ({ svc, id, onChanged }) => {
  const guest = useRemote(() => svc.guest(id), [svc, id]);
  const [mode, setMode] = useState(null);
  const [amount, setAmount] = useState('');
  const [comment, setComment] = useState('');
  const { busy, note, run } = useAction(async () => { setMode(null); setAmount(''); setComment(''); await Promise.all([guest.reload(), onChanged()]); });
  const g = guest.data;
  if (!g) return <Panel title="Гость"><Note error={guest.error} /></Panel>;
  const money = (v) => formatMoney(v, g.currency);
  return (
    <Panel title={g.name || g.phone} actions={<>
      <Button small onClick={() => setMode(mode === 'edit' ? null : 'edit')}>Изменить</Button>
      <Button small onClick={() => setMode(mode === 'bonus' ? null : 'bonus')}>Начислить или списать</Button>
    </>}>
      <Note note={note} />
      {mode === 'edit' && <GuestForm initial={g} busy={busy} onCancel={() => setMode(null)} onSave={(data) => run(async () => svc.saveGuest(g.id, data), 'Сохранено')} />}
      {mode === 'bonus' && (
        <div className="bo-row" style={{ alignItems: 'flex-end', marginBottom: 14 }}>
          <Field label="Бонусы, минус — списать"><Input value={amount} onChange={setAmount} /></Field>
          <Field label="Причина"><Input value={comment} onChange={setComment} /></Field>
          <Button kind="primary" disabled={busy || !parseAmount(amount) || comment.trim().length < 2}
            onClick={() => run(async () => svc.adjustBonus(g.id, { amount: parseAmount(amount), comment }), 'Баланс изменён')}>Записать</Button>
        </div>
      )}
      <p><a href={`tel:${g.phone}`} style={{ color: 'var(--accent-gold)' }}>{g.phone}</a></p>
      {g.notes && <p className="bo-hint">{g.notes}</p>}
      {g.birthday && <p className="bo-hint">День рождения {g.birthday.split('-').reverse().slice(0, 2).join('.')}</p>}
      {g.favourites.length > 0 && <p className="bo-hint">Заказывает чаще всего: {g.favourites.map(([name]) => name).join(', ')}</p>}
      <div className="bo-stats" style={{ margin: '12px 0' }}><Stat label="Бонусов" value={formatNumber(g.bonus_balance)} /></div>
      <h3 style={{ margin: '14px 0 6px' }}>Счета</h3>
      <DataTable rows={g.orders} empty="Гостя ещё не отмечали в счёте" columns={[
        { title: 'Дата', render: (o) => formatDateTime(o.opened_at) }, { title: 'Стол', render: (o) => o.table_number },
        { title: 'Статус', render: (o) => ORDER_STATUS[o.status] }, { title: 'Сумма', num: true, render: (o) => money(o.total) }
      ]} />
      <h3 style={{ margin: '14px 0 6px' }}>Движение бонусов</h3>
      <DataTable rows={g.entries} empty="Бонусов ещё не было" columns={[
        { title: 'Дата', render: (e) => formatDateTime(e.created_at) }, { title: 'Что', render: (e) => `${KIND[e.kind]}${e.comment ? `: ${e.comment}` : ''}` },
        { title: 'Сумма', num: true, render: (e) => `${e.amount > 0 ? '+' : ''}${formatNumber(e.amount)}` }
      ]} />
      {g.reservations.length > 0 && <>
        <h3 style={{ margin: '14px 0 6px' }}>Брони</h3>
        <DataTable rows={g.reservations} columns={[
          { title: 'Визит', render: (b) => `${b.date.split('-').reverse().join('.')}, ${b.time}` }, { title: 'Персон', num: true, render: (b) => b.guests },
          { title: 'Статус', render: (b) => <Tag tone={b.status === 'NO_SHOW' ? 'critical' : ''}>{BOOKING[b.status] || b.status}</Tag> }
        ]} />
      </>}
    </Panel>
  );
};

const Rules = ({ svc }) => {
  const rules = useRemote(() => svc.bonusRules(), [svc]);
  const [form, setForm] = useState(null);
  useEffect(() => { if (rules.data) setForm(rules.data); }, [rules.data]);
  const { busy, note, run } = useAction(rules.reload);
  if (!form) return <Note error={rules.error} />;
  return (
    <Panel title="Правила бонусов">
      <Note note={note} />
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <Field label="Начислять с оплаты, %"><Input value={form.bonus_earn_percent} inputMode="decimal" onChange={(v) => setForm({ ...form, bonus_earn_percent: v })} /></Field>
        <Field label="Оплатить бонусами можно до, % счёта"><Input value={form.bonus_max_spend_percent} inputMode="decimal" onChange={(v) => setForm({ ...form, bonus_max_spend_percent: v })} /></Field>
        <Button kind="primary" disabled={busy} onClick={() => run(async () => {
          const data = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, parseAmount(v)]));
          if (Object.values(data).some((v) => v === null || v < 0 || v > 100)) throw new Error('Проценты должны быть от 0 до 100');
          return svc.saveBonusRules(data);
        }, 'Правила сохранены')}>Сохранить</Button>
      </div>
      <p className="bo-hint" style={{ marginTop: 8 }}>Один бонус равен единице валюты ресторана. С чаевых и доставки бонусы не начисляются.</p>
    </Panel>
  );
};

export const GuestsPanel = ({ slug }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [openId, setOpenId] = useState(null);
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSearch(query), 300);
    return () => clearTimeout(timer);
  }, [query]);
  const list = useRemote(() => svc.guests(search), [svc, search]);
  const { busy, note, run } = useAction(async (g) => { setAdding(false); if (g?.id) setOpenId(g.id); await list.reload(); });
  const rows = list.data?.guests || [];
  return (
    <div className="bo">
      <Rules svc={svc} />
      <Note note={note} error={list.error} />
      <div className="bo-pos">
        <Panel title={`Гости: ${list.data?.total ?? 0}`} actions={<>
          <Button onClick={() => setAdding(!adding)}>Добавить гостя</Button>
          {rows.length > 0 && <Button onClick={() => downloadCsv('Гости', ['Имя', 'Телефон', 'Визитов', 'Потратил', 'Бонусов', 'Последний визит'],
            rows.map((g) => [g.name, g.phone, g.visits, g.spent, g.bonus_balance, g.last_visit ? formatDateTime(g.last_visit) : '']))}>Скачать для Excel</Button>}
        </>}>
          {adding && <GuestForm busy={busy} onCancel={() => setAdding(false)} onSave={(data) => run(async () => svc.saveGuest(null, data), 'Гость добавлен')} />}
          <Input value={query} onChange={setQuery} placeholder="Имя или телефон" aria-label="Найти гостя" />
          <DataTable rows={rows} empty={search ? 'Никого не нашли' : 'Гости появятся здесь после брони, доставки или отметки в счёте'} onRow={(g) => setOpenId(g.id)} columns={[
            { title: 'Гость', render: (g) => <>{g.name || 'Без имени'}<div className="bo-hint">{g.phone}</div></> },
            { title: 'Визитов', num: true, render: (g) => g.visits }, { title: 'Потратил', num: true, render: (g) => formatMoney(g.spent, list.data.currency) },
            { title: 'Бонусов', num: true, render: (g) => formatNumber(g.bonus_balance) }, { title: 'Последний визит', render: (g) => formatDateTime(g.last_visit) }
          ]} />
        </Panel>
        {openId ? <GuestCard key={openId} svc={svc} id={openId} onChanged={list.reload} /> : <Panel title="Гость"><p className="bo-hint">Выберите гостя, чтобы увидеть его счета, брони и бонусы.</p></Panel>}
      </div>
    </div>
  );
};
