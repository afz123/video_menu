import React, { useState, useEffect } from 'react';
import { Banner, Button, Card, Empty, PageHead, Switch } from './ui';
import { menuService } from '../../services/menuService';
import { Edit2, Eye, EyeOff, Trash2, UserPlus, X } from 'lucide-react';

const ROLES = [
  {
    id: 'manager',
    label: 'Управляющий',
    desc: 'Полный доступ к заведению, блюдам, персоналу и настройкам',
    defaultPermissions: ['view_menu', 'toggle_stop_list', 'edit_dish', 'manage_reservations', 'resolve_requests', 'manage_staff']
  },
  {
    id: 'hostess',
    label: 'Хостес',
    desc: 'Журнал броней, шахматка, рассадка гостей за столы и фото-карта',
    defaultPermissions: ['view_menu', 'manage_reservations', 'resolve_requests']
  },
  {
    id: 'waiter',
    label: 'Официант',
    desc: 'Стоп-лист и закрытие вызовов / чеков гостей',
    defaultPermissions: ['view_menu', 'toggle_stop_list', 'resolve_requests', 'operate_pos']
  },
  {
    id: 'chef',
    label: 'Повар',
    desc: 'Монитор раздачи кухни (KDS) и экстренная остановка блюд (стоп-лист)',
    defaultPermissions: ['view_menu', 'toggle_stop_list']
  },
  {
    id: 'cashier',
    label: 'Кассир',
    desc: 'Счета, оплата, отмены и кассовая смена',
    defaultPermissions: ['view_menu', 'toggle_stop_list', 'resolve_requests', 'operate_pos', 'manage_shift', 'cancel_orders']
  },
  {
    id: 'courier',
    label: 'Курьер',
    desc: 'Заказы доставки и самовывоза',
    defaultPermissions: ['view_menu', 'manage_delivery']
  },
  {
    id: 'storekeeper',
    label: 'Кладовщик',
    desc: 'Склад, техкарты и закупки',
    defaultPermissions: ['view_menu', 'manage_inventory', 'manage_purchasing']
  },
  {
    id: 'owner',
    label: 'Владелец заведения',
    desc: 'Показатели, финансы, зарплата и журнал действий',
    defaultPermissions: ['view_menu', 'view_analytics', 'manage_finance', 'manage_payroll', 'manage_guests', 'manage_settings']
  }
];

const PERMISSION_OPTIONS = [
  {
    key: 'toggle_stop_list',
    label: 'Стоп-лист',
    desc: 'Снять блюдо с продажи и вернуть'
  },
  {
    key: 'resolve_requests',
    label: 'Вызовы и просьбы гостей',
    desc: 'Видеть и завершать вызовы, заказы и просьбы принести счёт'
  },
  {
    key: 'manage_reservations',
    label: 'Брони и столы',
    desc: 'Подтверждение броней, рассадка гостей и смена столов'
  },
  {
    key: 'edit_dish',
    label: 'Меню и цены',
    desc: 'Создание блюд, изменение цен, граммовок и состава'
  },
  {
    key: 'manage_staff',
    label: 'Сотрудники',
    desc: 'Добавление новых сотрудников, выдача паролей и прав'
  },
  {
    key: 'operate_pos',
    label: 'Работа с кассой',
    desc: 'Счета столов, приём заказов и оплата'
  },
  {
    key: 'manage_shift',
    label: 'Кассовая смена',
    desc: 'Открытие и закрытие смены, внесение и изъятие наличных'
  },
  {
    key: 'cancel_orders',
    label: 'Отмены, скидки и возвраты',
    desc: 'Удаление позиций, скидка на счёт и возврат денег'
  },
  {
    key: 'manage_purchasing',
    label: 'Закупки',
    desc: 'Поставщики, план закупок и заявки'
  },
  {
    key: 'manage_inventory',
    label: 'Склад и техкарты',
    desc: 'Накладные, списания, инвентаризация и состав блюд'
  },
  {
    key: 'manage_finance',
    label: 'Финансы',
    desc: 'Счета, расходы, оплата поставщикам и отчёт о прибыли'
  },
  {
    key: 'view_analytics',
    label: 'Аналитика',
    desc: 'Обзор модулей, показатели и подсказки'
  },
  {
    key: 'manage_delivery',
    label: 'Доставка',
    desc: 'Подтверждение заказов, курьеры и условия доставки'
  },
  {
    key: 'manage_guests',
    label: 'Гости и бонусы',
    desc: 'База гостей, правила и ручное начисление бонусов'
  },
  {
    key: 'manage_payroll',
    label: 'График и зарплата',
    desc: 'Смены, табель, премии, штрафы и выплаты'
  },
  {
    key: 'manage_settings',
    label: 'Настройки заведения',
    desc: 'Реквизиты, оформление, конструктор, отчёты в Telegram и журнал действий'
  }
];

