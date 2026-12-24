import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { menuService } from '../../services/menuService';
import { formatNumber } from '../backoffice/format';
import './kds.css';

const amount = (value, unit) => `${formatNumber(value, 3)} ${unit}`;

const Sheet = ({ title, onClose, children }) => {
  useEffect(() => {
    const close = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);
  return (
    <div className="kds-overlay" onClick={onClose}>
      <section className="kds-sheet" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <header><h2>{title}</h2><button type="button" className="kds-btn" onClick={onClose} aria-label="Закрыть"><X size={22} /></button></header>
        {children}
      </section>
    </div>
  );
};

/** Блюдо из тикета: состав, технология и стоп-лист. */
export const DishSheet = ({ slug, item, showRecipe, canStop, isStopped, onToggleStop, onClose }) => {
  const [recipe, setRecipe] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const options = (item.chosen_options || []).map((o) => (typeof o === 'string' ? o : o.name));
  useEffect(() => {
    if (!showRecipe) return undefined;
    let alive = true;
    menuService.getKitchenRecipe(slug, item.dishId).then((r) => alive && setRecipe(r)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [slug, item.dishId, showRecipe]);
  // Состав по выбранной опции повару нужен только тогда, когда гость её выбрал
  const lines = (recipe?.lines || []).filter((l) => !l.option || options.includes(l.option));
  const portions = Number(item.quantity) || 1;
  return (
    <Sheet title={item.name} onClose={onClose}>
      {showRecipe && <>
        {error && <p className="kds-error" role="alert">{error}</p>}
        {!recipe && !error && <p>Открываем техкарту…</p>}
        {recipe && (lines.length ? (
          <table><thead><tr><th>Продукт</th><th>На порцию</th>{portions > 1 && <th>На {portions}</th>}</tr></thead>
            <tbody>{lines.map((l, i) => <tr key={i}><td>{l.name}{l.option ? ` (${l.option})` : ''}</td><td>{amount(l.quantity, l.unit)}</td>{portions > 1 && <td>{amount(l.quantity * portions, l.unit)}</td>}</tr>)}</tbody></table>
        ) : <p>Состав не заполнен. Его вносят в панели управления, раздел «Техкарты».</p>)}
        {recipe?.cook_minutes && <p>Готовить {recipe.cook_minutes} мин</p>}
        {recipe?.instructions && <p className="kds-text">{recipe.instructions}</p>}
      </>}
      {canStop && (
        <button type="button" className={`kds-btn wide ${isStopped ? '' : 'danger'}`} disabled={busy} onClick={async () => {
          setBusy(true);
          setError(null);
          try { await onToggleStop(item.dishId); onClose(); } catch (e) { setError(e.message); setBusy(false); }
        }}>{isStopped ? 'Вернуть в продажу' : 'Поставить на стоп: гости не смогут заказать'}</button>
      )}
      {canStop && !showRecipe && error && <p className="kds-error" role="alert">{error}</p>}
    </Sheet>
  );
};

const Block = ({ title, rows, children }) => rows.length > 0 && (
  <><h3>{title}</h3><ul>{rows.map((r, i) => <li key={i}>{children(r)}</li>)}</ul></>
);

/** Сводка смены: что заготовить, что использовать первым, чего не хватит. */
export const KitchenBoard = ({ board, error, canStop, onToggleStop, onClose }) => {
  const [failed, setFailed] = useState(null);
  const expiry = (x) => (x.days_left < 0 ? 'срок вышел, спишите' : x.days_left === 0 ? 'сегодня последний день' : `осталось ${x.days_left} дн.`);
  const empty = board && !['prepare', 'expiring', 'running_out', 'arriving', 'stopped'].some((k) => board[k].length);
  return (
    <Sheet title="Сводка кухни" onClose={onClose}>
      {(error || failed) && <p className="kds-error" role="alert">{failed || error}</p>}
      {!board && !error && <p>Собираем сводку…</p>}
      {empty && <p>Всё в порядке: запасы есть, сроки в норме, стоп-лист пуст.</p>}
      {board && <>
        <Block title="Заготовить" rows={board.prepare}>{(x) => <><b>{x.name}</b> {amount(x.quantity, x.unit)}, сейчас {amount(x.stock, x.unit)}</>}</Block>
        <Block title="Использовать первым" rows={board.expiring}>{(x) => <><b>{x.name}</b> {amount(x.quantity, x.unit)}, {expiry(x)}</>}</Block>
        <Block title="Заканчивается" rows={board.running_out}>{(x) => <><b>{x.name}</b> {amount(x.stock, x.unit)}{x.days_left !== null && `, хватит на ${formatNumber(x.days_left, 1)} дн.`}</>}</Block>
        <Block title="Ждём поставку" rows={board.arriving}>{(x) => <><b>{x.supplier}</b>{x.late_days > 0 && ` опаздывает на ${x.late_days} дн.`}: {x.items.join(', ')}</>}</Block>
        <Block title="На стопе" rows={board.stopped}>{(x) => (
          <span className="kds-line"><b>{x.name}</b>{canStop && <button type="button" className="kds-btn" onClick={async () => {
            setFailed(null);
            try { await onToggleStop(x.dish_id); } catch (e) { setFailed(e.message); }
          }}>Вернуть в продажу</button>}</span>
        )}</Block>
        {!board.has_stock && <p>Остатки, заготовки и сроки появятся здесь, когда подключён модуль «Склад и закупки».</p>}
      </>}
    </Sheet>
  );
};
