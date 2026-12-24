import React, { useEffect, useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { formatDateTime, formatMoney, minutesSince, parseAmount } from './format';
import { DishPicker, OrderCard } from './PosPanel';
import { Button, DataTable, Field, Input, Note, Panel, Select, Switcher, Tag, useAction, useRemote } from './shared';

const STATUS = { NEW: ['Ждёт подтверждения', 'critical'], CONFIRMED: ['Готовится', 'warning'], ON_WAY: ['В пути', 'warning'], DONE: ['Вручён', 'good'], CANCELLED: ['Отменён', ''] };
const KINDS = [{ value: 'DELIVERY', label: 'Доставка' }, { value: 'PICKUP', label: 'Самовывоз' }];
const POLL_MS = 8000;

const Card = ({ row, currency, busy, act, onBill }) => {
  const [mode, setMode] = useState(null);
  const [text, setText] = useState('');
  const [flag, setFlag] = useState(false);
  const money = (v) => formatMoney(v, currency);
  const [label, tone] = row.status === 'CONFIRMED' && row.kitchen_ready ? ['Готов', 'good'] : STATUS[row.status];
  const open = (next) => { setMode(next); setText(next === 'on_way' ? row.courier || '' : ''); setFlag(false); };
  return (
    <Panel title={row.title} actions={<><Tag tone={tone}>{label}</Tag>{!['NEW', 'CANCELLED'].includes(row.status) && <Tag tone={row.paid ? 'good' : 'warning'}>{row.paid ? 'Оплачен' : 'Не оплачен'}</Tag>}</>}>
      <p>{row.guest_name}, <a href={`tel:${row.guest_phone}`} style={{ color: 'var(--accent-gold)' }}>{row.guest_phone}</a></p>
      {row.address && <p className="bo-hint">{row.address}</p>}
      <p className="bo-hint">
        {formatDateTime(row.created_at)}, {minutesSince(row.created_at)} мин назад{row.due_time ? `. Ко времени ${row.due_time}` : ''}{row.courier ? `. Курьер ${row.courier}` : ''}
      </p>
      {row.comment && <p>{row.comment}</p>}
      {row.cart.map((i, n) => (
        <div className="bo-line" key={n}><span>{i.quantity} × {i.name}{i.chosen_options?.length > 0 && <span className="bo-hint"> {i.chosen_options.map((o) => o.name || o).join(', ')}</span>}</span><span>{money(i.price * i.quantity)}</span></div>
      ))}
      {row.fee > 0 && <div className="bo-total"><span>Доставка</span><span>{money(row.fee)}</span></div>}
      <div className="bo-total main"><span>Итого</span><span>{money(row.total)}</span></div>
      <div className="bo-row" style={{ marginTop: 12 }}>
        {row.status === 'NEW' && <Button kind="primary" disabled={busy} onClick={() => act(row.id, { action: 'confirm' })}>Подтвердить</Button>}
        {row.status === 'CONFIRMED' && row.kind === 'DELIVERY' && <Button kind="primary" onClick={() => open('on_way')}>Отдать курьеру</Button>}
        {(row.status === 'ON_WAY' || (row.status === 'CONFIRMED' && row.kind === 'PICKUP')) && <Button kind="primary" disabled={busy} onClick={() => act(row.id, { action: 'done' })}>Вручён гостю</Button>}
        {onBill && row.order_id && !row.paid && row.status !== 'CANCELLED' && <Button onClick={() => onBill(row.order_id)}>Принять оплату</Button>}
        {['NEW', 'CONFIRMED', 'ON_WAY'].includes(row.status) && <Button kind="danger" onClick={() => open('cancel')}>Отменить</Button>}
      </div>
      {mode && (
        <div className="bo" style={{ gap: 10, marginTop: 12 }}>
          <Field label={mode === 'cancel' ? 'Причина отмены' : 'Курьер'}><Input value={text} onChange={setText} /></Field>
          {mode === 'cancel' && row.status !== 'NEW' && <label className="bo-check"><input type="checkbox" checked={flag} onChange={(e) => setFlag(e.target.checked)} />Блюда уже готовы, списать продукты</label>}
          <div className="bo-row">
            <Button kind="primary" disabled={busy || (mode === 'cancel' && text.trim().length < 2)} onClick={async () => {
              if (await act(row.id, mode === 'cancel' ? { action: 'cancel', reason: text, write_off: flag } : { action: 'on_way', courier: text })) setMode(null);
            }}>Подтвердить</Button>
            <Button onClick={() => setMode(null)}>Не менять</Button>
          </div>
        </div>
      )}
    </Panel>
  );
};

const NewOrder = ({ svc, dishes, currency, onCreated }) => {
  const [form, setForm] = useState({ kind: 'DELIVERY', guest_name: '', guest_phone: '', address: '', due_time: '', comment: '' });
  const { busy, note, run } = useAction(onCreated);
  const set = (key) => (v) => setForm({ ...form, [key]: v });
  return (
    <Panel title="Заказ по телефону">
      <Note note={note} />
      <div className="bo-row" style={{ alignItems: 'flex-end', marginBottom: 12 }}>
        <Field label="Вид"><Select value={form.kind} onChange={set('kind')} options={KINDS} /></Field>
        <Field label="Имя"><Input value={form.guest_name} onChange={set('guest_name')} /></Field>
        <Field label="Телефон"><Input value={form.guest_phone} onChange={set('guest_phone')} inputMode="tel" /></Field>
        {form.kind === 'DELIVERY' && <Field label="Адрес"><Input value={form.address} onChange={set('address')} /></Field>}
        <Field label="Ко времени"><Input type="time" value={form.due_time} onChange={set('due_time')} /></Field>
        <Field label="Комментарий"><Input value={form.comment} onChange={set('comment')} /></Field>
      </div>
      <DishPicker dishes={dishes} currency={currency} busy={busy} onSend={(items) => run(async () => {
        if (!form.guest_name.trim() || !form.guest_phone.trim()) throw new Error('Укажите имя и телефон гостя');
        return svc.createDelivery({ ...form, due_time: form.due_time || null, items });
      })} />
    </Panel>
  );
};

const Rules = ({ svc }) => {
  const rules = useRemote(() => svc.deliveryRules(), [svc]);
  const [form, setForm] = useState(null);
  useEffect(() => { if (rules.data) setForm(rules.data); }, [rules.data]);
  const { busy, note, run } = useAction(rules.reload);
  if (!form) return <Note error={rules.error} />;
  const check = (key, label) => <label className="bo-check"><input type="checkbox" checked={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.checked })} />{label}</label>;
  const field = (key, label) => <Field label={label}><Input value={form[key]} inputMode="decimal" onChange={(v) => setForm({ ...form, [key]: v })} /></Field>;
  return (
    <Panel title="Условия">
      <Note note={note} />
      <div className="bo-row">{check('delivery_enabled', 'Принимаем доставку')}{check('pickup_enabled', 'Принимаем самовывоз')}</div>
      <div className="bo-row" style={{ alignItems: 'flex-end', margin: '14px 0' }}>
        {field('delivery_fee', 'Стоимость доставки')}{field('delivery_free_from', 'Бесплатно от суммы (пусто — всегда платно)')}{field('delivery_min_total', 'Минимальный заказ')}
      </div>
      <Button kind="primary" disabled={busy} onClick={() => run(async () => svc.saveDeliveryRules({
        ...form, delivery_fee: parseAmount(form.delivery_fee) ?? 0, delivery_free_from: parseAmount(form.delivery_free_from), delivery_min_total: parseAmount(form.delivery_min_total) ?? 0
      }), 'Условия сохранены')}>Сохранить</Button>
    </Panel>
  );
};

