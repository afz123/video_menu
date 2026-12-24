import React, { useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { Button, DataTable, Field, Input, LinesEditor, Note, Panel, Select, Stat, Tag, newLine, useAction, useRemote } from './shared';
import { collectLines } from './lines';
import { formatMoney, formatPercent } from './format';

export const RecipesPanel = ({ slug }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const [edit, setEdit] = useState(null);
  const [query, setQuery] = useState('');
  const all = useRemote(async () => {
    const [recipes, ingredients] = await Promise.all([svc.recipes(), svc.ingredients()]);
    return { ...recipes, ingredients };
  }, [svc]);
  const { busy, note, run } = useAction(all.reload);
  const { dishes = [], stations = [], ingredients = [], currency, target_food_cost_percent: target } = all.data || {};
  const money = (v) => formatMoney(v, currency);
  const known = dishes.filter((d) => d.food_cost_percent !== null);

  const open = (dish) => run(async () => {
    const r = await svc.recipe(dish.dish_id);
    setEdit({ ...r, name: dish.name, station: r.station || '', cook_minutes: r.cook_minutes ?? '', instructions: r.instructions || '',
      lines: r.lines.length ? r.lines.map((l) => newLine({ ingredient_id: String(l.ingredient_id), quantity: String(l.quantity), modifier_option: l.modifier_option || '' })) : [newLine()] });
  });
  const save = () => run(async () => {
    const empty = edit.lines.every((l) => !l.ingredient_id && !String(l.quantity).trim());
    await svc.saveRecipe(edit.dish_id, { station: edit.station || null, cook_minutes: edit.cook_minutes ? Number(edit.cook_minutes) : null,
      instructions: edit.instructions || null, lines: empty ? [] : collectLines(edit.lines) });
    setEdit(null);
  }, 'Техкарта сохранена');

  return (
    <div className="bo">
      <Note error={all.error} note={note} />
      <div className="bo-stats">
        <Stat label="Блюд с техкартой" value={`${dishes.filter((d) => d.has_recipe).length} из ${dishes.length}`} />
        <Stat label="Средний фудкост меню" value={known.length ? formatPercent(known.reduce((s, d) => s + d.food_cost_percent, 0) / known.length) : '—'} note={target ? `Цель ${formatPercent(target)}` : null} />
        <Stat label="Дороже цели" value={known.filter((d) => d.food_cost_percent > target).length} />
      </div>
      {edit && (
        <Panel title={edit.name} actions={<Button onClick={() => setEdit(null)}>Закрыть</Button>}>
          <div className="bo" style={{ gap: 12 }}>
            <p className="bo-hint">Количество указывайте на одну порцию в единице товара: 200 г говядины при учёте в килограммах — 0,2.</p>
            <LinesEditor ingredients={ingredients.filter((i) => i.is_active)} lines={edit.lines} options={edit.modifier_options}
              onChange={(lines) => setEdit({ ...edit, lines })} quantityLabel="На порцию" />
            <div className="bo-row">
              <Field label="Цех"><Select value={edit.station} placeholder="Не указан" onChange={(v) => setEdit({ ...edit, station: v })} options={stations.map((s) => ({ value: s.code, label: s.name }))} /></Field>
              <Field label="Норматив приготовления, минут"><Input type="number" min="1" value={edit.cook_minutes} onChange={(v) => setEdit({ ...edit, cook_minutes: v })} /></Field>
            </div>
            <Field label="Технология приготовления">
              <textarea className="bo-input" rows={4} value={edit.instructions} onChange={(e) => setEdit({ ...edit, instructions: e.target.value })} />
            </Field>
            <div><Button kind="primary" disabled={busy} onClick={save}>Сохранить техкарту</Button></div>
          </div>
        </Panel>
      )}
      <Panel title="Себестоимость меню" actions={<Input value={query} onChange={setQuery} placeholder="Найти блюдо" aria-label="Найти блюдо" />}>
        <DataTable rows={dishes.filter((d) => d.name.toLowerCase().includes(query.trim().toLowerCase()))} rowKey={(d) => d.dish_id} onRow={open} columns={[
          { title: 'Блюдо', render: (d) => d.name },
          { title: 'Состояние', render: (d) => (!d.has_recipe ? <Tag tone="warning">Нет техкарты</Tag> : d.missing_costs.length ? <Tag tone="warning">Нет цены: {d.missing_costs.join(', ')}</Tag> : <Tag tone="good">Заполнена</Tag>) },
          { title: 'Цена', num: true, render: (d) => money(d.price) }, { title: 'Себестоимость', num: true, render: (d) => money(d.cost) },
          { title: 'Наценка', num: true, render: (d) => money(d.margin) },
          { title: 'Фудкост', num: true, render: (d) => (d.food_cost_percent > target ? <Tag tone="critical">{formatPercent(d.food_cost_percent)}</Tag> : formatPercent(d.food_cost_percent)) },
          { title: target ? `Цена при фудкосте ${formatPercent(target)}` : 'Цена при цели', num: true, render: (d) => money(d.target_price) }
        ]} />
      </Panel>
    </div>
  );
};
