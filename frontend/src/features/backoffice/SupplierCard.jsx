import React, { useMemo, useState } from 'react';
import { formatDateTime, formatMoney, formatNumber, formatPercent, parseAmount } from './format';
import { supplierMessages, whatsappLink } from './supplierMessages';
import { Button, DataTable, Field, Input, Note, Panel, Select, Stat, Switcher, Tag, useAction, useRemote } from './shared';

export const CLAIM_STATUS = { OPEN: ['Не предъявлена', 'warning'], SENT: ['Ждём решения', 'warning'], CLOSED: ['Закрыта', 'good'] };
export const RESOLUTIONS = [{ value: 'REPLACED', label: 'Заменили' }, { value: 'DISCOUNT', label: 'Скидка или возврат денег' }, { value: 'REJECTED', label: 'Отказали' }];
const NOTE_KINDS = [{ value: 'TASK', label: 'Сделать' }, { value: 'CALL', label: 'Звонок' }, { value: 'NOTE', label: 'Заметка' }];
const day = (iso) => (iso ? iso.split('-').reverse().join('.') : '—');

export const SupplierAlerts = ({ rows, onOpen }) => rows.map((a, i) => (
  <div className="bo-insight" key={i}>
    <div>
      <Tag tone={a.severity === 'info' ? '' : a.severity}>{{ critical: 'Срочно', warning: 'Внимание', info: 'Напоминание' }[a.severity]}</Tag>
      <p>{onOpen ? `${a.supplier}: ` : ''}{a.text}</p>
      <span className="bo-hint">{a.action}</span>
    </div>
    {onOpen && <Button small onClick={() => onOpen(a.supplier_id)}>Открыть</Button>}
  </div>
));

export const ClaimsTable = ({ rows, svc, run, busy, currency, withSupplier }) => {
  const [closing, setClosing] = useState({});
  return (
    <DataTable rows={rows} empty="Рекламаций нет. Брак отмечается при приёмке товара" isOff={(c) => c.status === 'CLOSED'} columns={[
      ...(withSupplier ? [{ title: 'Поставщик', render: (c) => c.supplier }] : []),
      { title: 'Когда', render: (c) => formatDateTime(c.created_at) }, { title: 'Товар', render: (c) => `${c.name}, ${formatNumber(c.quantity, 3)} ${c.unit}` },
      { title: 'Что не так', render: (c) => c.reason }, { title: 'Сумма', num: true, render: (c) => formatMoney(c.amount, currency) },
      { title: 'Статус', render: (c) => <Tag tone={CLAIM_STATUS[c.status][1]}>{c.resolution || CLAIM_STATUS[c.status][0]}</Tag> },
      { title: '', render: (c) => c.status !== 'CLOSED' && (
        <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
          {c.status === 'OPEN' && <Button small disabled={busy} onClick={() => run(() => svc.claimAction(c.id, { status: 'SENT' }), 'Отмечено: рекламация отправлена')}>Отправлена</Button>}
          <Select aria-label="Чем закончилось" value={closing[c.id] || ''} placeholder="Чем закончилось" options={RESOLUTIONS} onChange={(v) => setClosing({ ...closing, [c.id]: v })} />
          <Button small disabled={busy || !closing[c.id]} onClick={() => run(() => svc.claimAction(c.id, { status: 'CLOSED', resolution: closing[c.id] }), 'Рекламация закрыта')}>Закрыть</Button>
        </div>
      ) }
    ]} />
  );
};

const Messages = ({ supplier, restaurant, purchases, card }) => {
  const options = supplierMessages({ supplier, restaurant, purchases, claims: card.claims, score: card.score });
  const [id, setId] = useState(options[0].id);
  const [draft, setDraft] = useState({});
  const [copied, setCopied] = useState(null);
  const text = draft[id] ?? options.find((o) => o.id === id)?.text ?? '';
  const link = whatsappLink(supplier.phone, text);
  return (
    <Panel title="Написать поставщику">
      <div className="bo" style={{ gap: 12 }}>
        <Switcher value={id} onChange={(v) => { setId(v); setCopied(null); }} items={options.map((o) => ({ id: o.id, label: o.title }))} />
        <textarea className="bo-input" rows={6} aria-label="Текст сообщения" value={text} onChange={(e) => setDraft({ ...draft, [id]: e.target.value })} />
        <div className="bo-row">
          {link && <a className="bo-btn primary" href={link} target="_blank" rel="noopener noreferrer">Открыть в WhatsApp</a>}
          <Button onClick={async () => {
            try { await navigator.clipboard.writeText(text); setCopied('Текст скопирован'); } catch (_) { setCopied('Браузер не дал скопировать. Выделите текст вручную'); }
          }}>Скопировать</Button>
          {supplier.phone && <a className="bo-btn" href={`tel:${supplier.phone}`}>Позвонить {supplier.phone}</a>}
          {copied && <span className="bo-hint" role="status">{copied}</span>}
        </div>
        {!supplier.phone && <p className="bo-hint">Добавьте телефон в реквизитах, чтобы писать и звонить отсюда.</p>}
      </div>
    </Panel>
  );
};