export const DeliveryPanel = ({ slug, dishes, restaurantName, can = () => true }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('active');
  const [bill, setBill] = useState(null);
  const [methods, setMethods] = useState([]);
  const list = useRemote(() => svc.deliveries(view === 'history'), [svc, view]);
  const { busy, note, run } = useAction(list.reload);
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) list.reload(); }, POLL_MS);
    return () => clearInterval(timer);
  }, [list.reload]);
  const rows = list.data?.orders || [];
  const currency = list.data?.currency;
  const openBill = (id) => run(async () => {
    const [order, floor] = await Promise.all([svc.order(id), svc.floor()]);
    if (!floor.shift) throw new Error('Кассовая смена закрыта. Откройте её во вкладке «Касса и счета»');
    setMethods(floor.payment_methods);
    setBill(order);
  });
  return (
    <div className="bo">
      <Switcher value={view} onChange={(v) => { setView(v); setBill(null); }} items={[
        { id: 'active', label: 'В работе' }, { id: 'new', label: 'Новый заказ' }, { id: 'history', label: 'История' }, { id: 'rules', label: 'Условия' }]} />
      <Note note={note} error={list.error} />
      {bill && <OrderCard key={bill.id} canControl={can('cancel_orders')} svc={svc} order={bill} methods={methods} restaurantName={restaurantName}
        onChanged={async (r) => { if (r?.items) setBill(r); await list.reload(); }} />}
      {bill && <div><Button onClick={() => setBill(null)}>Закрыть карточку счёта</Button></div>}
      {view === 'active' && (rows.length
        ? <div className="bo-grid">{rows.map((r) => <Card key={r.id} row={r} currency={currency} busy={busy} onBill={can('operate_pos') ? openBill : null}
          act={(id, data) => run(async () => svc.deliveryAction(id, data))} />)}</div>
        : list.data && <Panel title="В работе"><p className="bo-hint">Новых заказов нет. Заказы с сайта появятся здесь сами.</p></Panel>)}
      {view === 'new' && <NewOrder svc={svc} dishes={dishes} currency={currency} onCreated={() => setView('active')} />}
      {view === 'history' && (
        <Panel title="Последние заказы">
          <DataTable rows={rows} empty="Заказов ещё не было" columns={[
            { title: 'Заказ', render: (r) => r.title }, { title: 'Создан', render: (r) => formatDateTime(r.created_at) },
            { title: 'Гость', render: (r) => <>{r.guest_name}<div className="bo-hint">{r.guest_phone}</div></> }, { title: 'Адрес', render: (r) => r.address || '—' },
            { title: 'Курьер', render: (r) => r.courier || '—' }, { title: 'Статус', render: (r) => <Tag tone={STATUS[r.status][1]}>{STATUS[r.status][0]}</Tag> },
            { title: 'Сумма', num: true, render: (r) => formatMoney(r.total, currency) }
          ]} />
        </Panel>
      )}
      {view === 'rules' && <Rules svc={svc} />}
    </div>
  );
};
