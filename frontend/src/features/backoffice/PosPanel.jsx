import React, { useEffect, useMemo, useState } from 'react';
import { MODULES, useModules } from '../../context/ModuleContext';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, Note, Panel, Select, Switcher, Tag, useAction, useRemote } from './shared';
import { formatDateTime, formatMoney, minutesSince, parseAmount } from './format';
import { printBill } from './printBill';

const ITEM_STATUS = {
  PENDING: ['Принят', ''], COOKING: ['Готовится', 'warning'], READY: ['Готов', 'good'],
  SERVED: ['Подан', ''], CANCELLED: ['Отменён', 'critical']
};
const OFF_PREMISE = ['DELIVERY', 'PICKUP'];
const ORDER_STATUS = { OPEN: ['Открыт', 'warning'], CLOSED: ['Оплачен', 'good'], CANCELLED: ['Отменён', ''], REFUNDED: ['Возврат', 'critical'] };

const Shift = ({ svc, floor, reload }) => {
  const [cash, setCash] = useState('');
  const [move, setMove] = useState({ category_id: '', amount: '', direction: 'out', comment: '' });
  const [mode, setMode] = useState(null);
  const { busy, note, run } = useAction(() => { setCash(''); setMode(null); return reload(); });
  const categories = useRemote(() => svc.cashCategories(), [svc]);
  const shift = floor.shift;
  const money = (v) => formatMoney(v, floor.currency);
  const required = (raw) => {
    const value = parseAmount(raw);
    if (value === null) throw new Error('Введите сумму');
    return value;
  };

  if (!shift) {
    return (
      <Panel title="Кассовая смена закрыта">
        <Note note={note} />
        <p className="bo-hint">Заказы принимать можно, оплату — после открытия смены.</p>
        <div className="bo-row" style={{ alignItems: 'flex-end', marginTop: 12 }}>
          <Field label="Наличных в кассе (пусто — как в учёте)"><Input value={cash} onChange={setCash} inputMode="decimal" /></Field>
          <Button kind="primary" disabled={busy} onClick={() => run(async () => svc.openShift({ opening_cash: cash.trim() ? required(cash) : null }))}>Открыть смену</Button>
        </div>
      </Panel>
    );
  }
  return (
    <Panel
      title={`Смена №${shift.id}, открыта ${formatDateTime(shift.opened_at)}`}
      actions={<>
        <span className="bo-hint">В кассе должно быть {money(shift.expected_cash)}</span>
        <Button active={mode === 'move'} onClick={() => setMode(mode === 'move' ? null : 'move')}>Внести или изъять</Button>
        <Button active={mode === 'close'} onClick={() => setMode(mode === 'close' ? null : 'close')}>Закрыть смену</Button>
      </>}
    >
      <Note note={note} />
      {mode === 'close' && (
        <div className="bo-row" style={{ alignItems: 'flex-end' }}>
          <Field label="Пересчитанные наличные"><Input value={cash} onChange={setCash} inputMode="decimal" /></Field>
          <Button kind="primary" disabled={busy} onClick={() => run(async () => svc.closeShift({ actual_cash: required(cash) }),
            (r) => `Смена закрыта. Расхождение: ${money(r.difference)}`)}>Закрыть смену</Button>
        </div>
      )}
      {mode === 'move' && (
        <div className="bo-row" style={{ alignItems: 'flex-end' }}>
          <Field label="Операция"><Select value={move.direction} onChange={(v) => setMove({ ...move, direction: v })}
            options={[{ value: 'out', label: 'Изъять' }, { value: 'in', label: 'Внести' }]} /></Field>
          <Field label="Статья"><Select value={move.category_id} placeholder="Выберите" onChange={(v) => setMove({ ...move, category_id: v })}
            options={(categories.data || []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
          <Field label="Сумма"><Input value={move.amount} inputMode="decimal" onChange={(v) => setMove({ ...move, amount: v })} /></Field>
          <Field label="Комментарий"><Input value={move.comment} onChange={(v) => setMove({ ...move, comment: v })} /></Field>
          <Button kind="primary" disabled={busy || !move.category_id} onClick={() => run(async () => svc.cashMove({
            ...move, category_id: Number(move.category_id), amount: required(move.amount)
          }), 'Операция записана')}>Записать</Button>
        </div>
      )}
    </Panel>
  );
};

export const DishPicker = ({ dishes, currency, busy, onSend }) => {
  const [query, setQuery] = useState('');
  const [cart, setCart] = useState([]);
  const [setup, setSetup] = useState(null);
  const shown = dishes.filter((d) => (d.name?.ru || d.name?.en || '').toLowerCase().includes(query.trim().toLowerCase()));
  const title = (d) => d.name?.ru || d.name?.en || `Блюдо ${d.id}`;

  const add = (dish, options) => setCart((prev) => {
    const key = `${dish.id}|${options.join('|')}`;
    const found = prev.find((l) => l.key === key);
    return found
      ? prev.map((l) => (l.key === key ? { ...l, quantity: l.quantity + 1 } : l))
      : [...prev, { key, dish, options, quantity: 1 }];
  });
  const groups = setup?.dish.modifiers || [];
  const missing = groups.some((g) => g.required && !(g.options || []).some((o) => setup.options.includes(o.name)));
  const toggleOption = (group, name) => setSetup((s) => {
    const own = (group.options || []).map((o) => o.name);
    const has = s.options.includes(name);
    const rest = group.type === 'single' ? s.options.filter((o) => !own.includes(o)) : s.options.filter((o) => o !== name);
    return { ...s, options: has ? rest : [...rest, name] };
  });

  return (
    <div className="bo" style={{ gap: 12 }}>
      <Input value={query} onChange={setQuery} placeholder="Найти блюдо" aria-label="Найти блюдо" />
      <div className="bo-dishes">
        {shown.map((d) => (
          <button key={d.id} type="button" className="bo-dish" disabled={!d.is_available}
            onClick={() => (d.modifiers?.length ? setSetup({ dish: d, options: [] }) : add(d, []))}>
            {title(d)}<small>{d.is_available ? formatMoney(d.price, currency) : 'На стопе'}</small>
          </button>
        ))}
      </div>
      {setup && (
        <Panel title={title(setup.dish)} actions={<Button small onClick={() => setSetup(null)}>Отмена</Button>}>
          {groups.map((g) => (
            <div key={g.id || g.name} style={{ marginBottom: 12 }}>
              <p className="bo-hint">{g.name}{g.required ? ', обязательно' : ''}</p>
              <div className="bo-row" style={{ marginTop: 6 }}>
                {(g.options || []).map((o) => (
                  <Button key={o.name} small active={setup.options.includes(o.name)} onClick={() => toggleOption(g, o.name)}>
                    {o.name}{Number(o.price) ? ` +${o.price}` : ''}
                  </Button>
                ))}
              </div>
            </div>
          ))}
          <Button kind="primary" disabled={missing} onClick={() => { add(setup.dish, setup.options); setSetup(null); }}>Добавить</Button>
        </Panel>
      )}
      {cart.map((l) => (
        <div className="bo-line" key={l.key}>
          <div>{title(l.dish)}{l.options.length > 0 && <div className="bo-hint">{l.options.join(', ')}</div>}</div>
          <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
            <Button small aria-label="Меньше" onClick={() => setCart((c) => c.map((x) => (x.key === l.key ? { ...x, quantity: x.quantity - 1 } : x)).filter((x) => x.quantity > 0))}>−</Button>
            <span>{l.quantity}</span>
            <Button small aria-label="Больше" onClick={() => setCart((c) => c.map((x) => (x.key === l.key ? { ...x, quantity: x.quantity + 1 } : x)))}>+</Button>
          </div>
        </div>
      ))}
      {cart.length > 0 && (
        <Button kind="primary" disabled={busy} onClick={async () => {
          const sent = await onSend(cart.map((l) => ({ dish_id: l.dish.id, quantity: l.quantity, options: l.options })));
          if (sent) setCart([]);
        }}>Отправить на кухню</Button>
      )}
    </div>
  );
};

const Payment = ({ order, methods, busy, onPay }) => {
  const [rows, setRows] = useState([]);
  const money = (v) => formatMoney(v, order.currency);
  const paid = rows.reduce((sum, r) => sum + (parseAmount(r.amount) || 0), 0);
  const left = Math.round((order.total - paid) * 100) / 100;
  return (
    <div className="bo" style={{ gap: 10 }}>
      <div className="bo-row">
        {methods.map((m) => (
          <Button key={m.id} disabled={left <= 0} onClick={() => setRows([...rows, { key: Date.now(), method_id: m.id, name: m.name, amount: String(left) }])}>{m.name}</Button>
        ))}
      </div>
      {rows.map((r) => (
        <div className="bo-row" key={r.key} style={{ alignItems: 'flex-end' }}>
          <Field label={r.name}><Input value={r.amount} inputMode="decimal" onChange={(v) => setRows(rows.map((x) => (x.key === r.key ? { ...x, amount: v } : x)))} /></Field>
          <Button onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>Убрать</Button>
        </div>
      ))}
      <p className="bo-hint">{left > 0 ? `Осталось внести ${money(left)}` : `Сдача ${money(-left)}`}</p>
      <Button kind="primary" disabled={busy || left > 0} onClick={() => onPay({
        payments: rows.map((r) => ({ method_id: r.method_id, amount: parseAmount(r.amount) })).filter((r) => r.amount > 0)
      })}>Закрыть счёт</Button>
    </div>
  );
};

/** Гость счёта: кто за столом, сколько у него бонусов и сколько можно списать. */
const GuestLine = ({ svc, order, busy, run }) => {
  const [phone, setPhone] = useState('');
  const [name, setName] = useState('');
  const [amount, setAmount] = useState('');
  const guest = order.guest;
  if (order.status !== 'OPEN') return guest ? <p className="bo-hint">Гость: {guest.name || guest.phone}</p> : null;
  if (!guest) {
    return (
      <div className="bo-row" style={{ alignItems: 'flex-end', margin: '10px 0' }}>
        <Field label="Телефон гостя для бонусов"><Input value={phone} onChange={setPhone} inputMode="tel" /></Field>
        <Field label="Имя, если новый"><Input value={name} onChange={setName} /></Field>
        <Button disabled={busy || !phone.trim()} onClick={() => run(async () => svc.linkGuest(order.id, { phone, name: name || null }), (r) => `Бонусов у гостя: ${r.guest.balance}`)}>Найти</Button>
      </div>
    );
  }
  return (
    <div style={{ margin: '10px 0' }}>
      <p>{guest.name || guest.phone}, бонусов: {guest.balance}</p>
      {guest.notes && <p className="bo-hint">{guest.notes}</p>}
      <div className="bo-row" style={{ alignItems: 'flex-end', marginTop: 6 }}>
        {guest.limit > 0 && <>
          <Field label={`Списать бонусы, до ${guest.limit}`}><Input value={amount} onChange={setAmount} inputMode="decimal" placeholder={String(order.bonus_amount || '')} /></Field>
          <Button disabled={busy || parseAmount(amount) === null} onClick={() => run(async () => { const r = await svc.spendBonus(order.id, parseAmount(amount)); setAmount(''); return r; })}>Списать</Button>
        </>}
        <Button disabled={busy} onClick={() => run(async () => svc.linkGuest(order.id, {}))}>Убрать гостя</Button>
      </div>
    </div>
  );
};

export const OrderCard = ({ svc, order, methods, onChanged, restaurantName }) => {
  const { hasModule } = useModules();
  const [mode, setMode] = useState(null); // { type, item }
  const [text, setText] = useState('');
  const [value, setValue] = useState('');
  const [flag, setFlag] = useState(false);
  const { busy, note, run } = useAction((r) => { setMode(null); return onChanged(r); });
  const money = (v) => formatMoney(v, order.currency);
  const open = (next) => { setMode(next); setText(''); setValue(''); setFlag(false); };
  const isOpen = order.status === 'OPEN';
  const [label, tone] = ORDER_STATUS[order.status] || [order.status, ''];
  const active = order.items.filter((i) => i.status !== 'CANCELLED');

  const submit = () => run(async () => {
    if (mode.type === 'table') return svc.updateOrder(order.id, { table_number: value.trim() });
    if (mode.type === 'guests') return svc.updateOrder(order.id, { guests_count: Number(value) });
    if (mode.type === 'discount') return svc.discount(order.id, { percent: parseAmount(value), reason: text });
    if (mode.type === 'item') return svc.cancelItem(order.id, mode.item.id, { reason: text, write_off: flag });
    if (mode.type === 'refund') return svc.refund(order.id, { reason: text, restock: flag });
    return svc.cancelOrder(order.id, { reason: text, write_off: flag });
  });

  const FORMS = {
    table: ['Новый номер стола', false, null], guests: ['Количество гостей', false, null],
    discount: ['Скидка, %', true, null], item: [null, true, 'Блюдо уже готово, списать продукты'],
    cancel: [null, true, 'Блюда уже готовы, списать продукты'], refund: [null, true, 'Блюда не готовили, вернуть продукты на склад']
  };
  const form = mode && FORMS[mode.type];

  return (
    <Panel title={`${OFF_PREMISE.includes(order.source) ? '' : 'Стол '}${order.table_number}, счёт №${order.id}`} actions={<Tag tone={tone}>{label}</Tag>}>
      <Note note={note} />
      <p className="bo-hint">
        {formatDateTime(order.opened_at)}. Гостей: {order.guests_count}. Официант: {order.waiter || 'не назначен'}
        {order.source === 'QR' ? '. Заказ по QR' : ''}
      </p>
      {order.items.map((i) => (
        <div className={`bo-line ${i.status === 'CANCELLED' ? 'off' : ''}`} key={i.id}>
          <div>
            {i.quantity} × {i.name}
            {i.options.length > 0 && <div className="bo-hint">{i.options.join(', ')}</div>}
            <div className="bo-row" style={{ marginTop: 4 }}>
              <Tag tone={ITEM_STATUS[i.status]?.[1]}>{ITEM_STATUS[i.status]?.[0] || i.status}</Tag>
              {!i.price_verified && <Tag tone="warning">Нет в меню, проверьте цену</Tag>}
              {i.cancel_reason && <span className="bo-hint">{i.cancel_reason}</span>}
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            {money(i.amount)}
            {isOpen && i.status !== 'CANCELLED' && <div style={{ marginTop: 6 }}><Button small onClick={() => open({ type: 'item', item: i })}>Отменить</Button></div>}
          </div>
        </div>
      ))}
      <div style={{ borderTop: '1px solid var(--glass-border-subtle)', paddingTop: 10 }}>
        <div className="bo-total"><span>Позиции</span><span>{money(order.subtotal)}</span></div>
        {order.discount_amount > 0 && <div className="bo-total"><span>Скидка {order.discount_percent}%, {order.discount_reason}</span><span>−{money(order.discount_amount)}</span></div>}
        {order.service_amount > 0 && <div className="bo-total"><span>Обслуживание {order.service_percent}%</span><span>{money(order.service_amount)}</span></div>}
        {order.delivery_fee > 0 && <div className="bo-total"><span>Доставка</span><span>{money(order.delivery_fee)}</span></div>}
        {order.bonus_amount > 0 && <div className="bo-total"><span>Оплачено бонусами</span><span>−{money(order.bonus_amount)}</span></div>}
        {order.tip_amount > 0 && <div className="bo-total"><span>Чаевые</span><span>{money(order.tip_amount)}</span></div>}
        <div className="bo-total main"><span>Итого</span><span>{money(order.total)}</span></div>
        {order.payments.map((p, i) => <div className="bo-total" key={i}><span>{p.amount < 0 ? 'Возврат' : 'Оплата'}, {p.method}</span><span>{money(p.amount)}</span></div>)}
      </div>
      {hasModule(MODULES.LOYALTY) && <GuestLine svc={svc} order={order} busy={busy} run={run} />}
      <div className="bo-row" style={{ margin: '14px 0' }}>
        {isOpen && active.length > 0 && <Button kind="primary" onClick={() => open(mode?.type === 'pay' ? null : { type: 'pay' })}>Оплата</Button>}
        {isOpen && <>
          <Button onClick={() => open({ type: 'discount' })}>Скидка</Button>
          {!OFF_PREMISE.includes(order.source) && <Button onClick={() => open({ type: 'table' })}>Пересадить</Button>}
          <Button onClick={() => open({ type: 'guests' })}>Гости</Button>
          <Button kind="danger" onClick={() => open({ type: 'cancel' })}>Отменить счёт</Button>
        </>}
        {active.length > 0 && <Button onClick={() => printBill(order, restaurantName)}>Печать счёта</Button>}
        {order.status === 'CLOSED' && <Button kind="danger" onClick={() => open({ type: 'refund' })}>Возврат</Button>}
      </div>
      {mode?.type === 'pay' && <Payment key={order.total} order={order} methods={methods} busy={busy} onPay={(data) => run(() => svc.pay(order.id, data), (r) => (r.change > 0 ? `Счёт закрыт. Сдача ${money(r.change)}` : 'Счёт закрыт'))} />}
      {form && (
        <div className="bo" style={{ gap: 10 }}>
          {mode.item && <p>Отменить: {mode.item.quantity} × {mode.item.name}</p>}
          {form[0] && <Field label={form[0]}><Input value={value} onChange={setValue} inputMode={mode.type === 'table' ? 'text' : 'decimal'} /></Field>}
          {form[1] && <Field label="Причина"><Input value={text} onChange={setText} /></Field>}
          {form[2] && <label className="bo-check"><input type="checkbox" checked={flag} onChange={(e) => setFlag(e.target.checked)} />{form[2]}</label>}
          <div className="bo-row">
            <Button kind="primary" disabled={busy || (form[0] && !value.trim()) || (form[1] && text.trim().length < 2)} onClick={submit}>Подтвердить</Button>
            <Button onClick={() => setMode(null)}>Не менять</Button>
          </div>
        </div>
      )}
    </Panel>
  );
};

export const PosPanel = ({ slug, dishes, restaurantName }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('floor');
  const [table, setTable] = useState(null);
  const [order, setOrder] = useState(null);
  const floor = useRemote(() => svc.floor(), [svc]);
  const history = useRemote(() => (view === 'floor' ? Promise.resolve([]) : view === 'orders' ? svc.orders() : svc.cashShifts()), [svc, view]);
  const { busy, note, run } = useAction();
  const currency = floor.data?.currency;

  const openTable = async (t) => {
    setTable(t.table_number);
    setOrder(null);
    if (t.order) await run(async () => { setOrder(await svc.order(t.order.id)); });
  };
  // Новые QR-заказы и готовность блюд приходят без участия кассира
  useEffect(() => {
    const timer = setInterval(async () => {
      floor.reload();
      if (order?.status === 'OPEN') {
        try {
          const fresh = await svc.order(order.id);
          setOrder((current) => (current?.id === fresh.id ? fresh : current));
        } catch (_) { /* следующий опрос повторит запрос */ }
      }
    }, 6000);
    return () => clearInterval(timer);
  }, [svc, floor.reload, order?.id, order?.status]);

  const changed = async (result) => {
    if (result?.items) {
      setOrder(result);
      setTable(result.table_number);
    }
    await Promise.all([floor.reload(), history.reload()]);
  };

  return (
    <div className="bo">
      <Switcher value={view} onChange={(v) => { setView(v); setOrder(null); setTable(null); }}
        items={[{ id: 'floor', label: 'Зал и счета' }, { id: 'orders', label: 'История счетов' }, { id: 'shifts', label: 'Смены' }]} />
      <Note error={floor.error || history.error} note={note} />
      {view === 'floor' && floor.data && <>
        <Shift svc={svc} floor={floor.data} reload={floor.reload} />
        <div className="bo-pos">
          <Panel title="Столы">
            {floor.data.tables.length === 0 && <p className="bo-hint">Столов пока нет. Добавьте их во вкладке бронирования.</p>}
            <div className="bo-tables">
              {floor.data.tables.map((t) => (
                <button type="button" key={`${t.zone}-${t.table_number}`} onClick={() => openTable(t)}
                  className={`bo-table-card ${t.order ? 'busy' : ''} ${table === t.table_number ? 'selected' : ''}`}>
                  <b>{t.table_number}</b>
                  <span>{t.zone}{t.capacity ? `, до ${t.capacity}` : ''}</span>
                  {t.order
                    ? <>{formatMoney(t.order.total, currency)}<span>{minutesSince(t.order.opened_at)} мин{t.order.ready ? `, готово блюд: ${t.order.ready}` : ''}</span></>
                    : <span>Свободен</span>}
                  {t.next_booking && <span>Бронь {t.next_booking.time}, {t.next_booking.guests} чел.</span>}
                </button>
              ))}
            </div>
          </Panel>
          <div className="bo">
            {!table && <Panel title="Счёт"><p className="bo-hint">Выберите стол, чтобы открыть счёт или принять заказ.</p></Panel>}
            {order && <OrderCard key={order.id} svc={svc} order={order} methods={floor.data.payment_methods} onChanged={changed} restaurantName={restaurantName} />}
            {table && (!order || order.status === 'OPEN') && (
              <Panel title={order ? 'Дозаказ' : `Новый заказ, стол ${table}`}>
                <DishPicker key={table} dishes={dishes} currency={currency} busy={busy}
                  onSend={(items) => run(async () => { await changed(await svc.addItems({ table_number: table, items })); return true; }, 'Заказ отправлен на кухню')} />
              </Panel>
            )}
          </div>
        </div>
      </>}
      {view === 'orders' && (
        <div className="bo-pos">
          <Panel title="Последние счета">
            <DataTable rows={history.data?.[0]?.items ? history.data : []} empty="Счетов ещё не было" onRow={setOrder} columns={[
              { title: '№', render: (o) => o.id }, { title: 'Стол', render: (o) => o.table_number },
              { title: 'Открыт', render: (o) => formatDateTime(o.opened_at) }, { title: 'Официант', render: (o) => o.waiter || '—' },
              { title: 'Статус', render: (o) => <Tag tone={ORDER_STATUS[o.status]?.[1]}>{ORDER_STATUS[o.status]?.[0]}</Tag> },
              { title: 'Сумма', num: true, render: (o) => formatMoney(o.total, o.currency) }
            ]} />
          </Panel>
          {order && <OrderCard key={order.id} svc={svc} order={order} methods={floor.data?.payment_methods || []} onChanged={changed} restaurantName={restaurantName} />}
        </div>
      )}
      {view === 'shifts' && (
        <Panel title="Кассовые смены">
          <DataTable rows={history.data?.[0]?.opened_at && !history.data[0].items ? history.data : []} empty="Смен ещё не было" columns={[
            { title: '№', render: (s) => s.id }, { title: 'Открыта', render: (s) => `${formatDateTime(s.opened_at)}, ${s.opened_by}` },
            { title: 'Закрыта', render: (s) => (s.closed_at ? `${formatDateTime(s.closed_at)}, ${s.closed_by}` : 'Идёт') },
            { title: 'По учёту', num: true, render: (s) => formatMoney(s.expected_cash, currency) },
            { title: 'Факт', num: true, render: (s) => formatMoney(s.actual_cash, currency) },
            { title: 'Расхождение', num: true, render: (s) => (s.difference ? <Tag tone={s.difference < 0 ? 'critical' : 'warning'}>{formatMoney(s.difference, currency)}</Tag> : formatMoney(s.difference, currency)) }
          ]} />
        </Panel>
      )}
    </div>
  );
};
