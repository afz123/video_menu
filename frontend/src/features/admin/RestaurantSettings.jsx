import React, { useState, useEffect } from 'react';
import { Banner, Button, Card, PageHead, SectionTitle, Segments, Switch } from './ui';
import { REMOVE_TELEGRAM, telegramPayload } from './telegramSettings';
import { menuService } from '../../services/menuService';
import { AVAILABLE_LANGUAGES } from '../../context/LanguageContext';
import { Save, Phone, Link, CheckCircle, AlertCircle, ExternalLink, Send } from 'lucide-react';

export const RestaurantSettings = ({
  restaurant,
  onRestaurantUpdated
}) => {
  const [formData, setFormData] = useState({
    name: restaurant?.name || '',
    tagline: restaurant?.tagline || '',
    description: restaurant?.description || '',
    slug: restaurant?.slug || '',
    default_locale: restaurant?.default_locale || 'ru',
    supported_locales: restaurant?.supported_locales || ['ru', 'tj', 'en'],
    phone: restaurant?.theme?.contact_info?.phone || '',
    address: restaurant?.theme?.contact_info?.address || '',
    hours: restaurant?.theme?.contact_info?.hours || '',
    currency: restaurant?.currency || 'TJS',
    call_types_enabled: restaurant?.call_types_enabled || ['waiter', 'bill', 'sommelier', 'hookah', 'admin'],
    service_charge_percent: restaurant?.service_charge_percent ?? 10.0,
    telegram_enabled: Boolean(restaurant?.telegram_enabled),
    telegram_bot_token: '',
    telegram_chat_id: ''
  });

  const [isSaving, setIsSaving] = useState(false);
  const [notification, setNotification] = useState(null);

  // Telegram test status
  const [isTestingTelegram, setIsTestingTelegram] = useState(false);
  const [telegramTestFeedback, setTelegramTestFeedback] = useState(null);
  const [hasBotToken, setHasBotToken] = useState(false); // сам токен сервер не возвращает
  const botReady = Boolean((hasBotToken || formData.telegram_bot_token.trim()) && formData.telegram_chat_id.trim());

  useEffect(() => {
    if (restaurant) {
      setFormData({
        name: restaurant.name || '',
        tagline: restaurant.tagline || '',
        description: restaurant.description || '',
        slug: restaurant.slug || '',
        default_locale: restaurant.default_locale || 'ru',
        supported_locales: restaurant.supported_locales || ['ru', 'tj', 'en'],
        phone: restaurant.theme?.contact_info?.phone || '',
        address: restaurant.theme?.contact_info?.address || '',
        hours: restaurant.theme?.contact_info?.hours || '',
        currency: restaurant.currency || 'TJS',
        call_types_enabled: restaurant.call_types_enabled || ['waiter', 'bill', 'sommelier', 'hookah', 'admin'],
        service_charge_percent: restaurant.service_charge_percent ?? 10.0,
        telegram_enabled: Boolean(restaurant.telegram_enabled),
        telegram_bot_token: '',
        telegram_chat_id: ''
      });
      loadTelegram(restaurant.slug);
    }
  }, [restaurant]);

  // Открытые ответы API не содержат настроек Telegram, форма берёт их отдельным запросом
  const loadTelegram = async (slug) => {
    try {
      const saved = await menuService.getTelegramSettings(slug);
      setHasBotToken(saved.has_bot_token);
      setFormData((prev) => ({
        ...prev,
        telegram_enabled: saved.telegram_enabled,
        telegram_bot_token: '',
        telegram_chat_id: saved.telegram_chat_id || ''
      }));
    } catch (err) {
      setTelegramTestFeedback({ type: 'error', text: `Не удалось загрузить настройки Telegram: ${err.message}` });
    }
  };

  const handleRemoveTelegram = async () => {
    if (!window.confirm('Удалить токен и чат? Уведомления персоналу перестанут приходить.')) return;
    try {
      await menuService.updateRestaurant(restaurant.slug, REMOVE_TELEGRAM);
      await loadTelegram(restaurant.slug);
      setTelegramTestFeedback({ type: 'success', text: 'Бот отключён, токен удалён' });
    } catch (err) {
      setTelegramTestFeedback({ type: 'error', text: err.message || 'Не удалось удалить токен' });
    }
  };

  const handleToggleLocale = (code) => {
    setFormData((prev) => {
      const current = prev.supported_locales || [];
      if (current.includes(code)) {
        // Prevent removing all locales
        if (current.length <= 1) return prev;
        return {
          ...prev,
          supported_locales: current.filter((c) => c !== code)
        };
      } else {
        return {
          ...prev,
          supported_locales: [...current, code]
        };
      }
    });
  };

  const handleTestTelegram = async () => {
    if (!botReady) {
      setTelegramTestFeedback({
        type: 'error',
        text: 'Пожалуйста, заполните Telegram Bot Token и Chat ID перед отправкой теста'
      });
      return;
    }

    setIsTestingTelegram(true);
    setTelegramTestFeedback(null);

    try {
      // First persist settings so the test endpoint uses latest credentials
      const currentSlug = restaurant?.slug || formData.slug;
      await menuService.updateRestaurant(currentSlug, telegramPayload(formData));
      await loadTelegram(currentSlug);

      const res = await menuService.testTelegram(currentSlug);
      setTelegramTestFeedback({
        type: 'success',
        text: res.message || 'Тестовое уведомление успешно доставлено в Telegram!'
      });
    } catch (err) {
      setTelegramTestFeedback({
        type: 'error',
        text: err.message || 'Не удалось отправить сообщение в Telegram. Проверьте правильность токена и ID группы.'
      });
    } finally {
      setIsTestingTelegram(false);
    }
  };

  const handleSave = async (e) => {
    if (e) e.preventDefault();
    if (!formData.name.trim()) {
      setNotification({ type: 'error', text: 'Название ресторана не может быть пустым' });
      return;
    }

    setIsSaving(true);
    setNotification(null);

    try {
      const payload = {
        name: formData.name.trim(),
        tagline: formData.tagline.trim(),
        description: formData.description.trim(),
        slug: formData.slug.trim(),
        default_locale: formData.default_locale,
        supported_locales: formData.supported_locales,
        currency: formData.currency,
        call_types_enabled: formData.call_types_enabled,
        service_charge_percent: Number(formData.service_charge_percent) || 0,
        ...telegramPayload(formData),
        theme_config: {
          ...(restaurant?.theme || {}),
          contact_info: {
            phone: formData.phone.trim(),
            address: formData.address.trim(),
            hours: formData.hours.trim()
          }
        }
      };

      const currentSlug = restaurant?.slug || formData.slug;
      const res = await menuService.updateRestaurant(currentSlug, payload);

      setNotification({
        type: 'success',
        text: 'Настройки ресторана успешно сохранены!'
      });

      if (onRestaurantUpdated) {
        onRestaurantUpdated(res);
      }

      // If slug changed, reload to new slug
      if (formData.slug !== currentSlug) {
        setTimeout(() => {
          window.location.reload();
        }, 1200);
      }
    } catch (err) {
      setNotification({
        type: 'error',
        text: err.message || 'Ошибка при сохранении настроек'
      });
    } finally {
      setIsSaving(false);
    }
  };

  const menuUrl = `${window.location.origin}/menu/${formData.slug || 'asr-royale'}`;

  return (
    <div style={{ maxWidth: '960px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <PageHead actions={<Button icon={Save} disabled={isSaving} onClick={handleSave}>{isSaving ? 'Сохраняю…' : 'Сохранить'}</Button>}>
        Название, языки меню, контакты, валюта и Telegram смены
      </PageHead>

      {notification && <Banner kind={notification.type === 'success' ? 'good' : 'bad'}>{notification.text}</Banner>}

      {/* SECTION 1: Brand & Identity */}
      <Card style={{ padding: '24px 32px' }}>
        <SectionTitle>О заведении</SectionTitle>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '20px' }}>
          {/* Restaurant Name */}
          <div style={{ gridColumn: '1 / -1' }}>
            <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              Название
            </label>
            <input
              type="text"
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder="Например: ASR Maison Royale, Ресторан Памир, Steakhouse..."
              className="ad-input"
            />
            <div style={{ fontSize: '12px', color: 'var(--text-dim)', marginTop: '4px' }}>
              Видно гостю в шапке меню
            </div>
          </div>

          {/* Tagline */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              Подзаголовок
            </label>
            <input
              type="text"
              value={formData.tagline}
              onChange={(e) => setFormData({ ...formData, tagline: e.target.value })}
              placeholder="Например: Haute Cuisine & Dry-Aged Steaks"
              className="ad-input"
            />
          </div>

          {/* Slug */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              Адрес страницы
            </label>
            <input
              type="text"
              value={formData.slug}
              onChange={(e) => setFormData({ ...formData, slug: e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, '') })}
              placeholder="asr-royale"
              className="ad-input" style={{ fontFamily: 'monospace' }}
            />
          </div>

          {/* Description */}
          <div style={{ gridColumn: '1 / -1' }}>
            <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              Описание
            </label>
            <textarea
              rows={3}
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              placeholder="Расскажите о концепции, шеф-поваре или ключевых особенностях заведения..."
              className="ad-input" style={{ resize: 'vertical' }}
            />
          </div>
        </div>

        {/* Live URL Link */}
        <div
          style={{
            marginTop: '20px',
            paddingTop: '16px',
            borderTop: '1px solid var(--line)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '12px'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', color: 'var(--text-muted)' }}>
            <span>Ссылка на меню гостя:</span>
            <span style={{ color: 'var(--accent-gold)', fontWeight: '500' }}>{menuUrl}</span>
          </div>

          <a href={menuUrl} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
            <Button variant="outline" size="sm" icon={ExternalLink}>
              Открыть меню
            </Button>
          </a>
        </div>
      </Card>

      {/* SECTION 2: Languages & Localization */}
      <Card style={{ padding: '24px 32px' }}>
        <SectionTitle hint="Гость переключает их в шапке меню">Языки меню</SectionTitle>

        {/* Default language selector */}
        <div style={{ marginBottom: '24px' }}>
          <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
            Основной язык
          </label>
          <Segments label="Основной язык" value={formData.default_locale} onChange={(code) => setFormData({ ...formData, default_locale: code })}
            items={formData.supported_locales.map((code) => ({ id: code, label: AVAILABLE_LANGUAGES.find((l) => l.code === code)?.label || code }))} />
        </div>

        {/* Supported Languages Toggles */}
        <div>
          <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '12px', fontWeight: '500' }}>
            Языки, доступные гостю
          </label>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', columnGap: '32px' }}>
            {AVAILABLE_LANGUAGES.map((lang) => (
              <div key={lang.code} className="ad-toggle">
                <span>{lang.label}</span>
                <Switch on={formData.supported_locales.includes(lang.code)} onChange={() => handleToggleLocale(lang.code)} label={lang.label} />
              </div>
            ))}
          </div>
        </div>
      </Card>

      {/* SECTION 3: Contacts & Operations */}
      <Card style={{ padding: '24px 32px' }}>
        <SectionTitle>Контакты и часы работы</SectionTitle>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '20px' }}>
          {/* Phone */}
          <div>
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              <span>Телефон для брони</span>
            </label>
            <input
              type="text"
              value={formData.phone}
              onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
              placeholder="+992 900 00 00 00"
              className="ad-input"
            />
          </div>

          {/* Address */}
          <div>
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              <span>Адрес</span>
            </label>
            <input
              type="text"
              value={formData.address}
              onChange={(e) => setFormData({ ...formData, address: e.target.value })}
              placeholder="пр. Рудаки, 12"
              className="ad-input"
            />
          </div>

          {/* Working hours */}
          <div>
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
              <span>Время работы</span>
            </label>
            <input
              type="text"
              value={formData.hours}
              onChange={(e) => setFormData({ ...formData, hours: e.target.value })}
              placeholder="11:00 — 23:00 ежедневно"
              className="ad-input"
            />
          </div>
        </div>
      </Card>

      {/* SECTION 4: Restaurant Economics & Currency */}
      <Card style={{ padding: '24px 32px' }}>
        <SectionTitle hint="Действуют в меню, счёте, на уличном экране и в сообщениях Telegram">Валюта и обслуживание</SectionTitle>

        {/* Currency Selector */}
        <div style={{ marginBottom: '20px' }}>
          <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
            Валюта
          </label>
          <div className="ad-segments" role="group" aria-label="Валюта">
            {[
              { code: 'TJS', label: 'TJS (Сомони)', symbol: 'смн' },
              { code: 'RUB', label: 'RUB (Рубли)', symbol: '₽' },
              { code: 'USD', label: 'USD (Доллар)', symbol: '$' },
              { code: 'EUR', label: 'EUR (Евро)', symbol: '€' },
              { code: 'KZT', label: 'KZT (Тенге)', symbol: '₸' },
              { code: 'UZS', label: 'UZS (Сум)', symbol: "so'm" },
              { code: 'AED', label: 'AED (Дирхам)', symbol: 'د.إ' }
            ].map((c) => {
              const isSelected = formData.currency === c.code;
              return (
                <button key={c.code} type="button" aria-pressed={isSelected} title={c.label}
                  onClick={() => setFormData({ ...formData, currency: c.code })}>
                  {c.code} <small>{c.symbol}</small>
                </button>
              );
            })}
          </div>
        </div>

        {/* Service Charge Sub-section */}
        <div style={{ borderTop: '1px solid var(--line)', paddingTop: '16px' }}>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
            <div style={{ width: '160px' }}>
              <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px', fontWeight: '500' }}>
                Процент обслуживания
              </label>
              <div style={{ position: 'relative' }}>
                <input
                  type="number"
                  min="0"
                  max="30"
                  step="0.5"
                  value={formData.service_charge_percent}
                  onChange={(e) => setFormData({ ...formData, service_charge_percent: e.target.value })}
                  className="ad-input" style={{ padding: '12px 32px 12px 16px' }}
                />
                <span style={{ position: 'absolute', right: '14px', top: '50%', transform: 'translateY(-50%)', color: 'var(--accent-gold)', fontWeight: '600' }}>
                  %
                </span>
              </div>
            </div>

            {/* Quick Presets */}
            <div>
              <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
                Частые значения
              </label>
              <Segments label="Процент обслуживания" value={Number(formData.service_charge_percent)}
                onChange={(pct) => setFormData({ ...formData, service_charge_percent: pct })}
                items={[0, 10, 12, 15, 20].map((pct) => ({ id: pct, label: pct === 0 ? 'Без сбора' : `${pct}%` }))} />
            </div>
          </div>
          <p style={{ fontSize: '12px', color: 'var(--text-dim)', margin: 0 }}>
            Счёт на 300 {formData.currency}: обслуживание {(3 * Number(formData.service_charge_percent)).toFixed(1)}, к оплате {(300 + 3 * Number(formData.service_charge_percent)).toFixed(1)} {formData.currency}
          </p>
        </div>
        </div>
      </Card>

      {/* SECTION 5: Telegram Bot Live Dispatch Notifications */}
      <Card style={{ padding: '24px 32px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '20px', borderBottom: '1px solid var(--line)', paddingBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
          <div className="ad-section" style={{ margin: 0 }}>
            <h3>Telegram смены</h3>
            <p>Вызовы, просьбы принести счёт и заказы приходят в чат персонала</p>
          </div>

          {/* Status & Toggle Switch */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            {formData.telegram_enabled && botReady && <span className="ad-tag good">Работает</span>}
            <Switch on={formData.telegram_enabled} onChange={(on) => setFormData({ ...formData, telegram_enabled: on })} label="Отправлять сообщения в Telegram" />
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '16px' }}>
            {/* Bot Token */}
            <div>
              <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
                Токен бота
              </label>
              <input
                type="text"
                value={formData.telegram_bot_token}
                onChange={(e) => setFormData({ ...formData, telegram_bot_token: e.target.value })}
                autoComplete="off"
                placeholder={hasBotToken ? 'Токен сохранён. Введите новый, чтобы заменить' : '123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ'}
                className="ad-input" style={{ fontFamily: 'monospace' }}
              />
              <span style={{ display: 'block', fontSize: '12px', color: 'var(--text-dim)', marginTop: '4px' }}>
                Создайте бота у @BotFather и скопируйте токен
              </span>
            </div>

            {/* Chat ID */}
            <div>
              <label style={{ display: 'block', fontSize: '13px', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: '500' }}>
                ID чата смены
              </label>
              <input
                type="text"
                value={formData.telegram_chat_id}
                onChange={(e) => setFormData({ ...formData, telegram_chat_id: e.target.value })}
                placeholder="-1001234567890 или @restaurant_staff_chat"
                className="ad-input" style={{ fontFamily: 'monospace' }}
              />
              <span style={{ display: 'block', fontSize: '12px', color: 'var(--text-dim)', marginTop: '4px' }}>
                Добавьте бота в группу смены администратором
              </span>
            </div>
          </div>

          {/* Test Telegram Dispatch Button */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', paddingTop: '6px' }}>
            <button
              type="button"
              disabled={isTestingTelegram || !botReady}
              onClick={handleTestTelegram}
              className="ad-btn outline small"
            >
              <Send size={15} />
              <span>{isTestingTelegram ? 'Отправляю…' : 'Отправить пробное сообщение'}</span>
            </button>

            {hasBotToken && (
              <button
                type="button"
                onClick={handleRemoveTelegram}
                className="ad-btn danger small"
              >
                Удалить токен
              </button>
            )}

            {telegramTestFeedback && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  fontSize: '13px',
                  color: telegramTestFeedback.type === 'success' ? 'var(--good)' : 'var(--bad)'
                }}
              >
                {telegramTestFeedback.type === 'success' ? <CheckCircle size={16} /> : <AlertCircle size={16} />}
                <span>{telegramTestFeedback.text}</span>
              </div>
            )}
          </div>
        </div>
      </Card>
    </div>
  );
};