/** Файл из Excel на Windows часто приходит в кодировке 1251 */
export const decodeText = (buffer) => {
  const text = new TextDecoder('utf-8').decode(buffer);
  return text.includes('\ufffd') ? new TextDecoder('windows-1251').decode(buffer) : text;
};

const Prices = ({ svc, supplier, card, ingredients, currency, run, busy }) => {
  const [text, setText] = useState('');
  const [found, setFound] = useState(null);
  const [manual, setManual] = useState({ ingredient_id: '', price: '', min_quantity: '' });
  const options = ingredients.map((i) => ({ value: i.id, label: `${i.name}, ${i.unit}` }));
  const ready = (found?.rows || []).filter((r) => r.ingredient_id);
  return (
    <>
      <Panel title="Прайс-лист">
        <DataTable rows={card.prices} empty="Цен ещё нет. Они появятся после первой накладной, или загрузите прайс" columns={[
          { title: 'Товар', render: (p) => p.name }, { title: 'Цена', num: true, render: (p) => `${formatMoney(p.price, currency)} за ${p.unit}` },
          { title: 'Изменение', num: true, render: (p) => (p.change_percent ? <Tag tone={p.change_percent > 0 ? 'warning' : 'good'}>{p.change_percent > 0 ? '+' : ''}{formatPercent(p.change_percent)}</Tag> : '—') },
          { title: 'У других от', num: true, render: (p) => (p.best_elsewhere === null || p.best_elsewhere === undefined ? '—'
            : Number(p.best_elsewhere) < Number(p.price) ? <Tag tone="warning">{formatMoney(p.best_elsewhere, currency)}, дешевле</Tag> : formatMoney(p.best_elsewhere, currency)) },
          { title: 'Мин. заказ', num: true, render: (p) => (Number(p.min_quantity) ? `${formatNumber(p.min_quantity, 3)} ${p.unit}` : '—') },
          { title: 'Обновлено', render: (p) => formatDateTime(p.updated_at) },
          { title: '', render: (p) => <Button small kind="danger" disabled={busy} onClick={() => run(() => svc.deletePrice(p.id), 'Цена удалена')}>Убрать</Button> }
        ]} />
        <div className="bo-row" style={{ alignItems: 'flex-end', marginTop: 14 }}>
          <Field label="Товар"><Select value={manual.ingredient_id} placeholder="Выберите" options={options} onChange={(v) => setManual({ ...manual, ingredient_id: v })} /></Field>
          <Field label="Цена за единицу"><Input value={manual.price} inputMode="decimal" onChange={(v) => setManual({ ...manual, price: v })} /></Field>
          <Field label="Минимальный заказ"><Input value={manual.min_quantity} inputMode="decimal" onChange={(v) => setManual({ ...manual, min_quantity: v })} /></Field>
          <Button disabled={busy || !manual.ingredient_id || !(parseAmount(manual.price) > 0)} onClick={async () => {
            const ok = await run(() => svc.savePrices(supplier.id, [{ ingredient_id: Number(manual.ingredient_id), price: parseAmount(manual.price), min_quantity: parseAmount(manual.min_quantity) }]), 'Цена сохранена');
            if (ok) setManual({ ingredient_id: '', price: '', min_quantity: '' });
          }}>Сохранить цену</Button>
        </div>
      </Panel>
      <Panel title="Загрузить прайс">
        <div className="bo" style={{ gap: 12 }}>
          <p className="bo-hint">Скопируйте столбцы из Excel и вставьте сюда: название, цена, минимальный заказ. Или выберите файл CSV.</p>
          <textarea className="bo-input" rows={5} aria-label="Прайс-лист" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="bo-row">
            <input type="file" accept=".csv,.txt" aria-label="Файл прайса" onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) setText(decodeText(await file.arrayBuffer()));
            }} />
            <Button disabled={busy || !text.trim()} onClick={() => run(async () => setFound(await svc.readPriceList(supplier.id, text)))}>Разобрать</Button>
          </div>
          {found && <>
            <p className="bo-hint">Совпало с номенклатурой: {ready.length} из {found.rows.length}. Остальным выберите товар или оставьте пустым, тогда строка пропустится.</p>
            <DataTable rows={found.rows} rowKey={(r) => r.row} columns={[
              { title: 'В прайсе', render: (r) => r.name }, { title: 'Цена', num: true, render: (r) => formatMoney(r.price, currency) },
              { title: 'Наш товар', render: (r) => <Select aria-label={`Товар для «${r.name}»`} value={r.ingredient_id || ''} placeholder="Пропустить" options={options}
                onChange={(v) => setFound({ ...found, rows: found.rows.map((x) => (x.row === r.row ? { ...x, ingredient_id: v ? Number(v) : null } : x)) })} /> }
            ]} />
            {found.skipped.length > 0 && <p className="bo-hint">Не разобраны: {found.skipped.map((s) => `строка ${s.row}, ${s.name} (${s.reason.toLowerCase()})`).join('; ')}</p>}
            <div><Button kind="primary" disabled={busy || !ready.length} onClick={async () => {
              const ok = await run(() => svc.savePrices(supplier.id, ready.map(({ ingredient_id, price, min_quantity }) => ({ ingredient_id, price, min_quantity }))), (r) => `Сохранено цен: ${r.saved}, изменилось: ${r.changed}`);
              if (ok) { setFound(null); setText(''); }
            }}>Сохранить {ready.length} цен</Button></div>
          </>}
        </div>
      </Panel>
    </>
  );
};

