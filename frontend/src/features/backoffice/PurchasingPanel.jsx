import React, { useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, LinesEditor, Note, Panel, Select, Switcher, Tag, newLine, useAction, useRemote } from './shared';
import { ClaimsTable, SupplierAlerts, SupplierCard } from './SupplierCard';
import { collectLines } from './lines';
import { formatDateTime, formatMoney, formatNumber, formatPercent } from './format';

const PURCHASE_STATUS = {
  DRAFT: ['Черновик', ''], SENT: ['Отправлена', 'warning'], PARTIAL: ['Принята частично', 'warning'],
  RECEIVED: ['Принята', 'good'], CANCELLED: ['Отменена', '']
};
const EMPTY = { name: '', contact_person: '', phone: '', email: '', tax_id: '', address: '', bank_details: '', contract_number: '', contract_until: '', payment_terms_days: 0, lead_time_days: 1, notes: '', is_active: true };

const orderText = (p) => [
  `Заявка №${p.id}`, ...p.lines.map((l, i) => `${i + 1}. ${l.name}: ${formatNumber(l.quantity, 3)} ${l.unit}`),
  p.expected_date ? `Поставка: ${p.expected_date}` : null, p.comment || null
].filter(Boolean).join('\n');

export const PurchasingPanel = ({ slug, currency, restaurantName, can = () => true }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('control');
  const [cardId, setCardId] = useState(null);
  const [supplier, setSupplier] = useState(null);
  const [draft, setDraft] = useState(null);     // новая заявка
  const [receipt, setReceipt] = useState(null); // приёмка по заявке
  const all = useRemote(async () => {
    const [suppliers, plan, purchases, ingredients, control, prices] = await Promise.all([
      svc.suppliers(), svc.purchasePlan(), svc.purchases(), svc.ingredients(), svc.supplierControl(), svc.supplierPrices()]);
    return { suppliers, plan, purchases, ingredients, control, prices };
  }, [svc]);
  const { busy, note, run } = useAction(all.reload);
  const money = (v) => formatMoney(v, currency);
  const { suppliers = [], plan = [], purchases = [], ingredients = [], prices = [], control = { alerts: [], claims: [], scores: [] } } = all.data || {};
  const card = suppliers.find((s) => s.id === cardId);
  const score = (id) => control.scores.find((s) => s.supplier_id === id);
  const openCard = (id) => { setSupplier(null); setCardId(id); setView('suppliers'); };
  const openClaims = control.claims.filter((c) => c.status !== 'CLOSED').length;
  const raw = ingredients.filter((i) => i.is_active && i.kind === 'raw');

  const planGroups = Object.values(plan.reduce((acc, p) => {
    const key = p.supplier_id || 0;
    (acc[key] ||= { id: p.supplier_id, name: p.supplier || 'Поставщик не назначен', rows: [] }).rows.push(p);
    return acc;
  }, {}));

  const startDraft = (supplierId, rows = []) => {
    setView('orders');
    setDraft({ supplier_id: supplierId ? String(supplierId) : '', expected_date: '', comment: '',
      lines: rows.length ? rows.map((r) => newLine({ ingredient_id: String(r.ingredient_id), quantity: String(r.suggested), price: String(r.price) })) : [newLine()] });
  };

  return (
    <div className="bo">
      <Switcher value={view} onChange={(v) => { setView(v); setCardId(null); setSupplier(null); }} items={[
        { id: 'control', label: `Контроль${control.alerts.length ? ` (${control.alerts.length})` : ''}` },
        { id: 'plan', label: `Что закупить${plan.length ? ` (${plan.length})` : ''}` }, { id: 'orders', label: 'Заявки' }, { id: 'suppliers', label: 'Поставщики' }, { id: 'prices', label: 'Сравнить цены' }]} />
      <Note error={all.error} note={note} />

      {view === 'control' && all.data && <>
        <Panel title={control.alerts.length ? `Требует внимания: ${control.alerts.length}` : 'Требует внимания'}>
          {control.alerts.length ? <SupplierAlerts rows={control.alerts} onOpen={openCard} /> : <p className="bo-hint">Поставки, оплаты и договоры в порядке.</p>}
        </Panel>
        <Panel title={`Рекламации${openClaims ? `, открытых ${openClaims}` : ''}`}>
          <ClaimsTable rows={control.claims} svc={svc} run={run} busy={busy} currency={currency} withSupplier />
        </Panel>
      </>}

      {view === 'prices' && (
        <Panel title="Цены поставщиков рядом">
          <p className="bo-hint" style={{ marginBottom: 10 }}>Самое дешёвое предложение по каждому товару отмечено. Цены обновляются из накладных и прайс-листов.</p>
          <DataTable rows={prices} empty="Цены появятся после первой накладной или загрузки прайса в карточке поставщика" onRow={(p) => openCard(p.supplier_id)} columns={[
            { title: 'Товар', render: (p) => p.name }, { title: 'Поставщик', render: (p) => p.supplier },
            { title: 'Цена', num: true, render: (p) => {
              const offers = prices.filter((x) => x.ingredient_id === p.ingredient_id);
              const text = `${money(p.price)} за ${p.unit}`;
              return offers.length > 1 && offers.every((x) => Number(x.price) >= Number(p.price)) ? <Tag tone="good">{text}, дешевле всех</Tag> : text;
            } },
            { title: 'Изменение', num: true, render: (p) => (p.change_percent ? `${p.change_percent > 0 ? '+' : ''}${formatPercent(p.change_percent)}` : '—') },
            { title: 'Обновлено', render: (p) => formatDateTime(p.updated_at) }
          ]} />
        </Panel>
      )}

      {view === 'plan' && <>
        <p className="bo-hint">Расчёт по расходу за 14 дней, сроку поставки, минимальному остатку и уже отправленным заявкам.</p>
        {all.data && planGroups.length === 0 && <Panel title="Закупать пока нечего"><p className="bo-hint">Запасов хватает. План появится, когда остатки приблизятся к минимуму.</p></Panel>}
        {planGroups.map((g) => (
          <Panel key={g.name} title={g.name} actions={<Button kind="primary" onClick={() => startDraft(g.id, g.rows)}>Создать заявку</Button>}>
            <DataTable rows={g.rows} rowKey={(r) => r.ingredient_id} columns={[
              { title: 'Товар', render: (r) => r.name },
              { title: 'Остаток', num: true, render: (r) => `${formatNumber(r.stock, 3)} ${r.unit}` },
              { title: 'Расход в день', num: true, render: (r) => formatNumber(r.daily_usage, 3) },
              { title: 'Хватит на', num: true, render: (r) => (r.days_left === null ? '—' : <Tag tone={r.days_left < 2 ? 'critical' : 'warning'}>{formatNumber(r.days_left, 1)} дн.</Tag>) },
              { title: 'Заказать', num: true, render: (r) => `${formatNumber(r.suggested, 3)} ${r.unit}` },
              { title: 'Примерно', num: true, render: (r) => money(r.amount) },
              { title: 'Дешевле у', render: (r) => (r.cheaper ? <Tag tone="good">{r.cheaper.supplier}: {money(r.cheaper.price)}, экономия {money(r.cheaper.saving)}</Tag> : '—') }
            ]} />
          </Panel>
        ))}
      </>}

      {view === 'orders' && <>
        {!draft && !receipt && <div><Button kind="primary" onClick={() => startDraft()}>Новая заявка</Button></div>}
        {draft && (
          <Panel title="Новая заявка" actions={<Button onClick={() => setDraft(null)}>Закрыть</Button>}>
            <div className="bo" style={{ gap: 12 }}>
              <div className="bo-row">
                <Field label="Поставщик"><Select value={draft.supplier_id} placeholder="Выберите" onChange={(v) => setDraft({ ...draft, supplier_id: v })}
                  options={suppliers.filter((s) => s.is_active).map((s) => ({ value: s.id, label: s.name }))} /></Field>
                <Field label="Дата поставки"><Input type="date" value={draft.expected_date} onChange={(v) => setDraft({ ...draft, expected_date: v })} /></Field>
                <Field label="Комментарий"><Input value={draft.comment} onChange={(v) => setDraft({ ...draft, comment: v })} /></Field>
              </div>
              <LinesEditor withPrice ingredients={raw} lines={draft.lines} onChange={(lines) => setDraft({ ...draft, lines })} />
              <div><Button kind="primary" disabled={busy || !draft.supplier_id} onClick={async () => {
                const ok = await run(async () => svc.createPurchase({
                  supplier_id: Number(draft.supplier_id), expected_date: draft.expected_date || null,
                  comment: draft.comment || null, lines: collectLines(draft.lines, { withPrice: true })
                }), 'Заявка сохранена');
                if (ok) setDraft(null);
              }}>Сохранить заявку</Button></div>
            </div>
          </Panel>
        )}
        {receipt && (
          <Panel title={`Приёмка по заявке №${receipt.order.id}, ${receipt.order.supplier}`} actions={<Button onClick={() => setReceipt(null)}>Закрыть</Button>}>
            <div className="bo" style={{ gap: 12 }}>
              <p className="bo-hint">Введите количество и цену из накладной. Брак запишите отдельно: на склад и в долг он не попадёт, а поставщику уйдёт рекламация.</p>
              <Field label="Номер накладной"><Input value={receipt.number} onChange={(v) => setReceipt({ ...receipt, number: v })} /></Field>
              <Field label="Дата, если привезли не сегодня"><Input type="date" value={receipt.date} onChange={(v) => setReceipt({ ...receipt, date: v })} /></Field>
              <LinesEditor withPrice withExpiry withDefect ingredients={raw} lines={receipt.lines} onChange={(lines) => setReceipt({ ...receipt, lines })} quantityLabel="Принято" />
              <div><Button kind="primary" disabled={busy} onClick={async () => {
                const ok = await run(async () => svc.createDocument({
                  doc_type: 'RECEIPT', supplier_id: receipt.order.supplier_id, purchase_order_id: receipt.order.id,
                  external_number: receipt.number || null, doc_date: receipt.date || null, lines: collectLines(receipt.lines, { withPrice: true })
                }), 'Товар принят на склад');
                if (ok) setReceipt(null);
              }}>Провести приёмку</Button></div>
            </div>
          </Panel>
        )}
        <Panel title="Заявки">
          <DataTable rows={purchases} empty="Заявок ещё нет" columns={[
            { title: '№', render: (p) => p.id }, { title: 'Поставщик', render: (p) => p.supplier },
            { title: 'Создана', render: (p) => formatDateTime(p.created_at) },
            { title: 'Состав', render: (p) => p.lines.map((l) => `${l.name} ${formatNumber(l.received_quantity, 3)}/${formatNumber(l.quantity, 3)} ${l.unit}`).join(', ') },
            { title: 'Статус', render: (p) => <Tag tone={PURCHASE_STATUS[p.status][1]}>{PURCHASE_STATUS[p.status][0]}</Tag> },
            { title: 'Сумма', num: true, render: (p) => money(p.total) },
            { title: '', render: (p) => (
              <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
                {p.status === 'DRAFT' && <Button small disabled={busy} onClick={() => run(async () => {
                  await svc.purchaseAction(p.id, 'send');
                  try { await navigator.clipboard.writeText(orderText(p)); return { copied: true }; } catch (_) { return { copied: false }; }
                }, (r) => (r.copied ? 'Заявка отмечена отправленной. Текст скопирован, вставьте его поставщику в мессенджер' : `Заявка отмечена отправленной. Передайте поставщику:\n${orderText(p)}`))}>Отправить</Button>}
                {can('manage_inventory') && ['SENT', 'PARTIAL'].includes(p.status) && <Button small onClick={() => setReceipt({ order: p, number: '', lines: p.lines.filter((l) => l.quantity > l.received_quantity)
                  .map((l) => newLine({ ingredient_id: String(l.ingredient_id), quantity: String(Math.round((l.quantity - l.received_quantity) * 10000) / 10000), price: String(l.price) })) })}>Принять</Button>}
                {['DRAFT', 'SENT', 'PARTIAL'].includes(p.status) && <Button small kind="danger" disabled={busy} onClick={() => window.confirm(`Отменить заявку №${p.id}?`) && run(() => svc.purchaseAction(p.id, 'cancel'), 'Заявка отменена')}>Отменить</Button>}
              </div>
            ) }
          ]} />
        </Panel>
      </>}

      {view === 'suppliers' && <>
        {card && !supplier && <SupplierCard key={card.id} svc={svc} supplier={card} restaurant={restaurantName} purchases={purchases} ingredients={ingredients} currency={currency}
          onEdit={() => setSupplier(card)} onClose={() => setCardId(null)} onChanged={all.reload} />}
        {supplier ? (
          <Panel title={supplier.id ? supplier.name : 'Новый поставщик'} actions={<Button onClick={() => setSupplier(null)}>Закрыть</Button>}>
            <div className="bo" style={{ gap: 12 }}>
              <div className="bo-row">
                {[['name', 'Название'], ['contact_person', 'Контактное лицо'], ['phone', 'Телефон с кодом страны'], ['email', 'Почта'], ['address', 'Адрес'], ['tax_id', 'ИНН'], ['bank_details', 'Банковские реквизиты'], ['contract_number', 'Номер договора']].map(([k, label]) => (
                  <Field key={k} label={label}><Input value={supplier[k]} onChange={(v) => setSupplier({ ...supplier, [k]: v })} /></Field>
                ))}
                <Field label="Договор действует до"><Input type="date" value={supplier.contract_until} onChange={(v) => setSupplier({ ...supplier, contract_until: v })} /></Field>
                <Field label="Отсрочка платежа, дней"><Input type="number" min="0" value={supplier.payment_terms_days} onChange={(v) => setSupplier({ ...supplier, payment_terms_days: v })} /></Field>
                <Field label="Срок поставки, дней"><Input type="number" min="0" value={supplier.lead_time_days} onChange={(v) => setSupplier({ ...supplier, lead_time_days: v })} /></Field>
              </div>
              <Field label="Заметки"><Input value={supplier.notes} onChange={(v) => setSupplier({ ...supplier, notes: v })} /></Field>
              <label className="bo-check"><input type="checkbox" checked={supplier.is_active} onChange={(e) => setSupplier({ ...supplier, is_active: e.target.checked })} />Работаем с поставщиком</label>
              <div><Button kind="primary" disabled={busy || !supplier.name.trim()} onClick={async () => {
                const body = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, supplier[k] === '' ? null : supplier[k]]));
                const ok = await run(() => svc.saveSupplier(supplier.id, { ...body,
                  payment_terms_days: Number(supplier.payment_terms_days) || 0, lead_time_days: Number(supplier.lead_time_days) || 0 }), 'Поставщик сохранён');
                if (ok) setSupplier(null);
              }}>Сохранить</Button></div>
            </div>
          </Panel>
        ) : !card && <div><Button kind="primary" onClick={() => setSupplier({ ...EMPTY })}>Добавить поставщика</Button></div>}
        {!card && <Panel title="Поставщики и расчёты">
          <DataTable rows={suppliers} empty="Добавьте первого поставщика" onRow={(s) => openCard(s.id)} isOff={(s) => !s.is_active} columns={[
            { title: 'Поставщик', render: (s) => s.name }, { title: 'Телефон', render: (s) => s.phone || '—' },
            { title: 'В срок', num: true, render: (s) => formatPercent(score(s.id)?.on_time_percent) }, { title: 'Брак', num: true, render: (s) => formatPercent(score(s.id)?.defect_percent) },
            { title: 'Поставлено', num: true, render: (s) => money(s.received) }, { title: 'Оплачено', num: true, render: (s) => money(s.paid) },
            { title: 'Долг', num: true, render: (s) => money(s.debt) },
            { title: 'Просрочено', num: true, render: (s) => (s.overdue > 0 ? <Tag tone="critical">{money(s.overdue)}</Tag> : '—') }
          ]} />
        </Panel>}
      </>}
    </div>
  );
};