export const StaffManager = ({ restaurantSlug }) => {
  const [staffList, setStaffList] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);

  // Modal State
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [formData, setFormData] = useState({
    username: '',
    password: '',
    role: 'waiter',
    permissions: ROLES.find((r) => r.id === 'waiter').defaultPermissions,
    is_active: true
  });
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Delete Confirm State
  const [deletingId, setDeletingId] = useState(null);

  const loadStaff = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await menuService.getStaffMembers(restaurantSlug);
      setStaffList(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || 'Ошибка загрузки списка сотрудников');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadStaff();
  }, [restaurantSlug]);

  const handleOpenCreate = () => {
    setEditingUser(null);
    setFormData({
      username: '',
      password: '',
      role: 'waiter',
      permissions: ROLES.find((r) => r.id === 'waiter').defaultPermissions,
      is_active: true
    });
    setShowPassword(false);
    setIsModalOpen(true);
  };

  const handleOpenEdit = (user) => {
    setEditingUser(user);
    setFormData({
      username: user.username,
      password: '',
      role: user.role || 'waiter',
      permissions: user.permissions || [],
      is_active: user.is_active !== false
    });
    setShowPassword(false);
    setIsModalOpen(true);
  };

  const handleRoleChange = (newRole) => {
    const roleDef = ROLES.find((r) => r.id === newRole);
    setFormData((prev) => ({
      ...prev,
      role: newRole,
      permissions: roleDef ? [...roleDef.defaultPermissions] : prev.permissions
    }));
  };

  const togglePermission = (permKey) => {
    setFormData((prev) => {
      const current = prev.permissions || [];
      if (current.includes(permKey)) {
        return { ...prev, permissions: current.filter((p) => p !== permKey) };
      } else {
        return { ...prev, permissions: [...current, permKey] };
      }
    });
  };

  const handleSubmit = async (e) => {
    if (e) e.preventDefault();
    if (!formData.username.trim()) {
      setError('Укажите логин сотрудника');
      return;
    }
    if (!editingUser && !formData.password.trim()) {
      setError('Укажите первоначальный пароль сотрудника');
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      if (editingUser) {
        const updatePayload = {
          role: formData.role,
          permissions: formData.permissions,
          is_active: formData.is_active
        };
        if (formData.password.trim()) {
          updatePayload.password = formData.password.trim();
        }
        await menuService.updateStaffMember(editingUser.id, updatePayload);
        setSuccessMsg(`Данные сотрудника ${formData.username} успешно обновлены`);
      } else {
        await menuService.createStaffMember({
          username: formData.username.trim(),
          password: formData.password.trim(),
          role: formData.role,
          permissions: formData.permissions,
          restaurant_slug: restaurantSlug
        });
        setSuccessMsg(`Сотрудник ${formData.username} успешно добавлен`);
      }
      setIsModalOpen(false);
      await loadStaff();
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err) {
      setError(err.message || 'Ошибка при сохранении сотрудника');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDelete = async (user) => {
    if (!window.confirm(`Удалить сотрудника ${user.username}?`)) return;
    setDeletingId(user.id);
    try {
      await menuService.deleteStaffMember(user.id);
      setSuccessMsg(`Сотрудник ${user.username} удален`);
      await loadStaff();
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err) {
      setError(err.message || 'Ошибка при удалении сотрудника');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div style={{ maxWidth: '1200px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <PageHead actions={<Button icon={UserPlus} onClick={handleOpenCreate}>Добавить сотрудника</Button>}>
        У каждого свой логин. Права решают, какие разделы и действия ему доступны
      </PageHead>

      {successMsg && <Banner kind="good">{successMsg}</Banner>}
      {error && <Banner>{error}</Banner>}

      <Card style={{ padding: 0 }}>
        {isLoading ? (
          <Empty title="Загрузка…" />
        ) : staffList.length === 0 ? (
          <Empty title="Сотрудников пока нет">
            <p>Добавьте официантов, хостес и поваров: каждый войдёт под своим логином</p>
          </Empty>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="ad-table cards">
              <thead><tr><th>Логин</th><th>Роль</th><th>Права</th><th>Доступ</th><th /></tr></thead>
              <tbody>
                {staffList.map((user) => {
                  const roleDef = ROLES.find((r) => r.id === user.role) || {
                    label: user.role
                  };
                  const perms = (Array.isArray(user.permissions) ? user.permissions : []).filter((p) => p !== 'view_menu');
                  return (
                    <tr key={user.id}>
                      <td><b style={{ fontWeight: 500 }}>{user.username}</b></td>
                      <td style={{ color: 'var(--text-muted)' }}>{roleDef.label}</td>
                      <td className="wide">
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px', maxWidth: '520px' }}>
                          {perms.length === 0 ? (
                            <span style={{ color: 'var(--text-muted)', fontSize: '12px' }}>Нет прав</span>
                          ) : (
                            perms.map((p) => {
                              const pOpt = PERMISSION_OPTIONS.find((opt) => opt.key === p);
                              return (
                                <span key={p} className="ad-tag" title={pOpt?.desc || p}
                                >
                                  {pOpt ? pOpt.label : p}
                                </span>
                              );
                            })
                          )}
                        </div>
                      </td>
                      <td>
                        <span className={`ad-tag ${user.is_active !== false ? 'good' : 'bad'}`}>{user.is_active !== false ? 'Включён' : 'Отключён'}</span>
                      </td>
                      <td className="num">
                        <div style={{ display: 'inline-flex', gap: '8px' }}>
                          <button
                            type="button"
                            onClick={() => handleOpenEdit(user)}
                            className="ad-btn outline small"
                          >
                            <Edit2 size={13} />
                            <span>Изменить</span>
                          </button>
                          <button
                            type="button"
                            disabled={deletingId === user.id}
                            onClick={() => handleDelete(user)}
                            className="ad-btn danger small"
                          >
                            <Trash2 size={13} />
                            <span>{deletingId === user.id ? '...' : 'Удалить'}</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Modal Add / Edit Staff */}
      {isModalOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 1000,
            backgroundColor: 'rgba(0, 0, 0, 0.75)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '20px'
          }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setIsModalOpen(false);
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{ width: '100%', maxWidth: '560px', maxHeight: '90vh', overflowY: 'auto' }}
          >
            <Card style={{ padding: '24px 24px', position: 'relative' }}>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                style={{
                  position: 'absolute',
                  right: '20px',
                  top: '20px',
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--text-muted)',
                  cursor: 'pointer',
                  padding: '4px'
                }}
              >
                <X size={20} />
              </button>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                <h3 style={{ fontSize: '18px', color: 'var(--text-main)', margin: 0 }}>
                  {editingUser ? editingUser.username : 'Новый сотрудник'}
                </h3>
              </div>
              <p style={{ color: 'var(--text-muted)', fontSize: '13px', margin: '0 0 20px' }}>
                {editingUser
                  ? 'Роль, права и пароль'
                  : 'Логин, пароль и роль. Права подставятся сами, их можно изменить'}
              </p>

              <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {/* Username */}
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Логин
                  </label>
                  <input
                    type="text"
                    required
                    disabled={!!editingUser}
                    value={formData.username}
                    onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                    placeholder="Например: waiter_alex или hostess_anna"
                    className="ad-input"
                  />
                </div>

                {/* Password */}
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    {editingUser ? 'Новый пароль, если нужно сменить' : 'Пароль'}
                  </label>
                  <div style={{ position: 'relative' }}>
                    <input
                      type={showPassword ? 'text' : 'password'}
                      required={!editingUser}
                      value={formData.password}
                      onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                      placeholder={editingUser ? '' : 'Минимум 8 символов'}
                      className="ad-input" style={{ padding: '8px 40px 8px 12px' }}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      style={{
                        position: 'absolute',
                        right: '12px',
                        top: '50%',
                        transform: 'translateY(-50%)',
                        background: 'transparent',
                        border: 'none',
                        color: 'var(--text-muted)',
                        cursor: 'pointer'
                      }}
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </div>

                {/* Role Selector */}
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                    Роль
                  </label>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '8px' }}>
                    {ROLES.map((r) => {
                      const isSelected = formData.role === r.id;
                      return (
                        <button
                          key={r.id}
                          type="button"
                          onClick={() => handleRoleChange(r.id)}
                          style={{
                            padding: '8px',
                            borderRadius: '8px',
                            textAlign: 'left',
                            background: isSelected ? 'var(--accent-soft)' : 'var(--surface-1)',
                            border: `1px solid ${isSelected ? 'var(--accent-gold)' : 'var(--line)'}`,
                            color: isSelected ? 'var(--accent-gold)' : 'var(--text-main)',
                            cursor: 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            fontSize: '13px',
                            fontWeight: '500'
                          }}
                        >
                          <span>{r.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Granular Permissions Checkboxes */}
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                    Права
                  </label>
                  {formData.role === 'manager' ? (
                    <p style={{ fontSize: '13px', color: 'var(--text-muted)' }}>Управляющему доступно всё, кроме модулей и тарифа</p>
                  ) : (
                  <div>
                    {PERMISSION_OPTIONS.map((opt) => (
                      <div key={opt.key} className="ad-toggle">
                        <span>{opt.label}<small>{opt.desc}</small></span>
                        <Switch on={(formData.permissions || []).includes(opt.key)} onChange={() => togglePermission(opt.key)} label={opt.label} />
                      </div>
                    ))}
                  </div>
                  )}
                </div>

                {/* Status Toggle (if editing) */}
                {editingUser && (
                  <div className="ad-toggle">
                    <span>Может входить<small>Выключите, если человек уволился</small></span>
                    <Switch on={formData.is_active} onChange={(on) => setFormData({ ...formData, is_active: on })} label="Может входить" />
                  </div>
                )}

                {/* Action Buttons */}
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '8px' }}>
                  <Button variant="secondary" type="button" onClick={() => setIsModalOpen(false)}>
                    Отмена
                  </Button>
                  <Button variant="primary" type="submit" disabled={isSubmitting}>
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

