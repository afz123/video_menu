import React, { useState } from 'react';
import { ArrowDown, ArrowUp, Edit2, Plus, Trash2, Utensils } from 'lucide-react';
import { formatMoney } from '../backoffice/format';
import { Button, Card, Empty, PageHead, Segments, Switch } from './ui';

const titleOf = (name) => name?.ru || name?.en || Object.values(name || {})[0] || 'Без названия';

/** Поиск по названию на любом языке и по разделу. */
export const findDishes = (dishes, query, categoryId) => {
  const text = query.trim().toLowerCase();
  return dishes.filter((dish) => (categoryId === 'all' || String(dish.category_id) === categoryId)
    && (!text || [...Object.values(dish.name || {}), dish.categoryName].some((s) => String(s || '').toLowerCase().includes(text))));
};

const groupsLabel = (n) => {
  const tail = n % 100 > 10 && n % 100 < 20 ? 0 : n % 10;
  return `${n} ${tail === 1 ? 'группа' : tail > 1 && tail < 5 ? 'группы' : 'групп'} добавок`;
};

export const DishesPanel = ({
  dishes, categories, filter, onFilter, canEdit, canStop, showCategories, onAdd, onEdit, onDelete, onToggleStop, onOpenCategories, onReorder
}) => {
  const [query, setQuery] = useState('');
  const visible = findDishes(dishes, query, filter);
  // Порядок имеет смысл внутри одного раздела, и только когда видно его целиком
  const canMove = canEdit && filter !== 'all' && !query.trim() && visible.length > 1;
  const move = (index, step) => {
    const next = [...visible];
    [next[index], next[index + step]] = [next[index + step], next[index]];
    onReorder(next.map((dish, i) => ({ id: dish.id, display_order: i })));
  };
  const stopped = dishes.filter((dish) => !dish.is_available).length;

  if (categories.length === 0) {
    return (
      <Card>
        <Empty title="Сначала создайте разделы меню">
          <p>Блюдо всегда лежит в разделе: «Закуски», «Горячее», «Бар»</p>
          {canEdit && showCategories && <Button icon={Plus} onClick={onOpenCategories} style={{ marginTop: '16px' }}>Создать раздел</Button>}
        </Empty>
      </Card>
    );
  }

  return (
    <div className="ad-stack">
      <PageHead actions={(
        <>
          <input className="ad-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Найти блюдо" aria-label="Найти блюдо" />
          {canEdit && <Button icon={Plus} onClick={onAdd}>Добавить блюдо</Button>}
        </>
      )}>
        {stopped > 0 ? `На стопе: ${stopped}. Гости видят эти блюда как недоступные` : 'Все блюда в продаже. Выключите наличие, если продукт закончился'}
      </PageHead>

      <Segments label="Раздел меню" value={filter} onChange={onFilter} items={[
        { id: 'all', label: 'Все', count: dishes.length },
        ...categories.map((c) => ({ id: String(c.id), label: titleOf(c.name), count: c.dishes?.length || 0 }))
      ]} />

      <Card style={{ padding: 0 }}>
        {visible.length === 0 ? <Empty title="Ничего не найдено"><p>Измените запрос или выберите другой раздел</p></Empty> : (
          <table className="ad-table cards">
            <thead><tr><th>Блюдо</th><th>Раздел</th><th className="num">Цена</th><th>Наличие</th><th /></tr></thead>
            <tbody>
              {visible.map((dish, index) => (
                <tr key={dish.id} className={dish.is_available ? undefined : 'off'}>
                  <td className="wide">
                    <div className="ad-dish">
                      {dish.media?.poster
                        ? <img src={dish.media.poster} alt="" loading="lazy" />
                        : <i title="Нет фото или видео"><Utensils size={16} strokeWidth={1.5} /></i>}
                      <div>
                        <b>{titleOf(dish.name)}</b>
                        <small>{[dish.name?.en, dish.weight, dish.modifiers?.length > 0 && groupsLabel(dish.modifiers.length)].filter(Boolean).join(', ')}</small>
                        {dish.badges?.length > 0 && (
                          <div className="ad-row" style={{ gap: '4px', marginTop: '4px' }}>
                            {dish.badges.map((badge) => <span key={badge} className="ad-tag">{badge}</span>)}
                          </div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="ad-sub-cell" style={{ color: 'var(--text-muted)' }}>{dish.categoryName}</td>
                  <td className="num">{formatMoney(dish.price, dish.currency)}</td>
                  <td>
                    <span className={`ad-avail${dish.is_available ? '' : ' off'}`}>
                      <Switch on={dish.is_available} disabled={!canStop} onChange={() => onToggleStop(dish.id)} label={`Наличие: ${titleOf(dish.name)}`} />
                      {dish.is_available ? 'В продаже' : 'На стопе'}
                    </span>
                  </td>
                  <td className="num">
                    {canEdit && (
                      <span className="ad-row" style={{ justifyContent: 'flex-end', flexWrap: 'nowrap', gap: '4px' }}>
                        {canMove && <button type="button" className="ad-icon" disabled={index === 0} onClick={() => move(index, -1)} title="Выше в меню" aria-label={`Выше: ${titleOf(dish.name)}`}><ArrowUp size={16} strokeWidth={1.5} /></button>}
                        {canMove && <button type="button" className="ad-icon" disabled={index === visible.length - 1} onClick={() => move(index, 1)} title="Ниже в меню" aria-label={`Ниже: ${titleOf(dish.name)}`}><ArrowDown size={16} strokeWidth={1.5} /></button>}
                        <button type="button" className="ad-icon" onClick={() => onEdit(dish)} title="Изменить" aria-label={`Изменить: ${titleOf(dish.name)}`}><Edit2 size={16} strokeWidth={1.5} /></button>
                        <button type="button" className="ad-icon danger" onClick={() => onDelete(dish)} title="Удалить" aria-label={`Удалить: ${titleOf(dish.name)}`}><Trash2 size={16} strokeWidth={1.5} /></button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
};
