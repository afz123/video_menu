import React, { useState } from 'react';
import './admin.css';
import { Banner, Button } from './ui';
import { menuService } from '../../services/menuService';
import { Eye, EyeOff } from 'lucide-react';

export const AdminLogin = ({
  onAuthenticated,
  restaurantSlug = 'asr-royale',
  title = 'Вход для персонала',
  description = 'Логин и пароль выдаёт управляющий',
  submitLabel = 'Войти',
  notice = null
}) => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleLogin = async (e) => {
    if (e) e.preventDefault();
    if (!username.trim()) {
      setError('Введите логин учетной записи');
      return;
    }
    if (!password.trim()) {
      setError('Введите пароль для входа');
      return;
    }

    setIsLoading(true);
    setError(null);

    try {
      const res = await menuService.loginAdmin(password.trim(), restaurantSlug, username.trim());
      if (res && res.token) {
        sessionStorage.setItem('admin_session_token', res.token);
        sessionStorage.setItem('admin_session_role', res.role || 'manager');
        sessionStorage.setItem('admin_session_slug', res.restaurant_slug || '');
        sessionStorage.setItem('admin_session_notice', res.notice || '');
        if (res.permissions) {
          sessionStorage.setItem('admin_session_permissions', JSON.stringify(res.permissions));
        }
        onAuthenticated(res.token, res);
      } else {
        setError('Неверный логин или пароль');
      }
    } catch (err) {
      setError(err.message || 'Неверный логин или пароль');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="admin ad-login">
      <form onSubmit={handleLogin}>
        <div>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>

        {(error || notice) && <Banner>{error || notice}</Banner>}

        <label>
          Логин
          <input type="text" autoFocus autoComplete="username" autoCapitalize="none" spellCheck={false}
            value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>

        <label>
          Пароль
          <div>
            <input data-secret type={showPassword ? 'text' : 'password'} autoComplete="current-password"
              value={password} onChange={(e) => setPassword(e.target.value)} />
            <button type="button" className="ad-icon" onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? 'Скрыть пароль' : 'Показать пароль'}>
              {showPassword ? <EyeOff size={18} strokeWidth={1.5} /> : <Eye size={18} strokeWidth={1.5} />}
            </button>
          </div>
        </label>

        <Button type="submit" disabled={isLoading}>{isLoading ? 'Проверяю…' : submitLabel}</Button>
        <a href={`/menu/${restaurantSlug}`}>Открыть меню гостя</a>
      </form>
    </div>
  );
};
