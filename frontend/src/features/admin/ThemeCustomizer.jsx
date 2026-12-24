import React, { useState } from 'react';
import { Button, Card, PageHead, SectionTitle, notify } from './ui';
import { useTheme } from '../../context/ThemeContext';
import { menuService } from '../../services/menuService';
import { Check } from 'lucide-react';

const PRESET_THEMES = [
  {
    id: 'luxury_dark_gold',
    name: 'Золото',
    bg: '#08080a',
    accent: '#d4af37',
    border: 'rgba(212, 175, 55, 0.3)'
  },
  {
    id: 'emerald_royale',
    name: 'Изумруд',
    bg: '#050f0c',
    accent: '#10b981',
    border: 'rgba(16, 185, 129, 0.3)'
  },
  {
    id: 'ruby_velvet',
    name: 'Рубин',
    bg: '#0f0508',
    accent: '#e11d48',
    border: 'rgba(225, 29, 72, 0.3)'
  },
  {
    id: 'platinum_noir',
    name: 'Платина',
    bg: '#0a0a0c',
    accent: '#e2e8f0',
    border: 'rgba(226, 232, 240, 0.3)'
  }
];

export const ThemeCustomizer = ({ restaurantSlug, initialTheme, onSaved }) => {
  const { setTheme } = useTheme();
  const [themeState, setThemeState] = useState(initialTheme || {});
  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);

  const colors = themeState.colors || {
    background: '#09090b',
    primary_accent: '#d4af37',
    surface: 'rgba(18, 18, 22, 0.70)'
  };

  const kiosk = themeState.kiosk_settings || {
    inactivity_seconds: 45,
    headline: 'ASR Maison Royale',
    subheadline: 'Коснитесь экрана, чтобы открыть меню'
  };

  const applyPreset = (preset) => {
    const updated = {
      ...themeState,
      theme_id: preset.id,
      colors: {
        ...colors,
        background: preset.bg,
        primary_accent: preset.accent,
        border_glow: preset.border
      }
    };
    setThemeState(updated);
    setTheme(updated);
  };

  const handleSave = async () => {
    setIsSaving(true);
    try {
      await menuService.updateTheme(restaurantSlug, themeState);
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 2500);
      if (onSaved) onSaved(themeState);
    } catch (err) {
      notify('Ошибка при сохранении темы: ' + err.message);
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="ad-stack" style={{ maxWidth: '960px' }}>
      <PageHead actions={(
        <>
          {savedSuccess && <span className="ad-tag good" role="status">Сохранено</span>}
          <Button onClick={handleSave} disabled={isSaving} icon={Check}>{isSaving ? 'Сохраняю…' : 'Сохранить'}</Button>
        </>
      )}>
        Цвета меню гостя и уличного экрана. Админка берёт только акцент
      </PageHead>

      <Card>
      <SectionTitle hint="Готовая палитра или свои цвета">Цвета</SectionTitle>
      {/* Preset Palettes */}
      <div style={{ marginBottom: '24px' }}>
        <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '12px' }}>
          Палитры
        </label>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: '12px' }}>
          {PRESET_THEMES.map((p) => {
            const isSelected = colors.primary_accent === p.accent;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p)}
                style={{
                  background: p.bg,
                  border: isSelected ? `1px solid ${p.accent}` : '1px solid rgba(255,255,255,0.1)',
                  borderRadius: '12px',
                  padding: '12px',
                  cursor: 'pointer',
                  textAlign: 'left',
                  transition: 'background-color .15s, border-color .15s, color .15s',
                  position: 'relative'
                }}
              >
                <div style={{ width: '20px', height: '20px', borderRadius: '50%', background: p.accent, marginBottom: '8px' }} />
                <div style={{ fontSize: '13px', fontWeight: '500', color: '#ededed' }}>{p.name}</div>
                {isSelected && (
                  <div style={{ position: 'absolute', top: '10px', right: '10px', color: p.accent }}>
                    <Check size={16} />
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Custom Color Pickers */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px', marginBottom: 0 }}>
        <div>
          <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
            Акцент
          </label>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              type="color"
              value={colors.primary_accent}
              onChange={(e) => {
                const updated = {
                  ...themeState,
                  colors: { ...colors, primary_accent: e.target.value }
                };
                setThemeState(updated);
                setTheme(updated);
              }}
              style={{ width: '42px', height: '42px', borderRadius: '8px', border: 'none', cursor: 'pointer', background: 'transparent' }}
            />
            <input
              type="text"
              value={colors.primary_accent}
              onChange={(e) => {
                const updated = {
                  ...themeState,
                  colors: { ...colors, primary_accent: e.target.value }
                };
                setThemeState(updated);
                setTheme(updated);
              }}
              className="ad-input" style={{ flex: 1 }}
            />
          </div>
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
            Фон меню
          </label>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              type="color"
              value={colors.background}
              onChange={(e) => {
                const updated = {
                  ...themeState,
                  colors: { ...colors, background: e.target.value }
                };
                setThemeState(updated);
                setTheme(updated);
              }}
              style={{ width: '42px', height: '42px', borderRadius: '8px', border: 'none', cursor: 'pointer', background: 'transparent' }}
            />
            <input
              type="text"
              value={colors.background}
              onChange={(e) => {
                const updated = {
                  ...themeState,
                  colors: { ...colors, background: e.target.value }
                };
                setThemeState(updated);
                setTheme(updated);
              }}
              className="ad-input" style={{ flex: 1 }}
            />
          </div>
        </div>
      </div>

      </Card>

      <Card>
        <SectionTitle hint="Заставка, которую видят прохожие">Уличный экран</SectionTitle>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '12px' }}>
          <div>
            <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
              Заголовок заставки
            </label>
            <input
              type="text"
              value={kiosk.headline || ''}
              onChange={(e) => setThemeState({
                ...themeState,
                kiosk_settings: { ...kiosk, headline: e.target.value }
              })}
              className="ad-input"
            />
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
              Вернуться к заставке без касаний через, секунд
            </label>
            <input
              type="number"
              min="10"
              max="300"
              value={kiosk.inactivity_seconds || 45}
              onChange={(e) => setThemeState({
                ...themeState,
                kiosk_settings: { ...kiosk, inactivity_seconds: parseInt(e.target.value, 10) || 45 }
              })}
              className="ad-input"
            />
          </div>
        </div>
      </Card>
    </div>
  );
};
