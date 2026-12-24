import React, { useEffect, useMemo, useRef, useState } from 'react';
import { MODULES, useModules } from '../../context/ModuleContext';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, Note, Panel, Select, Switcher, Tag, useAction, useRemote } from './shared';
import { formatDateTime, formatMoney, formatPercent, minutesSince, parseAmount } from './format';
import { printBill } from './printBill';
import { shareOfItems, splitEqually } from './split';
import { createSendKey } from '../../services/sendKey';

const ITEM_STATUS = {
  PENDING: ['Принят', ''], COOKING: ['Готовится', 'warning'], READY: ['Готов', 'good'],
  SERVED: ['Подан', ''], CANCELLED: ['Отменён', 'critical']
};
const OFF_PREMISE = ['DELIVERY', 'PICKUP'];
const ORDER_STATUS = { OPEN: ['Открыт', 'warning'], CLOSED: ['Оплачен', 'good'], CANCELLED: ['Отменён', ''], REFUNDED: ['Возврат', 'critical'] };

const Shift = ({ svc, floor, reload, canShift }) => {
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
        <p className="bo-hint">Заказы принимать можно, оплату — после открытия смены.{!canShift && ' Смену открывает кассир или управляющий.'}</p>
        {canShift && <div className="bo-row" style={{ alignItems: 'flex-end', marginTop: 12 }}>
          <Field label="Наличных в кассе (пусто — как в учёте)"><Input value={cash} onChange={setCash} inputMode="decimal" /></Field>
          <Button kind="primary" disabled={busy} onClick={() => run(async () => svc.openShift({ opening_cash: cash.trim() ? required(cash) : null }))}>Открыть смену</Button>
        </div>}
      </Panel>
    );
  }
  return (
    <Panel
      title={`Смена №${shift.id}, открыта ${formatDateTime(shift.opened_at)}`}
      actions={<>
        <span className="bo-hint">В кассе должно быть {money(shift.expected_cash)}</span>
        {canShift && <Button active={mode === 'move'} onClick={() => setMode(mode === 'move' ? null : 'move')}>Внести или изъять</Button>}
        {canShift && <Button active={mode === 'close'} onClick={() => setMode(mode === 'close' ? null : 'close')}>Закрыть смену</Button>}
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
          <div style={{ flex: 1 }}>
            {title(l.dish)}{l.options.length > 0 && <div className="bo-hint">{l.options.join(', ')}</div>}
            <Input value={l.comment} maxLength={500} placeholder="Комментарий кухне" aria-label={`Комментарий: ${title(l.dish)}`} style={{ marginTop: 6 }}
              onChange={(comment) => setCart((c) => c.map((x) => (x.key === l.key ? { ...x, comment } : x)))} />
          </div>
          <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
            <Button small aria-label="Меньше" onClick={() => setCart((c) => c.map((x) => (x.key === l.key ? { ...x, quantity: x.quantity - 1 } : x)).filter((x) => x.quantity > 0))}>−</Button>
            <span>{l.quantity}</span>
            <Button small aria-label="Больше" onClick={() => setCart((c) => c.map((x) => (x.key === l.key ? { ...x, quantity: x.quantity + 1 } : x)))}>+</Button>
          </div>
        </div>
      ))}
      {cart.length > 0 && (
        <Button kind="primary" disabled={busy} onClick={async () => {
          const sent = await onSend(cart.map((l) => ({ dish_id: l.dish.id, quantity: l.quantity, options: l.options, comment: l.comment?.trim() || null })));
          if (sent) setCart([]);
        }}>Отправить на кухню</Button>
      )}
    </div>
  );
};

