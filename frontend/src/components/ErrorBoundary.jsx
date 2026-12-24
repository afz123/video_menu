import React from 'react';
import { guestText } from '../context/guestText';

const RELOAD_MS = 20000;

/** Ошибка в одном блоке не оставляет гостя и киоск перед чёрным экраном. */
export class ErrorBoundary extends React.Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  componentDidCatch(error, info) {
    console.error('Экран не отрисовался:', error, info?.componentStack);
    // У киоска нет персонала рядом: он перезапускается сам
    if (this.props.autoReload) this.timer = setTimeout(() => window.location.reload(), RELOAD_MS);
  }

  componentWillUnmount() { clearTimeout(this.timer); }

  render() {
    if (!this.state.failed) return this.props.children;
    const say = (text) => guestText(text, document.documentElement.lang === 'tg' ? 'tj' : document.documentElement.lang);
    return (
      <div role="alert" style={{ minHeight: '100dvh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '16px', padding: '24px', textAlign: 'center', background: 'var(--bg-core)', color: 'var(--text-main)' }}>
        <h2 style={{ fontSize: '22px', margin: 0 }}>{say('Экран не открылся')}</h2>
        <p style={{ color: 'var(--text-muted)', margin: 0, maxWidth: '360px' }}>{say('Обновите страницу. Если не поможет, позовите сотрудника.')}</p>
        <button type="button" onClick={() => window.location.reload()} style={{ minHeight: '48px', padding: '0 24px', borderRadius: '12px', border: 'none', background: 'var(--accent-gold)', color: 'var(--bg-core)', fontSize: '16px', fontWeight: 600, cursor: 'pointer' }}>{say('Обновить')}</button>
      </div>
    );
  }
}
