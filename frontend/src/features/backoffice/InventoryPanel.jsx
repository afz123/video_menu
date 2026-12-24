import React, { useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, LinesEditor, Note, Panel, Select, Stat, Switcher, Tag, newLine, useAction, useRemote } from './shared';
import { collectLines } from './lines';
import { formatDateTime, formatMoney, formatNumber, parseAmount } from './format';
import { byPlace, printInventorySheet } from './inventorySheet';

const DOC_TYPES = [
  { value: 'RECEIPT', label: 'Приходная накладная' }, { value: 'WRITEOFF', label: 'Акт списания' },
  { value: 'INVENTORY', label: 'Инвентаризация' }, { value: 'PRODUCTION', label: 'Акт приготовления' },
  { value: 'TRANSFER', label: 'Перемещение' }, { value: 'SUPPLIER_RETURN', label: 'Возврат поставщику' }
];
const MOVES = { ...Object.fromEntries(DOC_TYPES.map((d) => [d.value, d.label])), SALE: 'Продажа', WASTE: 'Потери' };
const DOC_STATUS = { DRAFT: ['Черновик', ''], POSTED: ['Проведён', 'good'], CANCELLED: ['Отменён', ''] };
const EMPTY = { name: '', kind: 'raw', unit: 'кг', group_name: '', storage_place: '', min_stock: '', default_supplier_id: '', recipe_yield: '1', auto_expand: true, is_active: true };

