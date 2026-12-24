import React, { useState } from 'react';
import { Banner, Button, Card, Empty, PageHead, Switch, notify } from './ui';
import { menuService } from '../../services/menuService';
import { ArrowDown, ArrowUp, Cake, Check, ChefHat, Coffee, Edit2, Eye, Fish, Flame, Pizza, Plus, Salad, Soup, Trash2, Utensils, Wine, X } from 'lucide-react';

const ICON_PRESETS = [
  { id: 'utensils', label: 'Основное', Icon: Utensils },
  { id: 'flame', label: 'Гриль', Icon: Flame },
  { id: 'salad', label: 'Закуски', Icon: Salad },
  { id: 'soup', label: 'Супы', Icon: Soup },
  { id: 'pizza', label: 'Пицца', Icon: Pizza },
  { id: 'fish', label: 'Рыба', Icon: Fish },
  { id: 'cake', label: 'Десерты', Icon: Cake },
  { id: 'wine', label: 'Бар', Icon: Wine },
  { id: 'coffee', label: 'Кофе', Icon: Coffee },
  { id: 'sparkles', label: 'От шефа', Icon: ChefHat }
];

export const CategoryManager = ({
  restaurantId,
  categories = [],
  onCategoriesChanged,
  onAddDishToCategory,
  onViewDishesOfCategory
}) => {
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [isTranslating, setIsTranslating] = useState(false);

  const [formData, setFormData] = useState({
    name_ru: '',
    name_en: '',
    name_tj: '',
    icon: 'utensils',
    display_order: 0,
    is_active: true
  });

  const handleAutoTranslateCategory = async () => {
    if (!formData.name_ru.trim()) {
      setError('Сначала введите название раздела на русском');
      return;
    }
    setIsTranslating(true);
    setError(null);
    try {
      const res = await menuService.translateTexts({
        source_lang: 'ru',
        target_langs: ['en', 'tj'],
        fields: { name: formData.name_ru.trim() }
      });
      setFormData((prev) => ({
        ...prev,
        name_en: res.translations?.en?.name || prev.name_en,
        name_tj: res.translations?.tj?.name || prev.name_tj
      }));
    } catch (err) {
      console.error(err);
      setError('Ошибка автоперевода: ' + (err.message || 'Сбой сервиса'));
    } finally {
      setIsTranslating(false);
    }
  };

  const openCreateModal = () => {
    setEditingCategory(null);
    setFormData({
      name_ru: '',
      name_en: '',
      name_tj: '',
      icon: 'utensils',
      display_order: categories.length + 1,
      is_active: true
    });
    setError(null);
    setIsModalOpen(true);
  };

  const openEditModal = (cat) => {
    setEditingCategory(cat);
    setFormData({
      name_ru: cat.name?.ru || '',
      name_en: cat.name?.en || '',
      name_tj: cat.name?.tj || '',
      icon: cat.icon || 'utensils',
      display_order: cat.display_order ?? 0,
      is_active: cat.is_active ?? true
    });
    setError(null);
    setIsModalOpen(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.name_ru.trim()) {
      setError('Укажите название раздела на русском языке');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    const payload = {
      restaurant_id: restaurantId,
      name_translations: {
        ru: formData.name_ru.trim(),
        en: formData.name_en.trim() || formData.name_ru.trim(),
        tj: formData.name_tj.trim() || formData.name_ru.trim()
      },
      icon: formData.icon,
      display_order: parseInt(formData.display_order, 10) || 0,
      is_active: formData.is_active
    };

    try {
      if (editingCategory) {
        await menuService.updateCategory(editingCategory.id, payload);
      } else {
        await menuService.createCategory(payload);
      }
      setIsModalOpen(false);
      onCategoriesChanged();
    } catch (err) {
      console.error('Category save error:', err);
      setError(err.message || 'Ошибка сохранения раздела');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDelete = async (category) => {
    const dishCount = category.dishes?.length || 0;
    const confirmMsg = dishCount > 0
      ? `В разделе «${category.name?.ru}» находится ${dishCount} блюд. При удалении раздела блюда также будут удалены. Вы уверены?`
      : `Удалить раздел «${category.name?.ru}»?`;

    if (!window.confirm(confirmMsg)) return;

    try {
      await menuService.deleteCategory(category.id);
      onCategoriesChanged();
    } catch (err) {
      notify('Ошибка при удалении: ' + err.message);
    }
  };

  const handleToggleActive = async (category) => {
    try {
      await menuService.updateCategory(category.id, {
        is_active: !category.is_active
      });
      onCategoriesChanged();
    } catch (err) {
      notify('Ошибка изменения статуса: ' + err.message);
    }
  };

  const handleMoveOrder = async (index, direction) => {
    const newCategories = [...categories];
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= newCategories.length) return;

    // Swap
    const temp = newCategories[index];
    newCategories[index] = newCategories[targetIndex];
    newCategories[targetIndex] = temp;

    const reorderPayload = newCategories.map((c, idx) => ({
      id: c.id,
      display_order: idx + 1
    }));

    try {
      await menuService.reorderCategories(reorderPayload);
      onCategoriesChanged();
    } catch (err) {
      notify('Ошибка изменения порядка: ' + err.message);
    }
  };

  return (
    <div>
      <div style={{ marginBottom: '16px' }}>
        <PageHead actions={<Button icon={Plus} onClick={openCreateModal}>Добавить раздел</Button>}>
          В таком же порядке разделы идут в меню гостя
        </PageHead>
      </div>

      {categories.length === 0 ? (
        <Card>
          <Empty title="Разделов пока нет"><p>Добавьте первый, например «Закуски» или «Бар», и положите в него блюда</p></Empty>
        </Card>
      ) : (
        /* Categories Grid */
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 340px), 1fr))',
            gap: '16px'
          }}
        >
          {categories.map((category, index) => {
            const dishCount = category.dishes?.length || 0;
            const preset = ICON_PRESETS.find((p) => p.id === category.icon);
            const Icon = preset?.Icon || Utensils;

            return (
              <Card
                key={category.id}
                style={{
                  padding: '20px',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: '20px',
                  border: category.is_active === false ? '1px solid var(--bad-line)' : undefined,
                  opacity: category.is_active === false ? 0.75 : 1,
                  position: 'relative'
                }}
              >
                {/* Header: Icon, Name, Reorder Buttons */}
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '12px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                      <Icon size={20} strokeWidth={1.5} style={{ flex: 'none', color: 'var(--text-muted)' }} />
                      <div>
                        <div style={{ fontSize: '16px', fontWeight: '500', color: 'var(--text-main)' }}>
                          {category.name?.ru || 'Без названия'}
                        </div>
                        <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                          {[category.name?.en, category.name?.tj].filter(Boolean).join(', ') || 'Нет перевода'}
                        </div>
                      </div>
                    </div>

                    {/* Order buttons */}
                    <div style={{ display: 'flex' }}>
                      <button
                        title="Поднять выше"
                        disabled={index === 0}
                        onClick={() => handleMoveOrder(index, -1)}
                        className="ad-icon"
                      >
                        <ArrowUp size={14} />
                      </button>
                      <button
                        title="Опустить ниже"
                        disabled={index === categories.length - 1}
                        onClick={() => handleMoveOrder(index, 1)}
                        className="ad-icon"
                      >
                        <ArrowDown size={14} />
                      </button>
                    </div>
                  </div>

                  <div className="ad-avail">
                    <Switch on={category.is_active !== false} onChange={() => handleToggleActive(category)} label={`Показывать раздел ${category.name?.ru || ''}`} />
                    {category.is_active !== false ? 'Показан гостям' : 'Скрыт от гостей'}
                  </div>
                </div>

                {/* Actions Footer */}
                <div
                  style={{
                    borderTop: '1px solid var(--line)',
                    paddingTop: '16px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '8px',
                    flexWrap: 'wrap'
                  }}
                >
                  <div style={{ display: 'flex', gap: '8px' }}>
                    {/* Add Dish directly to this category */}
                    <button
                      onClick={() => onAddDishToCategory(category.id)}
                      className="ad-btn outline small"
                    >
                      <Plus size={14} />
                      <span>Блюдо</span>
                    </button>

                    {/* View Dishes in this category */}
                    <button
                      onClick={() => onViewDishesOfCategory(category.id)}
                      className="ad-btn outline small"
                    >
                      <Eye size={14} />
                      <span>Блюда: {dishCount}</span>
                    </button>
                  </div>

                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button
                      title="Редактировать раздел"
                      onClick={() => openEditModal(category)}
                      className="ad-icon"
                    >
                      <Edit2 size={16} />
                    </button>

                    <button
                      title="Удалить раздел"
                      onClick={() => handleDelete(category)}
                      className="ad-icon danger"
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Modal: Create / Edit Category */}
      {isModalOpen && (
        <div
          onClick={() => setIsModalOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 110,
            backgroundColor: 'rgba(0, 0, 0, 0.8)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '20px'
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{ width: '100%', maxWidth: '520px', maxHeight: '90vh', overflowY: 'auto' }}
          >
            <Card style={{ padding: '24px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <h3 style={{ fontSize: '18px', fontWeight: '500', color: 'var(--text-main)', margin: 0 }}>
                    {editingCategory ? 'Раздел меню' : 'Новый раздел'}
                  </h3>
                </div>
                <button
                  onClick={() => setIsModalOpen(false)}
                  className="ad-icon"
                >
                  <X size={20} />
                </button>
              </div>

              {error && (
                <div style={{ marginBottom: '16px' }}><Banner>{error}</Banner></div>
              )}

              <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {/* Russian Name */}
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                    <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>
                      Название на русском
                    </label>
                    <button
                      type="button"
                      disabled={isTranslating}
                      onClick={handleAutoTranslateCategory}
                      className="ad-btn outline small"
                    >
                      <span>{isTranslating ? 'Перевожу…' : 'Перевести на остальные'}</span>
                    </button>
                  </div>
                  <input
                    type="text"
                    required
                    placeholder="Например, Стейки"
                    value={formData.name_ru}
                    onChange={(e) => setFormData({ ...formData, name_ru: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* English Name */}
                <div>
                  <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Название на английском
                  </label>
                  <input
                    type="text"
                    placeholder="Steaks"
                    value={formData.name_en}
                    onChange={(e) => setFormData({ ...formData, name_en: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* Tajik Name */}
                <div>
                  <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Название на таджикском
                  </label>
                  <input
                    type="text"
                    placeholder="Стейкҳо"
                    value={formData.name_tj}
                    onChange={(e) => setFormData({ ...formData, name_tj: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* Icon Selection */}
                <div>
                  <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px' }}>
                    Значок
                  </label>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '8px' }}>
                    {ICON_PRESETS.map((p) => {
                      const isSelected = formData.icon === p.id;
                      return (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => setFormData({ ...formData, icon: p.id })}
                          style={{
                            backgroundColor: isSelected ? 'var(--accent-soft)' : 'var(--surface-2)',
                            color: 'var(--text-main)',
                            minWidth: 0,
                            border: isSelected ? '1px solid var(--accent-gold)' : '1px solid var(--line)',
                            borderRadius: '8px',
                            padding: '8px 4px',
                            cursor: 'pointer',
                            display: 'flex',
                            flexDirection: 'column',
                            alignItems: 'center',
                            gap: '4px',
                            transition: 'background-color .15s, border-color .15s, color .15s'
                          }}
                        >
                          <p.Icon size={18} strokeWidth={1.5} />
                          <span style={{ fontSize: '12px', color: isSelected ? 'var(--accent-gold)' : 'var(--text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '100%' }}>
                            {p.label}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Display Order & Active */}
                <div style={{ display: 'flex', gap: '16px', alignItems: 'center' }}>
                  <div style={{ flex: 1 }}>
                    <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                      Место в списке
                    </label>
                    <input
                      type="number"
                      value={formData.display_order}
                      onChange={(e) => setFormData({ ...formData, display_order: e.target.value })}
                      className="ad-input"
                    />
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', paddingTop: '20px' }}>
                    <input
                      type="checkbox"
                      id="cat_is_active"
                      checked={formData.is_active}
                      onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                      style={{ width: '18px', height: '18px', accentColor: 'var(--accent-gold)' }}
                    />
                    <label htmlFor="cat_is_active" style={{ fontSize: '13px', color: 'var(--text-main)', cursor: 'pointer' }}>
                      Показывать гостям
                    </label>
                  </div>
                </div>

                {/* Submit & Cancel */}
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px', marginTop: '12px' }}>
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="ad-btn outline"
                  >
                    Отмена
                  </button>

                  <Button
                    type="submit"
                    variant="primary"
                    size="md"
                    disabled={isSubmitting}
                    icon={Check}
                  >
                    {isSubmitting ? 'Сохраняю…' : 'Сохранить'}
                  </Button>
                </div>
              </form>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
};
