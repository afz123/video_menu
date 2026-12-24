import React, { useState } from 'react';
import { Banner, Button, Card, notify } from './ui';
import { menuService } from '../../services/menuService';
import { X } from 'lucide-react';

const CURRENCIES = [
  { code: 'TJS', label: 'TJS (Сомони)', symbol: 'смн' },
  { code: 'RUB', label: 'RUB (Рубли)', symbol: '₽' },
  { code: 'USD', label: 'USD (Доллары)', symbol: '$' },
  { code: 'EUR', label: 'EUR (Евро)', symbol: '€' },
  { code: 'KZT', label: 'KZT (Тенге)', symbol: '₸' },
  { code: 'UZS', label: 'UZS (Сум)', symbol: 'сум' },
  { code: 'AED', label: 'AED (Дирхамы)', symbol: 'د.إ' }
];

export const CreateRestaurantModal = ({
  existingRestaurants = [],
  onClose,
  onCreated
}) => {
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [tagline, setTagline] = useState('');
  const [currency, setCurrency] = useState('TJS');
  const [serviceCharge, setServiceCharge] = useState('10.0');
  const [donorSlug, setDonorSlug] = useState('');
  const [adminUsername, setAdminUsername] = useState('');
  const [adminPassword, setAdminPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);

  // Auto-generate URL slug from restaurant name if user hasn't edited slug manually
  const [isSlugManual, setIsSlugManual] = useState(false);

  const handleNameChange = (e) => {
    const val = e.target.value;
    setName(val);
    if (!isSlugManual) {
      const generated = val
        .toLowerCase()
        .replace(/[^a-z0-9а-яё]/gi, '-')
        .replace(/-+/g, '-')
        .replace(/^-|-$/g, '');
      setSlug(generated);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Введите название заведения');
      return;
    }
    if (!slug.trim()) {
      setError('Введите URL-идентификатор (slug)');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    try {
      const payload = {
        name: name.trim(),
        slug: slug.trim(),
        tagline: tagline.trim() || undefined,
        currency: currency,
        service_charge_percent: Number.isFinite(parseFloat(serviceCharge)) ? parseFloat(serviceCharge) : 10.0,
        admin_username: adminUsername.trim() || undefined,
        admin_password: adminPassword.trim() || undefined
      };

      const newRest = await menuService.createRestaurant(payload);

      // If a donor restaurant was selected, clone its menu into the new branch!
      if (donorSlug && donorSlug !== newRest.slug) {
        try {
          await menuService.cloneMenu(newRest.slug, donorSlug);
        } catch (cloneErr) {
          notify('Заведение создано, но меню не скопировалось: ' + cloneErr.message);
        }
      }

      onCreated(newRest);
    } catch (err) {
      console.error(err);
      setError(err.message || 'Ошибка создания заведения');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0, 0, 0, 0.85)',
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '20px'
      }}
      onClick={onClose}
    >
      <div
        style={{
          width: '100%',
          maxWidth: '640px',
          maxHeight: '90vh',
          overflowY: 'auto',
          pointerEvents: isSubmitting ? 'none' : 'auto',
          opacity: isSubmitting ? 0.7 : 1,
          transition: 'opacity 0.2s ease'
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <Card style={{ padding: '24px' }}>
          {/* Header */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '24px' }}>
            <div>
              <h2 style={{ fontSize: '20px', color: 'var(--text-main)', margin: 0 }}>
                Новое заведение
              </h2>
            </div>
            <button
              onClick={onClose}
              className="ad-icon"
            >
              <X size={18} />
            </button>
          </div>

          {error && (
            <div style={{ marginBottom: '20px' }}><Banner>{error}</Banner></div>
          )}

          <form onSubmit={handleSubmit}>
            {/* 1. Name & Slug */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '20px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  Название
                </label>
                <input
                  type="text"
                  required
                  placeholder="Например: Grand Steakhouse"
                  value={name}
                  onChange={handleNameChange}
                  className="ad-input"
                />
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  Адрес страницы
                </label>
                <input
                  type="text"
                  required
                  placeholder="grand-steakhouse"
                  value={slug}
                  onChange={(e) => {
                    setIsSlugManual(true);
                    setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''));
                  }}
                  className="ad-input" style={{ fontFamily: 'monospace' }}
                />
              </div>
            </div>

            {/* Tagline */}
            <div style={{ marginBottom: '20px' }}>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                Подзаголовок
              </label>
              <input
                type="text"
                placeholder="Премиальный стейкхаус и сухая выдержка Black Angus"
                value={tagline}
                onChange={(e) => setTagline(e.target.value)}
                className="ad-input"
              />
            </div>

            {/* Currency & Service Charge */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '20px' }}>
              <div>
                <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  <span>Валюта</span>
                </label>
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  className="ad-input"
                >
                  {CURRENCIES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  <span>Обслуживание, %</span>
                </label>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="30"
                  value={serviceCharge}
                  onChange={(e) => setServiceCharge(e.target.value)}
                  className="ad-input"
                />
              </div>
            </div>

            {/* 3. Donor Menu Cloning Option (Instant Rollout) */}
            {existingRestaurants.length > 0 && (
              <div style={{ borderTop: '1px solid var(--line)', paddingTop: '20px', marginBottom: '20px' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: '500', color: 'var(--text-main)', marginBottom: '4px' }}>
                  <span>Скопировать меню</span>
                </label>
                <p style={{ fontSize: '12px', color: 'var(--text-muted)', margin: '0 0 8px 0' }}>
                  Разделы, блюда, добавки и видео перейдут в новое заведение
                </p>
                <select
                  value={donorSlug}
                  onChange={(e) => setDonorSlug(e.target.value)}
                  className="ad-input"
                >
                  <option value="">Не копировать, начать с пустого меню</option>
                  {existingRestaurants.map((r) => (
                    <option key={r.slug} value={r.slug}>
                      {r.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* 4. Branch Manager Credentials (Login & Password) */}
            <div style={{ marginBottom: '24px', borderTop: '1px solid var(--line)', paddingTop: '20px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                <span style={{ fontSize: '13px', fontWeight: '600', color: 'var(--text-main)' }}>
                  Вход для управляющего
                </span>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--text-muted)', margin: '0 0 12px' }}>
                Он увидит только это заведение. Оставьте пустым, если управляющего пока нет
              </p>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px', fontWeight: '500' }}>
                    Логин
                  </label>
                  <input
                    type="text"
                    placeholder={`Например: manager_${slug || 'branch'}`}
                    value={adminUsername}
                    onChange={(e) => setAdminUsername(e.target.value)}
                    className="ad-input"
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px', fontWeight: '500' }}>
                    Пароль
                  </label>
                  <input
                    type="text"
                    autoComplete="new-password"
                    value={adminPassword}
                    onChange={(e) => setAdminPassword(e.target.value)}
                    className="ad-input"
                  />
                </div>
              </div>
            </div>

            {/* Actions */}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px' }}>
              <button
                type="button"
                onClick={onClose}
                disabled={isSubmitting}
                className="ad-btn outline"
              >
                Отмена
              </button>
              <Button
                type="submit"
                variant="primary"
                disabled={isSubmitting}
              >
                {isSubmitting ? 'Создаю…' : 'Создать'}
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
};