export const InventoryPanel = ({ slug, currency }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [view, setView] = useState('stock');
  const [query, setQuery] = useState('');
  const [item, setItem] = useState(null);
  const [recipe, setRecipe] = useState([]);
  const [moves, setMoves] = useState(null);
  const [doc, setDoc] = useState(null);
  const [warehouse, setWarehouse] = useState('');
  const all = useRemote(async () => {
    const [ingredients, warehouses, documents] = await Promise.all([svc.ingredients(), svc.warehouses(), svc.documents()]);
    // Право на закупки отдельное: без него склад работает, просто без списка поставщиков
    const suppliers = await svc.suppliers().catch(() => []);
    return { ingredients, warehouses, documents, suppliers };
  }, [svc]);
  const { busy, note, run } = useAction(all.reload);
  const money = (v) => formatMoney(v, currency);
  const { ingredients = [], warehouses = [], documents = [], suppliers = [] } = all.data || {};
  const active = ingredients.filter((i) => i.is_active);
  const shown = ingredients.filter((i) => `${i.name} ${i.group_name || ''} ${i.storage_place || ''}`.toLowerCase().includes(query.trim().toLowerCase()));

  const openItem = (i) => {
    setItem({ ...EMPTY, ...i, min_stock: String(i.min_stock ?? ''), recipe_yield: String(i.recipe_yield ?? 1), default_supplier_id: i.default_supplier_id || '' });
    setRecipe((i.recipe || []).map((l) => newLine({ ingredient_id: String(l.ingredient_id), quantity: String(l.quantity) })));
    setMoves(null);
    if (i.id) run(async () => { setMoves(await svc.movements(i.id)); }).catch(() => {});
  };
  const mainWarehouse = String((warehouses.find((w) => w.is_default) || warehouses[0])?.id || '');
  const startDoc = (type) => {
    const base = { doc_type: type, warehouse_id: mainWarehouse, target_warehouse_id: '', supplier_id: '', reason: '', external_number: '', doc_date: '', lines: [newLine()] };
    // Инвентаризация начинается со всего списка: пропущенная строка не должна считаться нулём
    setDoc(type === 'INVENTORY' ? { ...base, lines: byPlace(active).map((i) => newLine({ ingredient_id: String(i.id), quantity: '' })) } : base);
  };
  const withPrice = doc && ['RECEIPT', 'SUPPLIER_RETURN'].includes(doc.doc_type);

  const saveItem = () => run(async () => {
    const yieldValue = parseAmount(item.recipe_yield);
    const saved = await svc.saveIngredient(item.id, {
      name: item.name, kind: item.kind, unit: item.unit, group_name: item.group_name || null, storage_place: item.storage_place || null, min_stock: parseAmount(item.min_stock) || 0,
      default_supplier_id: item.default_supplier_id ? Number(item.default_supplier_id) : null,
      recipe_yield: yieldValue > 0 ? yieldValue : 1, auto_expand: item.auto_expand, is_active: item.is_active
    });
    if (item.kind === 'semi' && recipe.some((l) => l.ingredient_id)) await svc.saveSemiRecipe(saved.id, collectLines(recipe));
    setItem(null);
  }, 'Сохранено');

  const saveDoc = (post) => run(async () => {
    const lines = doc.doc_type === 'INVENTORY' ? doc.lines.filter((l) => String(l.quantity).trim()) : doc.lines;
    await svc.createDocument({
      doc_type: doc.doc_type, warehouse_id: Number(doc.warehouse_id), post,
      target_warehouse_id: doc.target_warehouse_id ? Number(doc.target_warehouse_id) : null,
      supplier_id: withPrice && doc.supplier_id ? Number(doc.supplier_id) : null,
      reason: doc.reason || null, external_number: doc.external_number || null, doc_date: doc.doc_date || null,
      lines: collectLines(lines, { withPrice, allowZero: doc.doc_type === 'INVENTORY' })
    });
    setDoc(null);
  }, post ? 'Документ проведён, остатки обновлены' : 'Черновик сохранён');

  return (
    <div className="bo">
      <Switcher value={view} onChange={setView} items={[{ id: 'stock', label: 'Остатки' }, { id: 'documents', label: 'Документы' }, { id: 'warehouses', label: 'Склады' }]} />
      <Note error={all.error} note={note} />
      {view === 'stock' && <>
        <div className="bo-stats">
          <Stat label="Запасы на сумму" value={money(ingredients.reduce((s, i) => s + Number(i.value), 0))} />
          <Stat label="Ниже минимума" value={ingredients.filter((i) => i.is_low).length} />
          <Stat label="Отрицательный остаток" value={ingredients.filter((i) => i.quantity < 0).length} />
        </div>
        {item ? (
          <Panel title={item.id ? item.name : 'Новый товар'} actions={<Button onClick={() => setItem(null)}>Закрыть</Button>}>
            <div className="bo" style={{ gap: 12 }}>
              <div className="bo-row">
                <Field label="Название"><Input value={item.name} onChange={(v) => setItem({ ...item, name: v })} /></Field>
                <Field label="Тип"><Select value={item.kind} onChange={(v) => setItem({ ...item, kind: v })} options={[{ value: 'raw', label: 'Сырьё или товар' }, { value: 'semi', label: 'Полуфабрикат' }]} /></Field>
                <Field label="Единица"><Select value={item.unit} onChange={(v) => setItem({ ...item, unit: v })} options={['кг', 'г', 'л', 'мл', 'шт', 'порция'].map((u) => ({ value: u, label: u }))} /></Field>
                <Field label="Группа"><Input value={item.group_name} onChange={(v) => setItem({ ...item, group_name: v })} /></Field>
                <Field label="Место хранения"><Input value={item.storage_place} placeholder="Холодильник 2, полка 1" onChange={(v) => setItem({ ...item, storage_place: v })} /></Field>
                <Field label="Минимальный остаток"><Input value={item.min_stock} inputMode="decimal" onChange={(v) => setItem({ ...item, min_stock: v })} /></Field>
                {item.kind === 'raw' && <Field label="Основной поставщик"><Select value={item.default_supplier_id} placeholder="Не выбран" onChange={(v) => setItem({ ...item, default_supplier_id: v })} options={suppliers.map((s) => ({ value: s.id, label: s.name }))} /></Field>}
              </div>
              {item.kind === 'semi' && <>
                <Field label={`Выход по техкарте, ${item.unit}`}><Input value={item.recipe_yield} inputMode="decimal" onChange={(v) => setItem({ ...item, recipe_yield: v })} /></Field>
                <LinesEditor ingredients={active.filter((i) => i.id !== item.id)} lines={recipe} onChange={setRecipe} />
                <label className="bo-check"><input type="checkbox" checked={item.auto_expand} onChange={(e) => setItem({ ...item, auto_expand: e.target.checked })} />Списывать сырьё сразу при продаже, без актов приготовления</label>
              </>}
              <label className="bo-check"><input type="checkbox" checked={item.is_active} onChange={(e) => setItem({ ...item, is_active: e.target.checked })} />Используется</label>
              <div><Button kind="primary" disabled={busy || !item.name.trim()} onClick={saveItem}>Сохранить</Button></div>
              {moves && <>
                <h3>Движения</h3>
                <DataTable rows={moves} empty="Движений ещё не было" columns={[
                  { title: 'Когда', render: (m) => formatDateTime(m.created_at) }, { title: 'Операция', render: (m) => MOVES[m.kind] || m.kind },
                  { title: 'Основание', render: (m) => (m.order_id ? `Счёт №${m.order_id}` : `Документ №${m.document_id}`) },
                  { title: 'Количество', num: true, render: (m) => formatNumber(m.quantity, 3) }, { title: 'Сумма', num: true, render: (m) => money(m.amount) }
                ]} />
              </>}
            </div>
          </Panel>
        ) : (
          <div className="bo-row"><Button kind="primary" onClick={() => openItem({ ...EMPTY })}>Добавить товар</Button>
            <div style={{ flex: '1 1 220px' }}><Input value={query} onChange={setQuery} placeholder="Найти товар" aria-label="Найти товар" /></div></div>
        )}
        <Panel title="Остатки">
          <DataTable rows={shown} empty="Добавьте продукты, чтобы вести склад" onRow={openItem} isOff={(i) => !i.is_active} columns={[
            { title: 'Товар', render: (i) => <>{i.name} {i.kind === 'semi' && <Tag>П/Ф</Tag>}</> }, { title: 'Группа', render: (i) => i.group_name || '—' }, { title: 'Место', render: (i) => i.storage_place || '—' },
            { title: 'Остаток', num: true, render: (i) => (i.quantity < 0 || i.is_low ? <Tag tone={i.quantity < 0 ? 'critical' : 'warning'}>{formatNumber(i.quantity, 3)} {i.unit}</Tag> : `${formatNumber(i.quantity, 3)} ${i.unit}`) },
            { title: 'Минимум', num: true, render: (i) => formatNumber(i.min_stock, 3) },
            { title: 'Себестоимость', num: true, render: (i) => money(i.avg_cost) }, { title: 'Сумма', num: true, render: (i) => money(i.value) }
          ]} />
        </Panel>
      </>}
      {view === 'documents' && <>
        {!doc && <div className="bo-row">{DOC_TYPES.map((t) => <Button key={t.value} onClick={() => startDoc(t.value)}>{t.label}</Button>)}</div>}
        {doc && (
          <Panel title={MOVES[doc.doc_type]} actions={<Button onClick={() => setDoc(null)}>Закрыть</Button>}>
            <div className="bo" style={{ gap: 12 }}>
              <div className="bo-row">
                <Field label="Склад"><Select value={doc.warehouse_id} onChange={(v) => setDoc({ ...doc, warehouse_id: v })} options={warehouses.map((w) => ({ value: w.id, label: w.name }))} /></Field>
                {doc.doc_type === 'TRANSFER' && <Field label="Куда"><Select value={doc.target_warehouse_id} placeholder="Выберите" onChange={(v) => setDoc({ ...doc, target_warehouse_id: v })} options={warehouses.map((w) => ({ value: w.id, label: w.name }))} /></Field>}
                {withPrice && <Field label="Поставщик"><Select value={doc.supplier_id} placeholder="Выберите" onChange={(v) => setDoc({ ...doc, supplier_id: v })} options={suppliers.map((s) => ({ value: s.id, label: s.name }))} /></Field>}
                {withPrice && <Field label="Номер накладной"><Input value={doc.external_number} onChange={(v) => setDoc({ ...doc, external_number: v })} /></Field>}
                {(withPrice || doc.doc_type === 'WRITEOFF') && <Field label="Дата, если не сегодня"><Input type="date" value={doc.doc_date} onChange={(v) => setDoc({ ...doc, doc_date: v })} /></Field>}
                <Field label={doc.doc_type === 'WRITEOFF' ? 'Причина списания' : 'Комментарий'}><Input value={doc.reason} onChange={(v) => setDoc({ ...doc, reason: v })} /></Field>
              </div>
              {doc.doc_type === 'INVENTORY' && <div className="bo-row bo-between">
                <p className="bo-hint">Введите фактический остаток. Строки без количества не изменятся. Список идёт по местам хранения.</p>
                <Button onClick={() => printInventorySheet(active, new Date())}>Распечатать лист подсчёта</Button>
              </div>}
              <LinesEditor withPrice={withPrice} withDefect={doc.doc_type === 'RECEIPT'} withExpiry={['RECEIPT', 'PRODUCTION'].includes(doc.doc_type)} lines={doc.lines} onChange={(lines) => setDoc({ ...doc, lines })}
                ingredients={doc.doc_type === 'PRODUCTION' ? active.filter((i) => i.kind === 'semi') : active}
                quantityLabel={doc.doc_type === 'INVENTORY' ? 'По факту' : 'Количество'} />
              <div className="bo-row"><Button kind="primary" disabled={busy} onClick={() => saveDoc(true)}>Провести</Button><Button disabled={busy} onClick={() => saveDoc(false)}>Сохранить черновик</Button></div>
            </div>
          </Panel>
        )}
        <Panel title="Складские документы">
          <DataTable rows={documents} empty="Документов ещё нет" isOff={(d) => d.status === 'CANCELLED'} columns={[
            { title: '№', render: (d) => d.id }, { title: 'Документ', render: (d) => d.title }, { title: 'Когда', render: (d) => formatDateTime(d.posted_at || d.created_at) },
            { title: 'Поставщик или причина', render: (d) => [d.supplier, d.reason].filter(Boolean).join(', ') || '—' },
            { title: 'Состав', render: (d) => d.lines.map((l) => `${l.name} ${formatNumber(l.quantity, 3)} ${l.unit}`).slice(0, 4).join(', ') + (d.lines.length > 4 ? ` и ещё ${d.lines.length - 4}` : '') },
            { title: 'Статус', render: (d) => <Tag tone={DOC_STATUS[d.status][1]}>{DOC_STATUS[d.status][0]}</Tag> }, { title: 'Сумма', num: true, render: (d) => money(d.total) },
            { title: '', render: (d) => (
              <div className="bo-row" style={{ flexWrap: 'nowrap' }}>
                {d.status === 'DRAFT' && <Button small disabled={busy} onClick={() => run(() => svc.documentAction(d.id, 'post'), 'Документ проведён')}>Провести</Button>}
                {d.status !== 'CANCELLED' && <Button small kind="danger" disabled={busy} onClick={() => window.confirm(`Отменить документ №${d.id}? Остатки вернутся.`) && run(() => svc.documentAction(d.id, 'cancel'), 'Документ отменён')}>Отменить</Button>}
              </div>
            ) }
          ]} />
        </Panel>
      </>}
      {view === 'warehouses' && (
        <Panel title="Склады">
          <DataTable rows={warehouses} columns={[{ title: 'Склад', render: (w) => w.name }, { title: '', render: (w) => (w.is_default ? <Tag tone="good">Продажи списываются отсюда</Tag> : '') }]} />
          <div className="bo-row" style={{ alignItems: 'flex-end', marginTop: 12 }}>
            <Field label="Новый склад"><Input value={warehouse} onChange={setWarehouse} /></Field>
            <Button kind="primary" disabled={busy || !warehouse.trim()} onClick={() => run(async () => { await svc.createWarehouse({ name: warehouse }); setWarehouse(''); }, 'Склад добавлен')}>Добавить</Button>
          </div>
        </Panel>
      )}
    </div>
  );
};