const Journal = ({ svc, supplier, card, run, busy }) => {
  const [form, setForm] = useState({ kind: 'TASK', text: '', due_date: '' });
  return (
    <Panel title="Дела и звонки">
      <div className="bo-row" style={{ alignItems: 'flex-end', marginBottom: 12 }}>
        <Field label="Вид"><Select value={form.kind} options={NOTE_KINDS} onChange={(v) => setForm({ ...form, kind: v })} /></Field>
        <Field label="Текст"><Input value={form.text} onChange={(v) => setForm({ ...form, text: v })} /></Field>
        {form.kind === 'TASK' && <Field label="Срок"><Input type="date" value={form.due_date} onChange={(v) => setForm({ ...form, due_date: v })} /></Field>}
        <Button kind="primary" disabled={busy || form.text.trim().length < 2 || (form.kind === 'TASK' && !form.due_date)} onClick={async () => {
          const ok = await run(() => svc.createSupplierNote(supplier.id, { ...form, due_date: form.kind === 'TASK' ? form.due_date : null }), 'Запись добавлена');
          if (ok) setForm({ kind: form.kind, text: '', due_date: '' });
        }}>Добавить</Button>
      </div>
      <DataTable rows={card.notes} empty="Записей ещё нет" isOff={(n) => n.is_done} columns={[
        { title: 'Вид', render: (n) => NOTE_KINDS.find((k) => k.value === n.kind)?.label }, { title: 'Текст', render: (n) => n.text },
        { title: 'Срок', render: (n) => day(n.due_date) }, { title: 'Записано', render: (n) => `${formatDateTime(n.created_at)}, ${n.created_by || '—'}` },
        { title: '', render: (n) => n.kind === 'TASK' && <Button small disabled={busy} onClick={() => run(() => svc.toggleSupplierNote(n.id))}>{n.is_done ? 'Вернуть' : 'Сделано'}</Button> }
      ]} />
    </Panel>
  );
};

/** Брак, найденный после приёмки: в накладную его уже не добавить. */
const NewClaim = ({ svc, supplier, ingredients, run, busy }) => {
  const [form, setForm] = useState({});
  const set = (key) => (value) => setForm({ ...form, [key]: value });
  const ready = form.ingredient_id && parseAmount(form.quantity) > 0 && (form.reason || '').trim().length > 1;
  return (
    <Panel title="Новая рекламация">
      <div className="bo-row" style={{ alignItems: 'flex-end' }}>
        <Field label="Товар"><Select value={form.ingredient_id} placeholder="Выберите" onChange={set('ingredient_id')} options={ingredients.map((i) => ({ value: i.id, label: `${i.name}, ${i.unit}` }))} /></Field>
        <Field label="Количество"><Input value={form.quantity} inputMode="decimal" onChange={set('quantity')} /></Field>
        <Field label="Цена за единицу"><Input value={form.price} inputMode="decimal" onChange={set('price')} /></Field>
        <Field label="Что не так"><Input value={form.reason} onChange={set('reason')} /></Field>
        <Button kind="primary" disabled={busy || !ready} onClick={async () => {
          const ok = await run(() => svc.createClaim(supplier.id, { ingredient_id: Number(form.ingredient_id), quantity: parseAmount(form.quantity), price: parseAmount(form.price) || 0, reason: form.reason.trim() }), 'Рекламация записана');
          if (ok) setForm({});
        }}>Записать</Button>
      </div>
      <p className="bo-hint">Рекламация не меняет остаток. Испорченный товар спишите на складе или оформите возврат поставщику.</p>
    </Panel>
  );
};

