import React, { useState, useEffect } from 'react';
import { Bell, CreditCard, ShoppingBag, CheckCircle, X, ChevronRight } from 'lucide-react';
import { useUI } from '../../context/UIConfigContext';
import { menuService } from '../../services/menuService';

export const SmartServiceBar = ({
  restaurantSlug,
  tableNumber,
  tableSignature = '',
  guestSessionId = '',
  cartCount = 0,
  hidden = false,
  callTypesEnabled = ['waiter', 'bill', 'sommelier', 'hookah', 'admin'],
  availableTables = [],
  canDispatch: licensedDispatch = true,
  canOrder = true,
  onOpenCart,
  onSetTableNumber
}) => {
  const ui = useUI();
  const bar = ui?.service_bar || {};
  // Скрытая планка убирает вызовы, но не корзину: иначе набранный заказ нельзя открыть
  const canDispatch = licensedDispatch && bar.show_service_bar !== false;
  const kitchenPacing = ui?.kitchen_pacing || {};
  const isCooldownEnabled = kitchenPacing.enable_waiter_call_cooldown !== false;
  const cooldownDuration = Number(kitchenPacing.cooldown_seconds) || 45;

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [modalType, setModalType] = useState('WAITER'); // 'WAITER' | 'BILL'
  const [specialistType, setSpecialistType] = useState('waiter'); // 'waiter' | 'sommelier' | 'hookah' | 'admin'
  const [table, setTable] = useState(tableNumber || '');
  const [isEditingTable, setIsEditingTable] = useState(false);
  const [remainingCooldown, setRemainingCooldown] = useState(0);

  useEffect(() => {
    if (tableNumber) {
      setTable(tableNumber);
    }
  }, [tableNumber]);

  // Check and run active cooldown countdown
  useEffect(() => {
    if (!isCooldownEnabled || !table) {
      setRemainingCooldown(0);
      return;
    }

    const checkCooldown = () => {
      try {
        const stored = sessionStorage.getItem(`waiter_call_ts_${restaurantSlug}_${table.trim()}_${specialistType}`);
        if (!stored) {
          setRemainingCooldown(0);
          return;
        }
        const diff = Math.floor((Date.now() - Number(stored)) / 1000);
        const rem = Math.max(0, cooldownDuration - diff);
        setRemainingCooldown(rem);
      } catch (_) {
        setRemainingCooldown(0);
      }
    };

    checkCooldown();
    const timer = setInterval(checkCooldown, 1000);
    return () => clearInterval(timer);
  }, [table, restaurantSlug, isCooldownEnabled, cooldownDuration, specialistType]);

  const isTableFromQr = Boolean(table);
  const [billMethod, setBillMethod] = useState('card'); // 'card' | 'cash'
  const [npsRating, setNpsRating] = useState(null); // null — гость ещё не ставил оценку
  const [guestNote, setGuestNote] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [toastMessage, setToastMessage] = useState(null);

  const handleOpenAction = (type) => {
    setModalType(type);
    setIsModalOpen(true);
  };

  const handleSendServiceRequest = async () => {
    if (!table.trim()) {
      alert('Пожалуйста, укажите номер стола');
      return;
    }

    // Cooldown Anti-spam Protection (if enabled)
    if (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0) {
      setToastMessage(`⏳ Вызов уже отправлен, к вам идут (повторный вызов через ${remainingCooldown} сек)`);
      setTimeout(() => setToastMessage(null), 4000);
      setIsModalOpen(false);
      return;
    }

    setIsSubmitting(true);
    try {
      if (onSetTableNumber) onSetTableNumber(table.trim());

      let reqType = 'call_waiter';
      let comment = guestNote.trim() || 'Гость вызвал персонал к столу';

      if (modalType === 'BILL') {
        reqType = billMethod === 'card' ? 'request_bill_card' : 'request_bill_cash';
        const rated = bar.show_nps_rating !== false && npsRating !== null;
        const npsText = rated ? `Оценка визита: ${npsRating}/5 ⭐. ` : '';
        comment = `Запрос счёта: оплата ${billMethod === 'card' ? 'банковской картой' : 'наличными'}. ${npsText}${guestNote.trim()}`;
        
        // If guest gave low score (1-3), also add manager alert in comment
        if (rated && npsRating <= 3) {
          comment = `⚠️ ВНИМАНИЕ: Гость оценил визит на ${npsRating}/5 звёзд! Требуется внимание управляющего.\n` + comment;
        }
      } else {
        const staffButtons = Array.isArray(bar.staff_call_buttons)
          ? bar.staff_call_buttons
          : (bar.custom_call_buttons || []);

        const matchedBtn = staffButtons.find((b) => b.id === specialistType);

        if (matchedBtn) {
          reqType = specialistType === 'waiter' ? 'call_waiter'
            : specialistType === 'sommelier' ? 'call_sommelier'
            : specialistType === 'hookah' ? 'call_hookah'
            : specialistType === 'admin' ? 'call_admin'
            : `custom_${matchedBtn.id}`;
          const btnName = `${matchedBtn.icon ? matchedBtn.icon + ' ' : ''}${matchedBtn.label}`;
          comment = guestNote.trim() ? `${btnName}. ${guestNote.trim()}` : `Гость вызвал: ${btnName}`;
        } else if (specialistType === 'sommelier') {
          reqType = 'call_sommelier';
          comment = `🍷 Вызов сомелье для винной консультации. ${guestNote.trim()}`;
        } else if (specialistType === 'hookah') {
          reqType = 'call_hookah';
          comment = `💨 Вызов кальянного мастера. ${guestNote.trim()}`;
        } else if (specialistType === 'admin') {
          reqType = 'call_admin';
          comment = `👔 Вызов администратора / управляющего залом. ${guestNote.trim()}`;
        } else {
          reqType = 'call_waiter';
          comment = guestNote.trim() || 'Гость вызвал официанта к столу';
        }
      }

      await menuService.createServiceRequest(restaurantSlug, {
        table_number: table.trim(),
        table_token: tableSignature || undefined,
        guest_session_id: guestSessionId || undefined,
        request_type: reqType,
        guest_comment: comment,
        nps_score: (modalType === 'BILL' && bar.show_nps_rating !== false && npsRating !== null) ? npsRating : undefined
      });

      // Save cooldown timestamp for table
      if (modalType === 'WAITER' && isCooldownEnabled) {
        try {
          sessionStorage.setItem(`waiter_call_ts_${restaurantSlug}_${table.trim()}_${specialistType}`, Date.now().toString());
          setRemainingCooldown(cooldownDuration);
        } catch (_) {}
      }

      setIsModalOpen(false);
      let toast = `🛎️ Официант вызван к столу №${table.trim()}!`;
      if (modalType === 'BILL') {
        toast = `💳 Счёт (${billMethod === 'card' ? 'карта' : 'наличные'}) запрошен для стола №${table.trim()}!`;
      } else if (specialistType === 'sommelier') {
        toast = `🍷 Сомелье приглашён к столу №${table.trim()}!`;
      } else if (specialistType === 'hookah') {
        toast = `💨 Кальянный мастер приглашён к столу №${table.trim()}!`;
      } else if (specialistType === 'admin') {
        toast = `👔 Администратор приглашён к столу №${table.trim()}!`;
      }

      setToastMessage(toast);
      setTimeout(() => setToastMessage(null), 4500);
      setGuestNote('');
      setNpsRating(null);
    } catch (err) {
      alert('Ошибка отправки вызова: ' + err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  // Демонтаж из DOM: если ни одна кнопка не разрешена лицензией/конфигом и корзина пуста
  const hasAnyAction =
    (canDispatch && (bar.show_call_waiter_btn !== false || bar.show_request_bill_btn !== false)) ||
    (canOrder && bar.show_cart_btn !== false && cartCount > 0);

  if (!hasAnyAction) return null;

  return (
    <>
      {/* Toast Notification */}
      {toastMessage && (
        <div
          style={{
            position: 'fixed',
            top: 'calc(16px + env(safe-area-inset-top))',
            left: '16px',
            right: '16px',
            zIndex: 120,
            backgroundColor: 'rgba(18, 18, 24, 0.95)',
            border: '1px solid var(--accent-gold)',
            color: '#fff',
            borderRadius: '16px',
            padding: '12px 18px',
            boxShadow: '0 8px 30px rgba(0,0,0,0.8)',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            fontSize: '13px',
            fontWeight: '600',
            animation: 'fadeIn 0.3s ease'
          }}
        >
          <CheckCircle size={18} color="var(--accent-gold)" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Floating Service & Cart Bar */}
      <div
        style={{
          position: 'fixed',
          bottom: 'calc(14px + env(safe-area-inset-bottom))',
          left: '14px',
          right: '14px',
          zIndex: 40,
          display: 'flex',
          gap: '8px',
          pointerEvents: hidden ? 'none' : 'auto',
          transform: hidden ? 'translateY(160%)' : 'translateY(0)',
          opacity: hidden ? 0 : 1,
          transition: 'all 0.35s cubic-bezier(0.16, 1, 0.3, 1)'
        }}
      >
        {/* Call Waiter button */}
        {canDispatch && bar.show_call_waiter_btn !== false && (
          <button
            onClick={() => handleOpenAction('WAITER')}
            style={{
              flex: cartCount > 0 ? '0 0 auto' : '1',
              backgroundColor: 'rgba(15, 15, 20, 0.85)',
              border: '1px solid rgba(212, 175, 55, 0.35)',
              borderRadius: '14px',
              padding: '10px 14px',
              color: '#fff',
              fontSize: '12px',
              fontWeight: '600',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              backdropFilter: 'blur(10px)',
              WebkitBackdropFilter: 'blur(10px)',
              boxShadow: '0 8px 24px rgba(0,0,0,0.6)'
            }}
          >
            <Bell size={15} color={isCooldownEnabled && remainingCooldown > 0 ? '#10b981' : 'var(--accent-gold)'} />
            <span>
              {isCooldownEnabled && remainingCooldown > 0
                ? `В пути (${remainingCooldown}с)`
                : cartCount > 0
                ? 'Официант'
                : 'Позвать официанта'}
            </span>
          </button>
        )}

        {/* Request Bill button */}
        {canDispatch && bar.show_request_bill_btn !== false && (
          <button
            onClick={() => handleOpenAction('BILL')}
            style={{
              flex: cartCount > 0 ? '0 0 auto' : '1',
              backgroundColor: 'rgba(15, 15, 20, 0.85)',
              border: '1px solid rgba(212, 175, 55, 0.35)',
              borderRadius: '14px',
              padding: '10px 14px',
              color: '#fff',
              fontSize: '12px',
              fontWeight: '600',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              backdropFilter: 'blur(10px)',
              WebkitBackdropFilter: 'blur(10px)',
              boxShadow: '0 8px 24px rgba(0,0,0,0.6)'
            }}
          >
            <CreditCard size={15} color="var(--accent-gold)" />
            <span>Счёт</span>
          </button>
        )}

        {/* Floating Cart Button (shows if items in cart) */}
        {canOrder && bar.show_cart_btn !== false && cartCount > 0 && (
          <button
            onClick={onOpenCart}
            style={{
              flex: 1,
              background: 'var(--accent-gold-gradient)',
              border: 'none',
              borderRadius: '14px',
              padding: '10px 14px',
              color: '#09090b',
              fontSize: '13px',
              fontWeight: '700',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              boxShadow: '0 8px 24px rgba(212, 175, 55, 0.4)'
            }}
          >
            <ShoppingBag size={16} strokeWidth={2.5} />
            <span>Заказ ({cartCount})</span>
          </button>
        )}
      </div>

      {/* Service Action Modal */}
      {isModalOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 110,
            backgroundColor: 'rgba(0, 0, 0, 0.82)',
            backdropFilter: 'blur(12px)',
            WebkitBackdropFilter: 'blur(12px)',
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'center'
          }}
          onClick={() => setIsModalOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: '100%',
              maxWidth: '520px',
              backgroundColor: '#121217',
              borderTopLeftRadius: '24px',
              borderTopRightRadius: '24px',
              border: '1px solid rgba(212, 175, 55, 0.3)',
              padding: '24px 20px',
              display: 'flex',
              flexDirection: 'column',
              gap: '16px',
              pointerEvents: isSubmitting ? 'none' : 'auto',
              opacity: isSubmitting ? 0.6 : 1,
              transition: 'opacity 0.2s ease'
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                {modalType === 'WAITER' ? (
                  <Bell size={20} color="var(--accent-gold)" />
                ) : (
                  <CreditCard size={20} color="var(--accent-gold)" />
                )}
                <h3 style={{ fontFamily: 'var(--font-serif)', fontSize: '22px', color: '#fff', margin: 0 }}>
                  {modalType === 'WAITER' ? 'Вызов официанта' : 'Запрос счёта'}
                </h3>
              </div>
              <button
                onClick={() => setIsModalOpen(false)}
                style={{
                  background: 'rgba(255, 255, 255, 0.08)',
                  border: 'none',
                  borderRadius: '50%',
                  width: '32px',
                  height: '32px',
                  color: '#fff',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center'
                }}
              >
                <X size={18} />
              </button>
            </div>

            {/* Table Number with QR Lock */}
            {isTableFromQr && !isEditingTable ? (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  backgroundColor: 'rgba(212, 175, 55, 0.08)',
                  borderRadius: '12px',
                  padding: '10px 14px',
                  border: '1px solid rgba(212, 175, 55, 0.25)'
                }}
              >
                <span style={{ fontSize: '13px', color: '#fff' }}>
                  Стол: <strong style={{ color: 'var(--accent-gold)', fontSize: '15px' }}>№{table}</strong>
                  <span style={{ fontSize: '11px', color: 'rgba(255,255,255,0.5)', marginLeft: '6px' }}>(зафиксирован по QR)</span>
                </span>
                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm('Вы действительно пересели за другой стол? Пожалуйста, меняйте номер только если сменили место.')) {
                      setIsEditingTable(true);
                    }
                  }}
                  style={{
                    background: 'rgba(255, 255, 255, 0.08)',
                    border: '1px solid rgba(255, 255, 255, 0.15)',
                    borderRadius: '8px',
                    padding: '4px 10px',
                    color: 'var(--text-muted)',
                    fontSize: '11px',
                    cursor: 'pointer'
                  }}
                >
                  Изменить
                </button>
              </div>
            ) : (
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Номер вашего стола *
                </label>
                <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                  <input
                    type="text"
                    placeholder="Например: 12 или VIP-2"
                    value={table}
                    onChange={(e) => setTable(e.target.value)}
                    style={{
                      flex: 1,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      border: '1px solid rgba(212, 175, 55, 0.3)',
                      borderRadius: '12px',
                      padding: '12px 14px',
                      color: '#fff',
                      fontSize: '15px',
                      fontWeight: '700',
                      outline: 'none'
                    }}
                  />
                  {isEditingTable && (
                    <button
                      type="button"
                      onClick={() => setIsEditingTable(false)}
                      style={{
                        background: 'rgba(212, 175, 55, 0.15)',
                        border: '1px solid var(--accent-gold)',
                        borderRadius: '10px',
                        padding: '0 12px',
                        color: 'var(--accent-gold)',
                        fontSize: '12px',
                        fontWeight: '600',
                        cursor: 'pointer'
                      }}
                    >
                      Готово
                    </button>
                  )}
                </div>
                {/* Quick table pick buttons */}
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                  {(availableTables && availableTables.length > 0
                    ? availableTables
                    : ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '12', '15', 'VIP-1', 'VIP-2']
                  ).map((num) => (
                    <button
                      key={num}
                      type="button"
                      onClick={() => {
                        setTable(num);
                        if (isEditingTable) setIsEditingTable(false);
                      }}
                      style={{
                        background: table === num ? 'var(--accent-gold)' : 'rgba(255, 255, 255, 0.06)',
                        color: table === num ? '#000' : 'var(--text-muted)',
                        border: '1px solid rgba(255, 255, 255, 0.1)',
                        borderRadius: '8px',
                        padding: '4px 10px',
                        fontSize: '12px',
                        fontWeight: '700',
                        cursor: 'pointer'
                      }}
                    >
                      {num}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* If WAITER, choose specialist: Waiter, Sommelier, Hookah Master, Admin */}
            {modalType === 'WAITER' && (
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  Кого пригласить к столу?
                </label>
                {(() => {
                  let allButtons = [];

                  if (Array.isArray(bar.staff_call_buttons)) {
                    allButtons = bar.staff_call_buttons.filter((b) => b && b.enabled !== false && b.label);
                  } else {
                    const BUILTIN_SPECIALISTS = [
                      { id: 'waiter', label: 'Официант', icon: '🛎️', enabled: bar.allow_call_waiter !== false },
                      { id: 'sommelier', label: 'Сомелье', icon: '🍷', enabled: bar.allow_call_sommelier !== false },
                      { id: 'hookah', label: 'Кальянщик', icon: '💨', enabled: bar.allow_call_hookah !== false },
                      { id: 'admin', label: 'Управляющий', icon: '👔', enabled: bar.allow_call_admin !== false }
                    ];

                    const displaySpecialists = BUILTIN_SPECIALISTS.filter((s) => s.enabled);
                    const customButtons = Array.isArray(bar.custom_call_buttons)
                      ? bar.custom_call_buttons
                          .filter((b) => b && b.enabled !== false && b.label)
                          .map((b) => ({
                            id: b.id,
                            label: b.label,
                            icon: b.icon || '🛎️'
                          }))
                      : [];

                    allButtons = [...displaySpecialists, ...customButtons];
                  }

                  if (allButtons.length === 0) {
                    return null;
                  }

                  return (
                    <div style={{ display: 'grid', gridTemplateColumns: `repeat(${Math.min(Math.max(allButtons.length, 1), 4)}, 1fr)`, gap: '8px' }}>
                      {allButtons.map((s) => {
                        const isSelected = specialistType === s.id;
                        return (
                          <button
                            key={s.id}
                            type="button"
                            onClick={() => setSpecialistType(s.id)}
                            style={{
                              padding: '10px 6px',
                              borderRadius: '12px',
                              backgroundColor: isSelected ? 'rgba(212, 175, 55, 0.16)' : 'rgba(255, 255, 255, 0.04)',
                              border: isSelected ? '1px solid var(--accent-gold)' : '1px solid rgba(255, 255, 255, 0.1)',
                              color: isSelected ? 'var(--accent-gold)' : '#fff',
                              fontWeight: '600',
                              fontSize: '12px',
                              cursor: 'pointer',
                              display: 'flex',
                              flexDirection: 'column',
                              alignItems: 'center',
                              gap: '4px',
                              transition: 'all 0.15s ease'
                            }}
                          >
                            <span style={{ fontSize: '20px' }}>{s.icon}</span>
                            <span>{s.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  );
                })()}
              </div>
            )}

            {/* If BILL, choose payment method & NPS Feedback */}
            {modalType === 'BILL' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '8px' }}>
                    Способ оплаты
                  </label>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                    <button
                      type="button"
                      onClick={() => setBillMethod('card')}
                      style={{
                        padding: '12px',
                        borderRadius: '12px',
                        backgroundColor: billMethod === 'card' ? 'rgba(212, 175, 55, 0.15)' : 'rgba(255, 255, 255, 0.04)',
                        border: billMethod === 'card' ? '1px solid var(--accent-gold)' : '1px solid rgba(255, 255, 255, 0.1)',
                        color: billMethod === 'card' ? 'var(--accent-gold)' : '#fff',
                        fontWeight: '600',
                        fontSize: '13px',
                        cursor: 'pointer'
                      }}
                    >
                      💳 Банковская карта
                    </button>
                    <button
                      type="button"
                      onClick={() => setBillMethod('cash')}
                      style={{
                        padding: '12px',
                        borderRadius: '12px',
                        backgroundColor: billMethod === 'cash' ? 'rgba(212, 175, 55, 0.15)' : 'rgba(255, 255, 255, 0.04)',
                        border: billMethod === 'cash' ? '1px solid var(--accent-gold)' : '1px solid rgba(255, 255, 255, 0.1)',
                        color: billMethod === 'cash' ? 'var(--accent-gold)' : '#fff',
                        fontWeight: '600',
                        fontSize: '13px',
                        cursor: 'pointer'
                      }}
                    >
                      💵 Наличные
                    </button>
                  </div>
                </div>

                {/* 1-Tap NPS Rating */}
                {bar.show_nps_rating !== false && (
                  <div style={{ backgroundColor: 'rgba(255, 255, 255, 0.03)', borderRadius: '14px', padding: '12px 14px', border: '1px solid rgba(212, 175, 55, 0.15)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                      <span style={{ fontSize: '12px', color: 'var(--text-muted)', fontWeight: '600' }}>
                        Оцените ваш визит сегодня:
                      </span>
                      <span style={{ fontSize: '11px', color: npsRating === null || npsRating >= 4 ? 'var(--accent-gold)' : '#f87171', fontWeight: '700' }}>
                        {npsRating === null ? 'Нажмите на звезду' : npsRating === 5 ? 'Превосходно! ✨' : npsRating === 4 ? 'Хорошо 👍' : 'Есть замечания ⚠️'}
                      </span>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '6px' }}>
                      {[1, 2, 3, 4, 5].map((star) => (
                        <button
                          key={star}
                          type="button"
                          onClick={() => setNpsRating(star)}
                          style={{
                            flex: 1,
                            padding: '8px 0',
                            borderRadius: '10px',
                            border: star <= npsRating ? '1px solid var(--accent-gold)' : '1px solid rgba(255,255,255,0.08)',
                            backgroundColor: star <= npsRating ? 'rgba(212, 175, 55, 0.2)' : 'rgba(255,255,255,0.02)',
                            color: star <= npsRating ? 'var(--accent-gold)' : 'rgba(255,255,255,0.3)',
                            fontSize: '18px',
                            cursor: 'pointer',
                            transition: 'all 0.15s ease'
                          }}
                        >
                          ★
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Optional note / quick requests */}
            {(bar.show_quick_requests !== false || bar.show_comment_input !== false) && (
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                  <label style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                    {modalType === 'WAITER' ? 'Быстрые просьбы к официанту:' : 'Комментарий к счёту:'}
                  </label>
                </div>

                {bar.show_quick_requests !== false && modalType === 'WAITER' && (
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '8px' }}>
                    {(bar.quick_requests_list || [
                      '🧊 Лёд и вода',
                      '🥢 Приборы и салфетки',
                      '🍋 Лимон к чаю',
                      '🧂 Соль / перец',
                      '🥫 Дополнительный соус'
                    ]).map((req) => {
                      const isSelected = guestNote.includes(req);
                      return (
                        <button
                          key={req}
                          type="button"
                          onClick={() => {
                            if (isSelected) {
                              setGuestNote((prev) => prev.replace(req, '').replace(/,\s*,/g, ',').replace(/^,\s*|,\s*$/g, '').trim());
                            } else {
                              setGuestNote((prev) => prev ? `${prev}, ${req}` : req);
                            }
                          }}
                          style={{
                            background: isSelected ? 'rgba(212, 175, 55, 0.22)' : 'rgba(255, 255, 255, 0.05)',
                            border: isSelected ? '1px solid var(--accent-gold)' : '1px solid rgba(255, 255, 255, 0.1)',
                            color: isSelected ? 'var(--accent-gold)' : 'var(--text-muted)',
                            borderRadius: '14px',
                            padding: '4px 10px',
                            fontSize: '11px',
                            fontWeight: '600',
                            cursor: 'pointer'
                          }}
                        >
                          {isSelected ? `✓ ${req}` : `+ ${req}`}
                        </button>
                      );
                    })}
                  </div>
                )}

                {bar.show_comment_input !== false && (
                  <input
                    type="text"
                    placeholder={modalType === 'WAITER' ? 'Своя просьба / принести бокалы...' : 'Нужен раздельный чек / по безналу...'}
                    value={guestNote}
                    onChange={(e) => setGuestNote(e.target.value)}
                    style={{
                      width: '100%',
                      backgroundColor: 'rgba(255, 255, 255, 0.04)',
                      border: '1px solid rgba(255, 255, 255, 0.1)',
                      borderRadius: '12px',
                      padding: '10px 14px',
                      color: '#fff',
                      fontSize: '13px',
                      outline: 'none'
                    }}
                  />
                )}
              </div>
            )}

            {/* Cooldown Anti-Spam Banner */}
            {modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0 && (
              <div
                style={{
                  backgroundColor: 'rgba(212, 175, 55, 0.12)',
                  border: '1px solid rgba(212, 175, 55, 0.4)',
                  borderRadius: '12px',
                  padding: '12px 14px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  fontSize: '13px',
                  color: '#fff',
                  lineHeight: '1.4'
                }}
              >
                <span style={{ fontSize: '18px' }}>⏳</span>
                <div>
                  <div style={{ color: 'var(--accent-gold)', fontWeight: '700' }}>
                    Официант уже уведомлен и идет к вам
                  </div>
                  <div style={{ fontSize: '12px', color: 'rgba(255,255,255,0.7)', marginTop: '2px' }}>
                    Повторный вызов будет доступен через <b>{remainingCooldown} сек</b>.
                  </div>
                </div>
              </div>
            )}

            {/* Submit button */}
            {(() => {
              const staffButtons = Array.isArray(bar.staff_call_buttons)
                ? bar.staff_call_buttons
                : (bar.custom_call_buttons || []);
              const matchedBtn = staffButtons.find((b) => b.id === specialistType);
              const matchedLabel = matchedBtn ? `${matchedBtn.icon ? matchedBtn.icon + ' ' : ''}Вызвать: ${matchedBtn.label}` : null;

              const actionButtonText = isSubmitting
                ? 'Отправка...'
                : (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0)
                ? `⏳ Вызов уже отправлен (${remainingCooldown}с)`
                : modalType === 'BILL'
                ? 'Запросить счёт'
                : matchedLabel
                ? matchedLabel
                : specialistType === 'sommelier'
                ? '🍷 Пригласить сомелье'
                : specialistType === 'hookah'
                ? '💨 Пригласить кальянщика'
                : specialistType === 'admin'
                ? '👔 Пригласить управляющего'
                : '🛎️ Позвать официанта';

              return (
                <button
                  onClick={handleSendServiceRequest}
                  disabled={isSubmitting || (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0)}
                  style={{
                    width: '100%',
                    background: (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0)
                      ? 'rgba(255, 255, 255, 0.1)'
                      : 'var(--accent-gold-gradient)',
                    border: 'none',
                    borderRadius: '14px',
                    padding: '14px',
                    color: (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0) ? '#888' : '#09090b',
                    fontWeight: '700',
                    fontSize: '15px',
                    cursor: (modalType === 'WAITER' && isCooldownEnabled && remainingCooldown > 0) ? 'not-allowed' : 'pointer',
                    marginTop: '4px'
                  }}
                >
                  {actionButtonText}
                </button>
              );
            })()}
          </div>
        </div>
      )}
    </>
  );
};