const Payment = ({ order, methods, waiters, busy, onPay }) => {
  const [rows, setRows] = useState([]);
  const [tip, setTip] = useState(String(order.tip_amount || ''));
  const [waiter, setWaiter] = useState('');
  const [people, setPeople] = useState('2');
  const [picked, setPicked] = useState(null); // { [item.id]: количество } — считаем долю одного гостя
  const [part, setPart] = useState(null);     // сколько платит следующий гость
  const money = (v) => formatMoney(v, order.currency);
  const tipAmount = tip.trim() ? parseAmount(tip) : 0;
  const total = Math.round((order.total - order.tip_amount + (tipAmount || 0)) * 100) / 100;
  const paid = rows.reduce((sum, r) => sum + (parseAmount(r.amount) || 0), 0);
  const left = Math.round((total - paid) * 100) / 100;
  const next = part ? Math.min(part, left) : left;
  const add = (m) => {
    setRows([...rows, { key: Date.now(), method_id: m.id, name: m.name, amount: String(next) }]);
    setPicked((p) => (p ? {} : p));
  };
  const active = order.items.filter((i) => i.status !== 'CANCELLED');
  const choose = (item, step) => {
    const value = { ...picked, [item.id]: (picked[item.id] || 0) + step };
    setPicked(value);
    setPart(shareOfItems(order, value) || null);
  };
  return (
    <div className="bo" style={{ gap: 10 }}>
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <Field label="Чаевые"><Input value={tip} onChange={setTip} inputMode="decimal" placeholder="0" /></Field>
        {!order.waiter && (
          <Field label="Кто обслуживал"><Select value={waiter} onChange={setWaiter} placeholder="Тот, кто закрывает счёт"
            options={waiters.map((w) => ({ value: w.login, label: w.name }))} /></Field>
        )}
      </div>
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <Field label="Разделить поровну, гостей"><Input value={people} onChange={setPeople} inputMode="numeric" /></Field>
        <Button disabled={!(Number(people) >= 2 && Number(people) <= 100)} onClick={() => { setPicked(null); setPart(splitEqually(total, Number(people))[0]); }}>Поровну</Button>
        <Button active={Boolean(picked)} onClick={() => { setPart(null); setPicked(picked ? null : {}); }}>По блюдам</Button>
        {part && <Button onClick={() => { setPart(null); setPicked(null); }}>Платит один</Button>}
      </div>
      {picked && active.map((i) => (
        <div className="bo-line" key={i.id}>
          <span>{i.name}</span>
          <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
            <Button small aria-label={`Меньше: ${i.name}`} disabled={!picked[i.id]} onClick={() => choose(i, -1)}>−</Button>
            <span>{picked[i.id] || 0} из {i.quantity}</span>
            <Button small aria-label={`Больше: ${i.name}`} disabled={(picked[i.id] || 0) >= i.quantity} onClick={() => choose(i, 1)}>+</Button>
          </div>
        </div>
      ))}
      <p className="bo-hint">{left > 0 ? `Следующая оплата: ${money(next)}. Выберите способ` : ''}</p>
      <div className="bo-row">
        {methods.map((m) => <Button key={m.id} disabled={left <= 0} onClick={() => add(m)}>{m.name}</Button>)}
      </div>
      {rows.map((r) => (
        <div className="bo-row" key={r.key} style={{ alignItems: 'flex-end' }}>
          <Field label={r.name}><Input value={r.amount} inputMode="decimal" onChange={(v) => setRows(rows.map((x) => (x.key === r.key ? { ...x, amount: v } : x)))} /></Field>
          <Button onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>Убрать</Button>
        </div>
      ))}
      <p className="bo-hint">{left > 0 ? `Осталось внести ${money(left)}` : `Сдача ${money(-left)}`}</p>
      <Button kind="primary" disabled={busy || left > 0 || tipAmount === null || tipAmount < 0} onClick={() => onPay({
        tip_amount: tipAmount, waiter: waiter || null,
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

export const OrderCard = ({ svc, order, methods, waiters = [], canControl = true, onChanged, restaurantName }) => {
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
  const picking = mode?.type === 'refund_items' ? mode.picked : {};

  const submit = () => run(async () => {
    if (mode.type === 'table') return svc.updateOrder(order.id, { table_number: value.trim() });
    if (mode.type === 'guests') return svc.updateOrder(order.id, { guests_count: Number(value) });
    if (mode.type === 'discount') return svc.discount(order.id, { percent: parseAmount(value), reason: text });
    if (mode.type === 'item') return svc.cancelItem(order.id, mode.item.id, { reason: text, write_off: flag });
    if (mode.type === 'waiter') return svc.updateOrder(order.id, { waiter: value });
    if (mode.type === 'refund') return svc.refund(order.id, { reason: text, restock: flag });
    if (mode.type === 'refund_items') return svc.refund(order.id, { reason: text, restock: flag,
      items: Object.entries(picking).filter(([, n]) => n > 0).map(([id, n]) => ({ item_id: Number(id), quantity: n })) });
    return svc.cancelOrder(order.id, { reason: text, write_off: flag });
  }, (r) => (r?.refund ? `Верните гостю ${money(r.refund)}` : undefined));

  const FORMS = {
    table: ['Новый номер стола', false, null], guests: ['Количество гостей', false, null],
    discount: ['Скидка, %', true, null], item: [null, true, 'Блюдо уже готово, списать продукты'],
    cancel: [null, true, 'Блюда уже готовы, списать продукты'], refund: [null, true, 'Блюда не готовили, вернуть продукты на склад'],
    refund_items: [null, true, 'Блюда не готовили, вернуть продукты на склад'], waiter: ['Официант', false, null]
  };
  const form = mode && FORMS[mode.type];

  return (
    <Panel title={`${OFF_PREMISE.includes(order.source) ? '' : 'Стол '}${order.table_number}, счёт №${order.id}`} actions={<Tag tone={tone}>{label}</Tag>}>
      <Note note={note} />
      <p className="bo-hint">
        {formatDateTime(order.opened_at)}. Гостей: {order.guests_count}. Официант: {waiters.find((w) => w.login === order.waiter)?.name || order.waiter || 'не назначен'}
        {order.source === 'QR' ? '. Заказ по QR' : ''}
      </p>
      {order.items.map((i) => (
        <div className={`bo-line ${i.status === 'CANCELLED' ? 'off' : ''}`} key={i.id}>
          <div>
            {i.quantity} × {i.name}
            {i.options.length > 0 && <div className="bo-hint">{i.options.join(', ')}</div>}
            {i.comment && <div className="bo-hint">«{i.comment}»</div>}
            <div className="bo-row" style={{ marginTop: 4 }}>
              <Tag tone={ITEM_STATUS[i.status]?.[1]}>{ITEM_STATUS[i.status]?.[0] || i.status}</Tag>
              {!i.price_verified && <Tag tone="warning">Нет в меню, проверьте цену</Tag>}
              {i.cancel_reason && <span className="bo-hint">{i.cancel_reason}</span>}
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            {money(i.amount)}
            {canControl && isOpen && i.status !== 'CANCELLED' && <div style={{ marginTop: 6 }}><Button small onClick={() => open({ type: 'item', item: i })}>Отменить</Button></div>}
          </div>
        </div>
      ))}
      <div style={{ borderTop: '1px solid var(--glass-border-subtle)', paddingTop: 10 }}>
        <div className="bo-total"><span>Позиции</span><span>{money(order.subtotal)}</span></div>
        {order.discount_amount > 0 && <div className="bo-total"><span>Скидка {formatPercent(order.discount_percent)}, {order.discount_reason}</span><span>−{money(order.discount_amount)}</span></div>}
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
          {canControl && <Button onClick={() => open({ type: 'discount' })}>Скидка</Button>}
          {(canControl || !order.waiter) && <Button onClick={() => open({ type: 'waiter' })}>Официант</Button>}
          {!OFF_PREMISE.includes(order.source) && <Button onClick={() => open({ type: 'table' })}>Пересадить</Button>}
          <Button onClick={() => open({ type: 'guests' })}>Гости</Button>
          {canControl && <Button kind="danger" onClick={() => open({ type: 'cancel' })}>Отменить счёт</Button>}
        </>}
        {active.length > 0 && <Button onClick={() => printBill(order, restaurantName)}>Печать счёта</Button>}
        {canControl && order.status === 'CLOSED' && <>
          <Button kind="danger" onClick={() => open({ type: 'refund_items', picked: {} })}>Вернуть блюдо</Button>
          <Button kind="danger" onClick={() => open({ type: 'refund' })}>Вернуть всё</Button>
        </>}
      </div>
      {mode?.type === 'pay' && <Payment key={order.total} order={order} methods={methods} waiters={waiters} busy={busy} onPay={(data) => run(() => svc.pay(order.id, data), (r) => (r.change > 0 ? `Счёт закрыт. Сдача ${money(r.change)}` : 'Счёт закрыт'))} />}
      {form && (
        <div className="bo" style={{ gap: 10 }}>
          {mode.item && <p>Отменить: {mode.item.quantity} × {mode.item.name}</p>}
          {mode.type === 'refund_items' && active.map((i) => (
            <div className="bo-line" key={i.id}>
              <span>{i.name}</span>
              <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
                <Button small aria-label={`Меньше: ${i.name}`} disabled={!picking[i.id]} onClick={() => setMode({ ...mode, picked: { ...picking, [i.id]: picking[i.id] - 1 } })}>−</Button>
                <span>{picking[i.id] || 0} из {i.quantity}</span>
                <Button small aria-label={`Больше: ${i.name}`} disabled={(picking[i.id] || 0) >= i.quantity} onClick={() => setMode({ ...mode, picked: { ...picking, [i.id]: (picking[i.id] || 0) + 1 } })}>+</Button>
              </div>
            </div>
          ))}
          {mode.type === 'refund_items' && <p className="bo-hint">К возврату {money(shareOfItems(order, picking))} тем же способом, которым платили</p>}
          {mode.type === 'waiter' && <Field label="Официант"><Select value={value} onChange={setValue} placeholder="Выберите" options={waiters.map((w) => ({ value: w.login, label: w.name }))} /></Field>}
          {form[0] && mode.type !== 'waiter' && <Field label={form[0]}><Input value={value} onChange={setValue} inputMode={mode.type === 'table' ? 'text' : 'decimal'} /></Field>}
          {form[1] && <Field label="Причина"><Input value={text} onChange={setText} /></Field>}
          {form[2] && <label className="bo-check"><input type="checkbox" checked={flag} onChange={(e) => setFlag(e.target.checked)} />{form[2]}</label>}
          <div className="bo-row">
            <Button kind="primary" disabled={busy || (form[0] && !value.trim()) || (form[1] && text.trim().length < 2) || (mode.type === 'refund_items' && !Object.values(picking).some(Boolean))} onClick={submit}>Подтвердить</Button>
            <Button onClick={() => setMode(null)}>Не менять</Button>
          </div>
        </div>
      )}
    </Panel>
  );
};

/** За кем закреплён стол: заказы по QR сразу достаются этому официанту. */
const TableWaiter = ({ svc, table, waiters, me, canControl, onChanged }) => {
  const { busy, note, run } = useAction(onChanged);
  const assign = (login) => run(() => svc.assignTables([table.table_number], login || null));
  const mine = table.waiter === me;
  if (!canControl && table.waiter && !mine) return null;
  return (
    <Panel title="Официант стола">
      <Note note={note} />
      <div className="bo-row">
        {canControl
          ? <Select value={table.waiter} placeholder="Не закреплён" disabled={busy} aria-label="Официант стола" onChange={assign}
              options={waiters.map((w) => ({ value: w.login, label: w.name }))} />
          : <Button disabled={busy} onClick={() => assign(mine ? null : me)}>{mine ? 'Снять с себя' : 'Взять стол'}</Button>}
      </div>
    </Panel>
  );
};

export const PosPanel = ({ slug, dishes, restaurantName, can = () => true }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('floor');
  const [table, setTable] = useState(null);
  const [order, setOrder] = useState(null);
  const floor = useRemote(() => svc.floor(), [svc]);
  const [filter, setFilter] = useState({ search: '', from: '', to: '' });
  const [query, setQuery] = useState(filter);
  useEffect(() => {
    const timer = setTimeout(() => setQuery(filter), 300);
    return () => clearTimeout(timer);
  }, [filter]);
  const history = useRemote(() => (view === 'floor' ? Promise.resolve([]) : view === 'orders' ? svc.orders(query) : svc.cashShifts()), [svc, view, query]);
  const canControl = can('cancel_orders');
  const canShift = can('manage_shift');
  const sendKey = useRef(null);
  if (!sendKey.current) sendKey.current = createSendKey();
  const { busy, note, run } = useAction();
  const currency = floor.data?.currency;

  const selected = floor.data?.tables.find((t) => t.table_number === table && t.capacity !== null);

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
        <Shift svc={svc} floor={floor.data} reload={floor.reload} canShift={canShift} />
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
                  {t.wants_bill && <Tag tone="warning">Просит счёт</Tag>}
                  {t.calls_waiter && <Tag tone="warning">Зовёт</Tag>}
                  {t.waiter && <span>{floor.data.waiters.find((w) => w.login === t.waiter)?.name || t.waiter}</span>}
                  {t.next_booking && <span>Бронь {t.next_booking.time}, {t.next_booking.guests} чел.</span>}
                </button>
              ))}
            </div>
          </Panel>
          <div className="bo">
            {!table && <Panel title="Счёт"><p className="bo-hint">Выберите стол, чтобы открыть счёт или принять заказ.</p></Panel>}
            {selected && <TableWaiter svc={svc} table={selected} waiters={floor.data.waiters} me={floor.data.me} canControl={canControl} onChanged={floor.reload} />}
            {order && <OrderCard key={order.id} svc={svc} order={order} methods={floor.data.payment_methods} waiters={floor.data.waiters} canControl={canControl} onChanged={changed} restaurantName={restaurantName} />}
            {table && (!order || order.status === 'OPEN') && (
              <Panel title={order ? 'Дозаказ' : `Новый заказ, стол ${table}`}>
                <DishPicker key={table} dishes={dishes} currency={currency} busy={busy}
                  onSend={(items) => run(async () => {
                    const data = { table_number: table, items };
                    const sent = await svc.addItems({ ...data, client_key: sendKey.current.of(data) });
                    sendKey.current.reset();
                    await changed(sent);
                    return true;
                  }, 'Заказ отправлен на кухню')} />
              </Panel>
            )}
          </div>
        </div>
      </>}
      {view === 'orders' && (
        <div className="bo-pos">
          <Panel title="Счета">
            <div className="bo-row" style={{ alignItems: 'flex-end', marginBottom: 12 }}>
              <Field label="Номер счёта, стол или официант"><Input value={filter.search} onChange={(search) => setFilter({ ...filter, search })} /></Field>
              <Field label="С"><Input type="date" value={filter.from} onChange={(from) => setFilter({ ...filter, from, to: filter.to && filter.to < from ? from : filter.to })} /></Field>
              <Field label="По"><Input type="date" value={filter.to} onChange={(to) => setFilter({ ...filter, to, from: filter.from && filter.from > to ? to : filter.from })} /></Field>
            </div>
            <DataTable rows={history.data?.[0]?.items ? history.data : []} empty="Счетов не нашлось" onRow={setOrder} columns={[
              { title: '№', render: (o) => o.id }, { title: 'Стол', render: (o) => o.table_number },
              { title: 'Открыт', render: (o) => formatDateTime(o.opened_at) }, { title: 'Официант', render: (o) => o.waiter || '—' },
              { title: 'Статус', render: (o) => <Tag tone={ORDER_STATUS[o.status]?.[1]}>{ORDER_STATUS[o.status]?.[0]}</Tag> },
              { title: 'Сумма', num: true, render: (o) => formatMoney(o.total, o.currency) }
            ]} />
          </Panel>
          {order && <OrderCard key={order.id} svc={svc} order={order} methods={floor.data?.payment_methods || []} waiters={floor.data?.waiters} canControl={canControl} onChanged={changed} restaurantName={restaurantName} />}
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
