import React, { useMemo, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { useUI } from '../../context/UIConfigContext';
import { GuestSheet } from './GuestSheet';
import { allergensOf, searchDishes } from './menuRules';

/** Поиск по всему меню и блюда без выбранных аллергенов. */
export const SearchSheet = ({ categories, onPick, onClose }) => {
  const { t, say } = useLanguage();
  const card = useUI()?.dish_card || {};
  const [query, setQuery] = useState('');
  const [without, setWithout] = useState([]);
  const allergens = useMemo(() => allergensOf(categories), [categories]);
  const found = useMemo(() => searchDishes(categories, query, without), [categories, query, without]);
  const toggle = (name) => setWithout((list) => (list.includes(name) ? list.filter((x) => x !== name) : [...list, name]));
  return (
    <GuestSheet title={say('Поиск по меню')} onClose={onClose} tall>
      <input className="gs-input" type="search" autoFocus value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder={say('Название или продукт')} aria-label={say('Поиск по меню')} />
      {card.show_allergens !== false && allergens.length > 0 && (
        <div className="gs-label">{say('Без аллергенов')}
          <div className="gs-chips">
            {allergens.map((a) => <button key={a} type="button" className="gs-chip" aria-pressed={without.includes(a)} onClick={() => toggle(a)}>{a}</button>)}
          </div>
          {without.length > 0 && <p className="gs-note">{say('Аллергены указал ресторан. При сильной аллергии предупредите официанта.')}</p>}
        </div>
      )}
      <div aria-live="polite">
        {found.length === 0 && <p className="gs-note">{say('Ничего не нашлось. Попробуйте другое слово.')}</p>}
        {found.map(({ dish, category }) => (
          <button key={dish.id} type="button" className="gs-found" onClick={() => onPick(category.id, dish.id)}>
            {dish.media?.poster ? <img src={dish.media.poster} alt="" loading="lazy" /> : null}
            <span><b>{t(dish.name)}</b><small>{t(category.name)}</small></span>
            {card.show_price !== false && <span className="gs-price">{dish.price} {dish.currency}</span>}
          </button>
        ))}
      </div>
    </GuestSheet>
  );
};