/** Карточка поставщика: надёжность, переписка, цены, брак, дела и расчёты. */
export const SupplierCard = ({ svc, supplier, restaurant, purchases, ingredients, currency, onEdit, onClose, onChanged }) => {
  const [view, setView] = useState('main');
  const remote = useRemote(() => svc.supplierCard(supplier.id), [svc, supplier.id]);
  const { busy, note, run } = useAction(async () => { await Promise.all([remote.reload(), onChanged?.()]); });
  const raw = useMemo(() => ingredients.filter((i) => i.is_active && i.kind === 'raw'), [ingredients]);
  const card = remote.data;
  const money = (v) => formatMoney(v, currency);
  return (
    <>
      <div className="bo-row bo-between">
        <div className="bo-row"><Button onClick={onClose}>Все поставщики</Button><h2 className="bo-title">{supplier.name}</h2>{!supplier.is_active && <Tag>Не работаем</Tag>}</div>
        <Button onClick={onEdit}>Изменить реквизиты</Button>
      </div>
      <p className="bo-hint">{[supplier.contact_person, supplier.phone, supplier.address, supplier.contract_number && `договор ${supplier.contract_number}${supplier.contract_until ? ` до ${day(supplier.contract_until)}` : ''}`,
        `отсрочка ${supplier.payment_terms_days} дн.`].filter(Boolean).join(', ')}</p>
      <Note error={remote.error} note={note} />
      {card && <>
        <div className="bo-stats">
          <Stat label="Привозит в срок" value={formatPercent(card.score.on_time_percent)} note={card.score.deliveries ? `Приёмок по заявкам: ${card.score.deliveries}` : 'Нужны заявки с датой поставки'} />
          <Stat label="Брак" value={formatPercent(card.score.defect_percent)} note={money(card.score.defect_amount)} />
          <Stat label="Поставлено" value={money(card.score.received)} />
          <Stat label="Наш долг" value={money(card.score.debt)} note={Number(card.score.overdue) > 0 ? `Просрочено ${money(card.score.overdue)}` : null} />
        </div>
        {card.alerts.length > 0 && <Panel title="Что требует внимания"><SupplierAlerts rows={card.alerts} /></Panel>}
        <Switcher value={view} onChange={setView} items={[{ id: 'main', label: 'Написать' }, { id: 'prices', label: `Цены (${card.prices.length})` },
          { id: 'claims', label: `Рекламации (${card.claims.length})` }, { id: 'notes', label: 'Дела и звонки' }, { id: 'money', label: 'Накладные и оплаты' }]} />
        {view === 'main' && <Messages supplier={supplier} restaurant={restaurant} purchases={purchases} card={card} />}
        {view === 'prices' && <Prices svc={svc} supplier={supplier} card={card} ingredients={raw} currency={currency} run={run} busy={busy} />}
        {view === 'claims' && <NewClaim svc={svc} supplier={supplier} ingredients={raw} run={run} busy={busy} />}
        {view === 'claims' && <Panel title="Рекламации"><ClaimsTable rows={card.claims} svc={svc} run={run} busy={busy} currency={currency} /></Panel>}
        {view === 'notes' && <Journal svc={svc} supplier={supplier} card={card} run={run} busy={busy} />}
        {view === 'money' && <div className="bo-grid">
          <Panel title="Накладные и возвраты"><DataTable rows={card.documents} empty="Поставок ещё не было" columns={[
            { title: 'Документ', render: (d) => `${d.doc_type === 'RECEIPT' ? 'Приход' : 'Возврат'} №${d.id}${d.external_number ? `, накл. ${d.external_number}` : ''}` },
            { title: 'Когда', render: (d) => formatDateTime(d.posted_at) }, { title: 'Сумма', num: true, render: (d) => money(d.total) }]} /></Panel>
          <Panel title="Оплаты"><DataTable rows={card.payments} empty="Оплат ещё не было. Их вносят в разделе «Финансы»" columns={[
            { title: 'Когда', render: (p) => formatDateTime(p.occurred_at) }, { title: 'Комментарий', render: (p) => p.comment || '—' }, { title: 'Сумма', num: true, render: (p) => money(p.amount) }]} /></Panel>
        </div>}
      </>}
    </>
  );
};
