import React, { useState } from 'react';
import { Banner, Button, Card, notify } from './ui';
import { menuService } from '../../services/menuService';

const MIN_LENGTH = 8;

/** Сотрудник меняет свой пароль. На других его устройствах вход закрывается. */
export const PasswordModal = ({ onClose }) => {
  const [form, setForm] = useState({ current: '', next: '', repeat: '' });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const field = (key, label, autoComplete) => (
    <label key={key}>
      <span className="ad-sub" style={{ marginBottom: 6 }}>{label}</span>
      <input type="password" className="ad-input" autoComplete={autoComplete} value={form[key]} required
        onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </label>
  );

  const submit = async (e) => {
    e.preventDefault();
    if (form.next.trim().length < MIN_LENGTH) return setError(`Новый пароль должен быть не короче ${MIN_LENGTH} символов`);
    if (form.next !== form.repeat) return setError('Новые пароли не совпали');
    setBusy(true);
    setError(null);
    try {
      const res = await menuService.changeAdminPassword({ current_password: form.current, new_password: form.next });
      if (res.token) sessionStorage.setItem('admin_session_token', res.token);
      notify(res.message, 'good');
      onClose();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
    return undefined;
  };

  return (
    <div role="dialog" aria-modal="true" aria-label="Смена пароля" onClick={(e) => e.target === e.currentTarget && onClose()}
      style={{ position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0, 0, 0, .75)', display: 'grid', placeItems: 'center', padding: 20 }}>
      <Card style={{ width: '100%', maxWidth: 400 }}>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <h3 style={{ fontSize: 18 }}>Смена пароля</h3>
          {error && <Banner>{error}</Banner>}
          {field('current', 'Текущий пароль', 'current-password')}
          {field('next', 'Новый пароль', 'new-password')}
          {field('repeat', 'Новый пароль ещё раз', 'new-password')}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <Button variant="outline" onClick={onClose}>Отмена</Button>
            <Button type="submit" disabled={busy}>{busy ? 'Сохраняю…' : 'Сменить'}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
};
