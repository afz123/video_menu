import React, { useState } from 'react';
import { Banner, Button, Card, Switch, notify } from './ui';
import { VideoDropzone } from './VideoDropzone';
import { menuService } from '../../services/menuService';
import { AVAILABLE_LANGUAGES } from '../../context/LanguageContext';
import { X, Check, Plus, ChevronDown, Search } from 'lucide-react';

export const DishFormModal = ({
  restaurantId,
  categories = [],
  allDishes = [],
  dishToEdit = null,
  initialCategoryId = null,
  supportedLocales = ['ru', 'tj', 'en'],
  defaultCurrency = 'TJS',
  onClose,
  onSaved
}) => {
  // Extract initial translations
  const initialNames = { ru: '', tj: '', en: '' };
  const initialDescs = { ru: '', tj: '', en: '' };
  const initialIngredients = { ru: '', tj: '', en: '' };
  const initialServings = { ru: '', tj: '', en: '' };

  if (dishToEdit?.name) {
    if (typeof dishToEdit.name === 'object') {
      Object.assign(initialNames, dishToEdit.name);
    } else {
      initialNames.ru = dishToEdit.name;
    }
  }

  if (dishToEdit?.description) {
    if (typeof dishToEdit.description === 'object') {
      Object.entries(dishToEdit.description).forEach(([lang, val]) => {
        if (typeof val === 'object' && val !== null) {
          initialDescs[lang] = val.description || val.text || '';
          initialIngredients[lang] = val.ingredients || '';
          initialServings[lang] = val.serving || '';
        } else if (typeof val === 'string') {
          initialDescs[lang] = val;
        }
      });
    } else if (typeof dishToEdit.description === 'string') {
      initialDescs.ru = dishToEdit.description;
    }
  }

  // Active languages for this dish (at least the restaurant's supported locales, or from existing dish)
  const existingKeys = [
    ...Object.keys(initialNames).filter((k) => initialNames[k]),
    ...supportedLocales
  ];
  const uniqueActiveLangs = Array.from(new Set(['ru', 'tj', 'en', ...existingKeys]));

  const [activeLangs, setActiveLangs] = useState(uniqueActiveLangs);
  const [selectedLang, setSelectedLang] = useState('ru');
  const [names, setNames] = useState(initialNames);
  const [descriptions, setDescriptions] = useState(initialDescs);
  const [ingredients, setIngredients] = useState(initialIngredients);
  const [servings, setServings] = useState(initialServings);

  // Other fields
  const [price, setPrice] = useState(dishToEdit?.price !== undefined ? String(dishToEdit.price) : '');
  const [currency, setCurrency] = useState(dishToEdit?.currency || defaultCurrency || 'TJS');
  const [weightInfo, setWeightInfo] = useState(dishToEdit?.weight || '');
  // CALORIES ARE EMPTY BY DEFAULT! Only filled if explicitly provided in existing dish!
  const [caloriesInfo, setCaloriesInfo] = useState(dishToEdit?.calories || '');
  const [allergens, setAllergens] = useState(
    dishToEdit?.allergens ? (Array.isArray(dishToEdit.allergens) ? dishToEdit.allergens.join(', ') : dishToEdit.allergens) : ''
  );
  const [categoryId, setCategoryId] = useState(
    dishToEdit?.category_id || initialCategoryId || categories[0]?.id || ''
  );
  const [mediaId, setMediaId] = useState(dishToEdit?.media?.id || null);
  const [isAvailable, setIsAvailable] = useState(dishToEdit ? dishToEdit.is_available : true);

  // Restaurateur features: Badges, Modifiers, Pairings
  const [badges, setBadges] = useState(dishToEdit?.badges || []);
  const [newBadgeText, setNewBadgeText] = useState('');

  // Parse initial pairing (name and price)
  const initialPairing = dishToEdit?.pairings?.[0];
  const parseInitialPairing = () => {
    if (!initialPairing) return { title: '', price: '' };
    if (typeof initialPairing === 'string') {
      const match = initialPairing.match(/^(.*?)(?:\s*\(([\d.]+)\s*[A-Za-zА-Яа-я]*\))?$/);
      return {
        title: (match ? match[1] : initialPairing).replace(/^(Идеально сочетается с:\s*|Рекомендация:\s*)/i, '').trim(),
        price: match && match[2] ? match[2] : ''
      };
    }
    const text = initialPairing.text || initialPairing.dish_name || initialPairing.name || '';
    const match = text.match(/^(.*?)(?:\s*\(([\d.]+)\s*[A-Za-zА-Яа-я]*\))?$/);
    const cleanTitle = (match ? match[1] : text).replace(/^(Идеально сочетается с:\s*|Рекомендация:\s*)/i, '').trim();
    const parsedPrice = initialPairing.price !== undefined && initialPairing.price !== null
      ? String(initialPairing.price)
      : (match && match[2] ? match[2] : '');
    return { title: cleanTitle, price: parsedPrice };
  };

  const initPairingData = parseInitialPairing();
  const [pairingTitle, setPairingTitle] = useState(initPairingData.title);
  const [pairingPrice, setPairingPrice] = useState(initPairingData.price);
  const [isPairingSelectOpen, setIsPairingSelectOpen] = useState(false);
  const [pairingCategoryFilter, setPairingCategoryFilter] = useState('all');
  const [pairingSearchQuery, setPairingSearchQuery] = useState('');
  const [modifiers, setModifiers] = useState(dishToEdit?.modifiers || []);
  const [isAddingGroup, setIsAddingGroup] = useState(false);
  const [newGroupName, setNewGroupName] = useState('');
  const [newGroupType, setNewGroupType] = useState('single');
  const [newGroupRequired, setNewGroupRequired] = useState(false);
  const [optInputs, setOptInputs] = useState({});

  // UI state
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isTranslating, setIsTranslating] = useState(false);
  const [translateSuccessMsg, setTranslateSuccessMsg] = useState(null);
  const [isAddLangOpen, setIsAddLangOpen] = useState(false);
  const [error, setError] = useState(null);

  // Available languages not yet added
  const remainingLangs = AVAILABLE_LANGUAGES.filter((l) => !activeLangs.includes(l.code));

  const handleAddLanguage = (langCode) => {
    if (!activeLangs.includes(langCode)) {
      setActiveLangs([...activeLangs, langCode]);
      setSelectedLang(langCode);
      setIsAddLangOpen(false);
    }
  };

  // One-click Auto-Translate magic function
  const handleAutoTranslate = async () => {
    const currentName = names[selectedLang]?.trim();
    const currentDesc = descriptions[selectedLang]?.trim();
    const currentIngr = ingredients[selectedLang]?.trim();
    const currentServ = servings[selectedLang]?.trim();

    if (!currentName && !currentDesc && !currentIngr && !currentServ) {
      setError(`Сначала заполните хотя бы одно поле на языке «${currentLangMeta.label}»`);
      return;
    }

    const targetLangs = activeLangs.filter((l) => l !== selectedLang);
    if (targetLangs.length === 0) {
      setError('Нет других активных языков для перевода');
      return;
    }

    setIsTranslating(true);
    setError(null);
    setTranslateSuccessMsg(null);

    try {
      const res = await menuService.translateTexts({
        source_lang: selectedLang,
        target_langs: targetLangs,
        fields: {
          name: currentName || '',
          description: currentDesc || '',
          ingredients: currentIngr || '',
          serving: currentServ || ''
        }
      });

      const newNames = { ...names };
      const newDescs = { ...descriptions };
      const newIngrs = { ...ingredients };
      const newServs = { ...servings };

      targetLangs.forEach((tLang) => {
        const trans = res.translations?.[tLang];
        if (trans) {
          if (trans.name) newNames[tLang] = trans.name;
          if (trans.description) newDescs[tLang] = trans.description;
          if (trans.ingredients) newIngrs[tLang] = trans.ingredients;
          if (trans.serving) newServs[tLang] = trans.serving;
        }
      });

      setNames(newNames);
      setDescriptions(newDescs);
      setIngredients(newIngrs);
      setServings(newServs);
      setTranslateSuccessMsg(`Переведено, языков: ${targetLangs.length}. Проверьте перевод`);
      setTimeout(() => setTranslateSuccessMsg(null), 4000);
    } catch (err) {
      console.error('Translation error:', err);
      setError('Ошибка автоперевода: ' + (err.message || 'Сервис перевода временно недоступен'));
    } finally {
      setIsTranslating(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!categoryId) {
      setError('Пожалуйста, выберите раздел для блюда (сначала создайте раздел во вкладке «Разделы меню»)');
      return;
    }

    const mainName = names.ru || Object.values(names).find((n) => n?.trim());
    if (!mainName) {
      setError('Пожалуйста, введите название блюда хотя бы на одном языке');
      return;
    }

    if (!price || isNaN(parseFloat(price))) {
      setError('Пожалуйста, укажите корректную стоимость');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    // Clean empty translations
    const cleanNames = {};
    const cleanDescs = {};
    activeLangs.forEach((lang) => {
      if (names[lang]?.trim()) cleanNames[lang] = names[lang].trim();

      const d = descriptions[lang]?.trim() || '';
      const i = ingredients[lang]?.trim() || '';
      const s = servings[lang]?.trim() || '';

      if (d || i || s) {
        cleanDescs[lang] = {
          description: d,
          ingredients: i,
          serving: s
        };
      }
    });

    // Fallbacks for main languages
    if (!cleanNames.ru) cleanNames.ru = mainName;
    if (!cleanNames.en && cleanNames.ru) cleanNames.en = cleanNames.ru;
    if (!cleanNames.tj && cleanNames.ru) cleanNames.tj = cleanNames.ru;

    const parsedAllergens = allergens
      ? allergens.split(',').map((s) => s.trim()).filter(Boolean)
      : [];

    // Build structured pairing payload
    let structuredPairings = [];
    if (pairingTitle.trim()) {
      const pTitle = pairingTitle.trim();
      const pPrice = pairingPrice !== '' && !isNaN(parseFloat(pairingPrice)) ? parseFloat(pairingPrice) : null;
      const formattedText = pPrice !== null
        ? `${pTitle} (${pPrice} ${currency.trim() || 'TJS'})`
        : pTitle;

      structuredPairings = [{
        name: pTitle,
        dish_name: pTitle,
        price: pPrice,
        text: formattedText
      }];
    }

    const payload = {
      restaurant_id: restaurantId,
      category_id: parseInt(categoryId, 10),
      name_translations: cleanNames,
      description_translations: cleanDescs,
      price: parseFloat(price),
      currency: currency.trim() || 'TJS',
      weight_info: weightInfo.trim() || null,
      calories_info: caloriesInfo.trim() || null, // NULL IF EMPTY! No fake calories!
      allergens: parsedAllergens,
      badges: badges,
      modifiers: modifiers,
      pairings: structuredPairings,
      media_id: mediaId,
      is_available: isAvailable
    };

    try {
      if (dishToEdit) {
        await menuService.updateDish(dishToEdit.id, payload);
      } else {
        await menuService.createDish(payload);
      }
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const currentLangMeta = AVAILABLE_LANGUAGES.find((l) => l.code === selectedLang) || {
    code: selectedLang,
    label: selectedLang.toUpperCase()
  };

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        backgroundColor: 'rgba(0, 0, 0, 0.85)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '24px'
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{ width: '100%', maxWidth: '720px', maxHeight: '92vh', overflowY: 'auto' }}
      >
        <Card style={{ padding: '24px' }}>
          {/* Header */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
            <div>
              <h2 style={{ fontSize: '20px', color: 'var(--text-main)', margin: 0 }}>
                {dishToEdit ? 'Блюдо' : 'Новое блюдо'}
              </h2>
            </div>
            <button
              onClick={onClose}
              className="ad-icon"
            >
              <X size={24} />
            </button>
          </div>

          {error && (
            <div style={{ marginBottom: '20px' }}><Banner>{error}</Banner></div>
          )}

          {translateSuccessMsg && (
            <div style={{ marginBottom: '20px' }}><Banner kind="good">{translateSuccessMsg}</Banner></div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
            {/* Step 1: Video */}
            <div>
              <label style={{ display: 'block', fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', marginBottom: '8px' }}>
                Видео или фото
              </label>
              <VideoDropzone
                currentMediaId={mediaId}
                onMediaReady={(id) => setMediaId(id)}
              />
            </div>

            {/* Step 2: Multilingual Content */}
            <div
              style={{
                borderTop: '1px solid var(--line)',
                paddingTop: '20px'
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', margin: 0 }}>
                  <span>Название и описание</span>
                </label>

                {/* Magic Auto-Translate Button */}
                <button
                  type="button"
                  disabled={isTranslating}
                  onClick={handleAutoTranslate}
                  className="ad-btn outline small"
                  title="Перевести название и описание с текущего языка на все остальные языки"
                >
                  <span>{isTranslating ? 'Перевожу…' : 'Перевести на остальные'}</span>
                </button>
              </div>

              {/* Language Tabs Row */}
              <div style={{ display: 'flex', gap: '6px', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap' }}>
                {activeLangs.map((langCode) => {
                  const meta = AVAILABLE_LANGUAGES.find((l) => l.code === langCode) || {
                    code: langCode,
                    label: langCode.toUpperCase()
                  };
                  const isSelected = selectedLang === langCode;
                  const isFilled = Boolean(
                    names[langCode]?.trim() ||
                    descriptions[langCode]?.trim() ||
                    ingredients[langCode]?.trim() ||
                    servings[langCode]?.trim()
                  );

                  return (
                    <button
                      key={langCode}
                      type="button"
                      onClick={() => setSelectedLang(langCode)}
                      style={{
                        backgroundColor: isSelected ? 'var(--accent-gold)' : 'var(--surface-2)',
                        color: isSelected ? 'var(--on-accent)' : 'var(--text-main)',
                        border: isSelected ? 'none' : '1px solid var(--line)',
                        borderRadius: '8px',
                        padding: '8px 12px',
                        fontSize: '13px',
                        fontWeight: isSelected ? '600' : '500',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                        transition: 'background-color .15s, border-color .15s, color .15s'
                      }}
                    >
                      <span>{meta.label}</span>
                      {isFilled && (
                        <span
                          style={{
                            width: '6px',
                            height: '6px',
                            borderRadius: '50%',
                            backgroundColor: isSelected ? 'var(--card)' : 'var(--good)'
                          }}
                        />
                      )}
                    </button>
                  );
                })}

                {/* Add Language Dropdown Button */}
                {remainingLangs.length > 0 && (
                  <div style={{ position: 'relative' }}>
                    <button
                      type="button"
                      onClick={() => setIsAddLangOpen(!isAddLangOpen)}
                      className="ad-btn outline small"
                    >
                      <Plus size={13} />
                      <span>Язык</span>
                    </button>

                    {isAddLangOpen && (
                      <div
                        style={{
                          position: 'absolute',
                          top: '100%',
                          left: 0,
                          marginTop: '6px',
                          zIndex: 50,
                          backgroundColor: 'var(--bg-surface-elevated)',
                          border: '1px solid var(--line-strong)',
                          borderRadius: '8px',
                          padding: '6px',
                          display: 'grid',
                          gridTemplateColumns: 'repeat(2, 1fr)',
                          gap: '4px',
                          width: '280px',
                          maxHeight: '220px',
                          overflowY: 'auto'
                        }}
                      >
                        {remainingLangs.map((l) => (
                          <button
                            key={l.code}
                            type="button"
                            onClick={() => handleAddLanguage(l.code)}
                            style={{
                              background: 'transparent',
                              border: 'none',
                              color: 'var(--text-main)',
                              padding: '8px 8px',
                              textAlign: 'left',
                              fontSize: '12px',
                              borderRadius: '8px',
                              cursor: 'pointer',
                              display: 'flex',
                              alignItems: 'center',
                              gap: '6px'
                            }}
                            onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--surface-3)')}
                            onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'transparent')}
                          >
                            <span>{l.label}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Title & Description for Active Language */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-main)', marginBottom: '6px', fontWeight: '500' }}>
                    Название ({currentLangMeta.label})
                  </label>
                  <input
                    type="text"
                    required={selectedLang === 'ru'}
                    placeholder={`Например: ${selectedLang === 'en' ? 'Prime Ribeye Steak' : selectedLang === 'tj' ? 'Стейки Рибай' : 'Фирменный стейк Рибай'}`}
                    value={names[selectedLang] || ''}
                    onChange={(e) => setNames({ ...names, [selectedLang]: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* 1. Short Description */}
                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-main)', marginBottom: '6px', fontWeight: '500' }}>
                    <span>Короткое описание</span>
                    <span style={{ color: 'var(--text-muted)', fontWeight: '400' }}>({currentLangMeta.label})</span>
                  </label>
                  <input
                    type="text"
                    placeholder={`Например: ${selectedLang === 'en' ? 'Tender New Zealand lamb rack in crispy pistachio crust' : selectedLang === 'tj' ? 'Караи барраи Зеландияи Нав дар қишри писта' : 'Нежное каре ягненка в хрустящей фисташковой корочке'}`}
                    value={descriptions[selectedLang] || ''}
                    onChange={(e) => setDescriptions({ ...descriptions, [selectedLang]: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* 2. Ingredients / Composition */}
                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-main)', marginBottom: '6px', fontWeight: '500' }}>
                    <span>Состав</span>
                    <span style={{ color: 'var(--text-muted)', fontWeight: '400' }}>({currentLangMeta.label})</span>
                  </label>
                  <input
                    type="text"
                    placeholder={`Например: ${selectedLang === 'en' ? 'Rack of lamb, pistachios, celery puree, rosemary, juniper berries' : selectedLang === 'tj' ? 'Гӯшти барра, писта, пюре аз карафс, розмарин, меваҳои арча' : 'Каре ягненка, фисташки, пюре из печеного сельдерея, розмарин, можжевеловые ягоды'}`}
                    value={ingredients[selectedLang] || ''}
                    onChange={(e) => setIngredients({ ...ingredients, [selectedLang]: e.target.value })}
                    className="ad-input"
                  />
                </div>

                {/* 3. Serving & Presentation */}
                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-main)', marginBottom: '6px', fontWeight: '500' }}>
                    <span>Подача</span>
                    <span style={{ color: 'var(--text-muted)', fontWeight: '400' }}>({currentLangMeta.label})</span>
                  </label>
                  <input
                    type="text"
                    placeholder={`Например: ${selectedLang === 'en' ? 'Served hot with signature juniper demi-glace sauce and fresh greens' : selectedLang === 'tj' ? 'Бо чошнии махсуси демиглас ва кабудии тоза гарм пешкаш мешавад' : 'Подается горячим с можжевеловым соусом демиглас и микрозеленью'}`}
                    value={servings[selectedLang] || ''}
                    onChange={(e) => setServings({ ...servings, [selectedLang]: e.target.value })}
                    className="ad-input"
                  />
                </div>
                <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Заполните один язык и нажмите «Перевести на остальные»</div>
              </div>
            </div>

            {/* Step 3: Category */}
            <div>
              <label style={{ display: 'block', fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', marginBottom: '8px' }}>
                Раздел меню
              </label>
              <select
                value={categoryId}
                onChange={(e) => setCategoryId(e.target.value)}
                className="ad-input"
              >
                {categories.length === 0 ? (
                  <option value="" disabled style={{ background: 'var(--card)' }}>
                    Сначала создайте раздел во вкладке «Управление разделами»
                  </option>
                ) : (
                  categories.map((c) => (
                    <option key={c.id} value={c.id} style={{ background: 'var(--card)' }}>
                      {c.name?.ru || c.name?.en || 'Раздел'} ({c.dishes?.length || 0} блюд)
                    </option>
                  ))
                )}
              </select>
            </div>

            {/* Step 4: Price, Weight, Calories & Allergens */}
            <div>
              <label style={{ display: 'block', fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', marginBottom: '8px' }}>
                Цена и порция
              </label>

              {/* Row 1: Price, Currency, Weight */}
              <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr 1.5fr', gap: '12px', marginBottom: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    Цена
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Например: 120"
                    required
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                    className="ad-input"
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    Валюта
                  </label>
                  <input
                    type="text"
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value)}
                    className="ad-input" style={{ textAlign: 'center' }}
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    Вес порции
                  </label>
                  <input
                    type="text"
                    placeholder="350 г"
                    value={weightInfo}
                    onChange={(e) => setWeightInfo(e.target.value)}
                    className="ad-input"
                  />
                </div>
              </div>

              {/* Row 2: Calories (Explicitly Optional!) & Allergens */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    <span>Калории</span>
                  </label>
                  <input
                    type="text"
                    placeholder="580 ккал"
                    value={caloriesInfo}
                    onChange={(e) => setCaloriesInfo(e.target.value)}
                    className="ad-input"
                  />
                  <span style={{ fontSize: '12px', color: 'var(--text-dim)', marginTop: '2px', display: 'block' }}>
                    Пустое поле гость не увидит
                  </span>
                </div>

                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    <span>Аллергены</span>
                  </label>
                  <input
                    type="text"
                    placeholder="орехи, лактоза"
                    value={allergens}
                    onChange={(e) => setAllergens(e.target.value)}
                    className="ad-input"
                  />
                  <span style={{ fontSize: '12px', color: 'var(--text-dim)', marginTop: '2px', display: 'block' }}>
                    Через запятую
                  </span>
                </div>
              </div>
            </div>

            {/* Step 5: Badges, Modifiers & Pairings */}
            <div>
              <label style={{ display: 'block', fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', marginBottom: '8px' }}>
                Метки, напиток и добавки
              </label>

              {/* Dynamic Badges */}
              <div style={{ paddingTop: '12px', marginTop: '12px', borderTop: '1px solid var(--line)' }}>
                <div style={{ fontSize: '12px', fontWeight: '500', color: 'var(--text-main)', marginBottom: '8px' }}>
                  Метки на видео
                </div>

                {/* Active badges list */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                  {badges.map((b, idx) => (
                    <span
                      key={idx}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '6px',
                        background: 'var(--accent-soft)',
                        border: '1px solid var(--line-strong)',
                        color: 'var(--accent-gold)',
                        padding: '4px 8px',
                        borderRadius: '8px',
                        fontSize: '12px',
                        fontWeight: '500'
                      }}
                    >
                      {b}
                      <button
                        type="button"
                        onClick={() => setBadges(badges.filter((_, i) => i !== idx))}
                        className="ad-icon" aria-label="Убрать"
                      >
                        <X size={14} strokeWidth={1.5} />
                      </button>
                    </span>
                  ))}
                  {badges.length === 0 && (
                    <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Меток нет</span>
                  )}
                </div>

                {/* Quick chip suggestions */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '8px' }}>
                  <span style={{ fontSize: '12px', color: 'var(--text-muted)', alignSelf: 'center' }}>Частые</span>
                  {['Хит', 'Выбор Шефа', 'NEW', 'Острое', 'Премиум', 'Авторское'].map((tag) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => {
                        if (!badges.includes(tag)) setBadges([...badges, tag]);
                      }}
                      className="ad-btn outline small"
                    >
                      + {tag}
                    </button>
                  ))}
                </div>

                {/* Add custom badge input */}
                <div style={{ display: 'flex', gap: '8px' }}>
                  <input
                    type="text"
                    placeholder="Своя метка, например «Осталось 3 порции»"
                    value={newBadgeText}
                    onChange={(e) => setNewBadgeText(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        if (newBadgeText.trim() && !badges.includes(newBadgeText.trim())) {
                          setBadges([...badges, newBadgeText.trim()]);
                          setNewBadgeText('');
                        }
                      }
                    }}
                    className="ad-input" style={{ flex: 1 }}
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (newBadgeText.trim() && !badges.includes(newBadgeText.trim())) {
                        setBadges([...badges, newBadgeText.trim()]);
                        setNewBadgeText('');
                      }
                    }}
                    className="ad-btn primary small"
                  >
                    Добавить
                  </button>
                </div>
              </div>

              {/* Food Pairing / Sommelier Suggestion */}
              <div style={{ paddingTop: '12px', marginTop: '12px', borderTop: '1px solid var(--line)' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: '600', color: 'var(--text-main)' }}>
                    <span>Подходящий напиток</span>
                  </label>
                  {allDishes.length > 0 && (
                    <div style={{ position: 'relative' }}>
                      <button
                        type="button"
                        onClick={() => setIsPairingSelectOpen(!isPairingSelectOpen)}
                        className="ad-btn outline small"
                      >
                        <span>Выбрать из меню</span>
                        <ChevronDown size={12} />
                      </button>

                      {isPairingSelectOpen && (
                        <div
                          style={{
                            position: 'absolute',
                            right: 0,
                            top: '100%',
                            marginTop: '6px',
                            width: '320px',
                            backgroundColor: 'var(--bg-surface-elevated)',
                            border: '1px solid var(--line-strong)',
                            borderRadius: '8px',
                            zIndex: 100,
                            padding: '8px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '8px'
                          }}
                        >
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '2px 4px' }}>
                            <span style={{ fontSize: '12px', fontWeight: '600', color: 'var(--text-main)' }}>
                              Выбор из меню
                            </span>
                            <button
                              type="button"
                              onClick={() => setIsPairingSelectOpen(false)}
                              className="ad-icon"
                            >
                              <X size={14} />
                            </button>
                          </div>

                          {/* Category Filter Pills / Dropdown */}
                          <div style={{ display: 'flex', gap: '4px', overflowX: 'auto', paddingBottom: '4px' }}>
                            <button
                              type="button"
                              onClick={() => setPairingCategoryFilter('all')}
                              style={{
                                background: pairingCategoryFilter === 'all' ? 'var(--accent-gold)' : 'var(--surface-2)',
                                color: pairingCategoryFilter === 'all' ? 'var(--on-accent)' : 'var(--text-main)',
                                border: 'none',
                                borderRadius: '8px',
                                padding: '4px 8px',
                                fontSize: '12px',
                                fontWeight: '500',
                                cursor: 'pointer',
                                whiteSpace: 'nowrap'
                              }}
                            >
                              Все
                            </button>
                            {categories.map((cat) => {
                              const cName = typeof cat.name === 'object' ? (cat.name.ru || Object.values(cat.name)[0]) : cat.name;
                              const isCatActive = pairingCategoryFilter === String(cat.id);
                              return (
                                <button
                                  key={cat.id}
                                  type="button"
                                  onClick={() => setPairingCategoryFilter(String(cat.id))}
                                  style={{
                                    background: isCatActive ? 'var(--accent-gold)' : 'var(--surface-2)',
                                    color: isCatActive ? 'var(--on-accent)' : 'var(--text-main)',
                                    border: 'none',
                                    borderRadius: '8px',
                                    padding: '4px 8px',
                                    fontSize: '12px',
                                    fontWeight: '500',
                                    cursor: 'pointer',
                                    whiteSpace: 'nowrap'
                                  }}
                                >
                                  {cName}
                                </button>
                              );
                            })}
                          </div>

                          {/* Search Input within Menu */}
                          <div style={{ position: 'relative' }}>
                            <Search size={13} style={{ position: 'absolute', left: '8px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                            <input
                              type="text"
                              placeholder="Быстрый поиск блюда или напитка..."
                              value={pairingSearchQuery}
                              onChange={(e) => setPairingSearchQuery(e.target.value)}
                              className="ad-input" style={{ padding: '6px 8px 6px 24px' }}
                            />
                          </div>

                          {/* Dishes list */}
                          <div style={{ maxHeight: '200px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px' }}>
                            {allDishes
                              .filter((d) => d.id !== dishToEdit?.id)
                              .filter((d) => {
                                if (pairingCategoryFilter === 'all') return true;
                                return String(d.category_id) === pairingCategoryFilter;
                              })
                              .filter((d) => {
                                if (!pairingSearchQuery.trim()) return true;
                                const dName = typeof d.name === 'object' ? (d.name.ru || Object.values(d.name)[0] || '') : (d.name || '');
                                return dName.toLowerCase().includes(pairingSearchQuery.toLowerCase());
                              })
                              .map((d) => {
                                const dName = typeof d.name === 'object' ? (d.name.ru || Object.values(d.name)[0]) : d.name;
                                return (
                                  <button
                                    key={d.id}
                                    type="button"
                                    onClick={() => {
                                      setPairingTitle(dName);
                                      if (d.price !== undefined && d.price !== null) {
                                        setPairingPrice(String(d.price));
                                      }
                                      setIsPairingSelectOpen(false);
                                      setPairingSearchQuery('');
                                    }}
                                    style={{
                                      width: '100%',
                                      textAlign: 'left',
                                      padding: '8px 8px',
                                      background: 'transparent',
                                      border: 'none',
                                      borderRadius: '6px',
                                      color: 'var(--text-main)',
                                      fontSize: '12px',
                                      cursor: 'pointer',
                                      display: 'flex',
                                      justifyContent: 'space-between',
                                      alignItems: 'center',
                                      transition: 'background 0.15s'
                                    }}
                                    onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--surface-3)')}
                                    onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
                                  >
                                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '200px' }}>
                                      {dName}
                                    </span>
                                    <span style={{ color: 'var(--accent-gold)', fontWeight: '600', fontSize: '12px', flexShrink: 0 }}>
                                      {d.price} {d.currency || currency}
                                    </span>
                                  </button>
                                );
                              })}
                            {allDishes.filter((d) => d.id !== dishToEdit?.id && (pairingCategoryFilter === 'all' || String(d.category_id) === pairingCategoryFilter)).length === 0 && (
                              <div style={{ padding: '12px', textAlign: 'center', fontSize: '12px', color: 'var(--text-muted)' }}>
                                В этом разделе нет позиций
                              </div>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 140px', gap: '8px' }}>
                  <div>
                    <input
                      type="text"
                      placeholder="Например, бокал Malbec"
                      value={pairingTitle}
                      onChange={(e) => setPairingTitle(e.target.value)}
                      className="ad-input"
                    />
                  </div>
                  <div style={{ position: 'relative' }}>
                    <input
                      type="number"
                      step="any"
                      placeholder="Цена"
                      value={pairingPrice}
                      onChange={(e) => setPairingPrice(e.target.value)}
                      className="ad-input" style={{ padding: '8px 36px 8px 12px' }}
                    />
                    <span
                      style={{
                        position: 'absolute',
                        right: '10px',
                        top: '50%',
                        transform: 'translateY(-50%)',
                        color: 'var(--text-muted)',
                        fontSize: '12px',
                        pointerEvents: 'none',
                        fontWeight: '500'
                      }}
                    >
                      {currency}
                    </span>
                  </div>
                </div>

                {pairingTitle && (
                  <div style={{ marginTop: '8px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '12px', color: 'var(--text-muted)' }}>
                    <span>
                      Гость увидит: <span style={{ color: 'var(--accent-gold)' }}>{pairingTitle}</span> {pairingPrice ? `(${pairingPrice} ${currency})` : ''}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setPairingTitle('');
                        setPairingPrice('');
                      }}
                      className="ad-btn danger small"
                    >
                      Очистить
                    </button>
                  </div>
                )}
              </div>

              {/* Dynamic Modifiers & Option Constructor */}
              <div style={{ paddingTop: '12px', marginTop: '12px', borderTop: '1px solid var(--line)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
                  <div style={{ fontSize: '13px', fontWeight: '600', color: 'var(--text-main)' }}>
                    Добавки и варианты
                  </div>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      onClick={() => {
                        setModifiers([
                          {
                            id: 'doneness',
                            name: 'Степень прожарки',
                            type: 'single',
                            required: true,
                            options: [
                              { name: 'Rare (С кровью, 50-52°C)', price: 0 },
                              { name: 'Medium Rare (Идеальная сочность, 54-57°C)', price: 0 },
                              { name: 'Medium (Средняя прожарка, 60-63°C)', price: 0 },
                              { name: 'Well Done (Полная прожарка, 70°C+)', price: 0 }
                            ]
                          },
                          {
                            id: 'sauce',
                            name: 'Авторские соусы',
                            type: 'multiple',
                            required: false,
                            options: [
                              { name: 'Черный трюфельный демиглас', price: 35 },
                              { name: 'Сливочно-перечный соус с коньяком', price: 25 },
                              { name: 'Розмариновое топленое масло', price: 15 }
                            ]
                          },
                          {
                            id: 'addons',
                            name: 'Дополнения к блюду',
                            type: 'multiple',
                            required: false,
                            options: [
                              { name: 'Тигровая креветка на гриле (+1 шт)', price: 60 },
                              { name: 'Свежий черный трюфель (5 г)', price: 85 },
                              { name: 'Запеченный чеснок конфи', price: 20 }
                            ]
                          }
                        ]);
                      }}
                      className="ad-btn outline small"
                    >
                      Стейк
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setModifiers([
                          {
                            id: 'pizza_size',
                            name: 'Размер пиццы',
                            type: 'single',
                            required: true,
                            options: [
                              { name: 'Стандарт (30 см)', price: 0 },
                              { name: 'Большая (40 см)', price: 35 }
                            ]
                          },
                          {
                            id: 'pizza_crust',
                            name: 'Тип бортика',
                            type: 'single',
                            required: false,
                            options: [
                              { name: 'Классический бортик', price: 0 },
                              { name: 'Сырный бортик (Моцарелла)', price: 25 },
                              { name: 'Пепперони бортик', price: 30 }
                            ]
                          },
                          {
                            id: 'pizza_extra',
                            name: 'Дополнительные топинги',
                            type: 'multiple',
                            required: false,
                            options: [
                              { name: 'Двойной сыр моцарелла', price: 20 },
                              { name: 'Халапеньо (Острое)', price: 15 },
                              { name: 'Трюфельное масло', price: 25 }
                            ]
                          }
                        ]);
                      }}
                      className="ad-btn outline small"
                    >
                      Пицца
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setModifiers([
                          {
                            id: 'ice_level',
                            name: 'Количество льда',
                            type: 'single',
                            required: true,
                            options: [
                              { name: 'Стандартный лед', price: 0 },
                              { name: 'Меньше льда', price: 0 },
                              { name: 'Без льда', price: 0 }
                            ]
                          },
                          {
                            id: 'bar_portion',
                            name: 'Объем / Крепость порции',
                            type: 'single',
                            required: true,
                            options: [
                              { name: 'Стандартная порция (Single)', price: 0 },
                              { name: 'Двойная порция (Double)', price: 40 }
                            ]
                          }
                        ]);
                      }}
                      className="ad-btn outline small"
                    >
                      Напиток
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const newGrp = {
                          id: `exclude_${Date.now()}`,
                          name: 'Убрать из блюда',
                          type: 'multiple',
                          required: false,
                          options: [
                            { name: 'Без лука', price: 0 },
                            { name: 'Без кинзы', price: 0 },
                            { name: 'Без чеснока', price: 0 },
                            { name: 'Соус отдельно', price: 0 }
                          ]
                        };
                        setModifiers([...modifiers, newGrp]);
                      }}
                      className="ad-btn outline small"
                    >
                      Убрать из блюда
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsAddingGroup(true)}
                      className="ad-btn outline small"
                    >
                      Своя группа
                    </button>
                  </div>
                </div>

                {/* Inline Custom Group Creator */}
                {isAddingGroup && (
                  <div style={{ backgroundColor: 'var(--field)', border: '1px solid var(--accent-gold)', borderRadius: '8px', padding: '12px', marginBottom: '12px' }}>
                    <div style={{ fontSize: '14px', fontWeight: '600', color: 'var(--text-main)', marginBottom: '8px' }}>
                      Новая группа
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '2fr 1.5fr 1fr', gap: '8px', marginBottom: '8px' }}>
                      <input
                        type="text"
                        placeholder="Например, соус"
                        value={newGroupName}
                        onChange={(e) => setNewGroupName(e.target.value)}
                        className="ad-input"
                      />
                      <select
                        value={newGroupType}
                        onChange={(e) => setNewGroupType(e.target.value)}
                        className="ad-input"
                      >
                        <option value="single">Один вариант</option>
                        <option value="multiple">Несколько вариантов</option>
                      </select>
                      <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--text-main)', cursor: 'pointer' }}>
                        <input
                          type="checkbox"
                          checked={newGroupRequired}
                          onChange={(e) => setNewGroupRequired(e.target.checked)}
                          style={{ accentColor: 'var(--accent-gold)' }}
                        />
                        <span>Обязательно</span>
                      </label>
                    </div>
                    <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                      <button
                        type="button"
                        onClick={() => {
                          setIsAddingGroup(false);
                          setNewGroupName('');
                        }}
                        className="ad-btn outline small"
                      >
                        Отмена
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (!newGroupName.trim()) {
                            notify('Введите название группы');
                            return;
                          }
                          const newGrp = {
                            id: `mod_${Date.now()}`,
                            name: newGroupName.trim(),
                            type: newGroupType,
                            required: newGroupRequired,
                            options: []
                          };
                          setModifiers([...modifiers, newGrp]);
                          setNewGroupName('');
                          setIsAddingGroup(false);
                        }}
                        className="ad-btn primary small"
                      >
                        Создать группу
                      </button>
                    </div>
                  </div>
                )}

                {/* Modifiers List & Option Management */}
                {modifiers.length === 0 ? (
                  <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                    Возьмите готовый набор или создайте свою группу. Набор заменит текущие добавки
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {modifiers.map((mod, mIdx) => (
                      <div
                        key={mIdx}
                        style={{
                          backgroundColor: 'var(--field)',
                          border: '1px solid var(--line)',
                          borderRadius: '8px',
                          padding: '12px'
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                          <span style={{ fontSize: '13px', fontWeight: '600', color: 'var(--accent-gold)' }}>
                            {mod.name} <span style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: '400' }}>({mod.type === 'single' ? 'один вариант' : 'несколько вариантов'}{mod.required ? ', обязательно' : ''})</span>
                          </span>
                          <button
                            type="button"
                            onClick={() => setModifiers(modifiers.filter((_, i) => i !== mIdx))}
                            className="ad-btn danger small"
                          >
                            Удалить группу
                          </button>
                        </div>

                        {/* Existing Options */}
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '8px' }}>
                          {(mod.options || []).map((opt, oIdx) => (
                            <span
                              key={oIdx}
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '6px',
                                background: 'var(--surface-2)',
                                border: '1px solid var(--line)',
                                padding: '4px 8px',
                                borderRadius: '8px',
                                fontSize: '12px',
                                color: 'var(--text-main)'
                              }}
                            >
                              <span>{opt.name} {opt.price > 0 ? `(+${opt.price} ${currency || 'TJS'})` : ''}</span>
                              <button
                                type="button"
                                onClick={() => {
                                  const updated = [...modifiers];
                                  updated[mIdx].options = updated[mIdx].options.filter((_, i) => i !== oIdx);
                                  setModifiers(updated);
                                }}
                                className="ad-icon" aria-label="Убрать"
                              >
                                <X size={14} strokeWidth={1.5} />
                              </button>
                            </span>
                          ))}
                          {(!mod.options || mod.options.length === 0) && (
                            <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>В этой группе пока нет вариантов</span>
                          )}
                        </div>

                        {/* Add Option to this Group */}
                        <div style={{ display: 'flex', gap: '6px', alignItems: 'center', paddingTop: '4px' }}>
                          <input
                            type="text"
                            placeholder="Например, сырный соус"
                            value={optInputs[mIdx]?.name || ''}
                            onChange={(e) => setOptInputs({
                              ...optInputs,
                              [mIdx]: { ...(optInputs[mIdx] || {}), name: e.target.value }
                            })}
                            className="ad-input" style={{ flex: 1 }}
                          />
                          <input
                            type="number"
                            placeholder="Доплата"
                            value={optInputs[mIdx]?.price ?? ''}
                            onChange={(e) => setOptInputs({
                              ...optInputs,
                              [mIdx]: { ...(optInputs[mIdx] || {}), price: e.target.value }
                            })}
                            className="ad-input" style={{ width: '80px' }}
                          />
                          <button
                            type="button"
                            onClick={() => {
                              const input = optInputs[mIdx];
                              if (!input?.name?.trim()) return;
                              const updated = [...modifiers];
                              updated[mIdx].options = [
                                ...(updated[mIdx].options || []),
                                { name: input.name.trim(), price: Number(input.price) || 0 }
                              ];
                              setModifiers(updated);
                              setOptInputs({ ...optInputs, [mIdx]: { name: '', price: '' } });
                            }}
                            className="ad-btn outline small"
                          >
                            Добавить
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Availability Checkbox */}
            <div className="ad-toggle">
              <span>В продаже<small>Выключите, чтобы поставить блюдо на стоп</small></span>
              <Switch on={isAvailable} onChange={setIsAvailable} label="В продаже" />
            </div>

            {/* Bottom Actions */}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px', marginTop: '8px', borderTop: '1px solid var(--line)', paddingTop: '16px' }}>
              <button
                type="button"
                onClick={onClose}
                className="ad-btn outline"
              >
                Отмена
              </button>

              <Button type="submit" variant="primary" size="md" disabled={isSubmitting} icon={Check}>
                {isSubmitting ? 'Сохраняю…' : 'Сохранить'}
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
};
