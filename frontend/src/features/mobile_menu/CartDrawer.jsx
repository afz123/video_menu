import React, { useEffect, useRef, useState } from 'react';
import { GlassCard } from '../../components/ui/GlassCard';
import { useLanguage } from '../../context/LanguageContext';
import { useUI } from '../../context/UIConfigContext';
import { useModules, MODULES } from '../../context/ModuleContext';
import { menuService } from '../../services/menuService';
import { createSendKey } from '../../services/sendKey';
import { OrderStatusTracker } from './OrderStatusTracker';
import { X, Plus, Minus, Send, CheckCircle2, Users, Heart } from 'lucide-react';
import { DeliveryCheckout, DeliveryStatus, DeliverySwitch, useDelivery } from './DeliveryCheckout';
import { SmartBillSplitModal } from './SmartBillSplitModal';
import { TableField } from './TableField';
import { TableBill } from './TableBill';
import { TableCartOthers, othersTotal } from './TableCart';
import { orderLine } from './tableCart';
import { VisitRating } from './VisitRating';
import { tableMode, tokenForTable } from './menuRules';

const COURSES_OPTIONS = [
  { id: 'Курс 1 (Закуски)', label: '🥗 Курс 1' },
  { id: 'Курс 2 (Горячее)', label: '🥩 Курс 2' },
  { id: 'Курс 3 (Десерт)', label: '🍰 Курс 3' },
  { id: 'По готовности кухни', label: '⚡ По готовности' }
];

/** Скидка, сбор и чаевые счёта уже внутри цены каждого блюда: доли гостей сойдутся с итогом. */
const billAsCart = (bill) => {
  const factor = Number(bill.subtotal) ? Number(bill.total) / Number(bill.subtotal) : 1;
  return bill.items.map((i) => ({ dish: { name: i.name }, quantity: i.quantity, totalPrice: Number(i.unit_price) * factor, chosenOptions: i.options.map((name) => ({ name })) }));
};

export const CartDrawer = ({
  cartItems = [],
  tableNumber = '',
  tableSignature = '',
  guestSessionId = '',
  restaurantSlug = '',
  currency = 'TJS',
  serviceChargePercent = 10,
  onClose,
  onUpdateQty,
  onUpdateItemCourse,
  onClearCart,
  onSetTableNumber,
  availableTables = [],
  bill = null,
  hasOrder = false,
  tableOthers = []
}) => {
  const { t, say } = useLanguage();
  const { hasModule } = useModules();
  const canFinance = hasModule(MODULES.GUEST_FINANCE);

  const ui = useUI();
  const cartUI = ui?.cart || {};
  const coursesEnabled = ui?.kitchen_pacing?.enable_courses_system !== false;
  const [table, setTable] = useState(tableNumber || '');
  const needsScan = tableMode({ tableNumber, signature: tableSignature, tableCheck: ui?.service_bar?.table_check }) === 'scan';
  const [error, setError] = useState(null);
  // Гость с подписанным QR уже сидит за столом, доставка ему не нужна
  const canDeliver = hasModule(MODULES.DELIVERY) && hasModule(MODULES.POS) && cartUI.show_delivery_btn !== false
    && !cartUI.wishlist_only_mode && !tableSignature;
  const delivery = useDelivery(restaurantSlug, canDeliver);
  const [orderKind, setOrderKind] = useState('HALL'); // HALL | DELIVERY | PICKUP
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [orderSentSuccess, setOrderSentSuccess] = useState(false);
  const [sentAsRepeat, setSentAsRepeat] = useState(false);
  const [showWaiterScreen, setShowWaiterScreen] = useState(false);

  const [splitCount, setSplitCount] = useState(1);
  const [tipPercent, setTipPercent] = useState(0); // чаевые добровольные: гость выбирает сам
  const [splitSource, setSplitSource] = useState(null); // cart — набранные блюда, bill — счёт стола
  const [, forceUpdate] = useState(0);
  const [wholeTable, setWholeTable] = useState(false);

  useEffect(() => {
    if (tableNumber) {
      setTable(tableNumber);
    }
  }, [tableNumber]);

  const isRepeatOrder = typeof window !== 'undefined' && Boolean(sessionStorage.getItem('guest_ordered_' + (restaurantSlug || 'menu')));
  const activeCurrency = currency || cartItems[0]?.dish?.currency || 'TJS';

  const ownSubtotal = cartItems.reduce((acc, item) => {
    return acc + (Number(item.totalPrice) || 0) * (item.quantity || 1);
  }, 0);
  // За весь стол заказывают только по подписи этого стола: с другим номером сервер откажет
  const canSendWhole = tableOthers.length > 0 && orderKind === 'HALL' && !cartUI.wishlist_only_mode && cartUI.allow_self_ordering !== false
    && Boolean(tokenForTable(table, tableNumber, tableSignature));
  const whole = canSendWhole && wholeTable;
  const subtotal = ownSubtotal + (whole ? othersTotal(tableOthers) : 0);

  const serviceCharge = (canFinance && cartUI.show_service_charge !== false) ? subtotal * (Number(serviceChargePercent) / 100) : 0;
  const tipAmount = (canFinance && cartUI.show_tip_tiers !== false && tipPercent > 0) ? (subtotal * tipPercent / 100) : 0;
  const grandTotal = subtotal + serviceCharge + tipAmount;
  const splitAmount = grandTotal / Math.max(1, splitCount);

  const handleCycleCourse = (idx) => {
    const current = cartItems[idx]?.course || 'По готовности кухни';
    const currentIdx = COURSES_OPTIONS.findIndex((c) => c.id === current);
    const nextIdx = (currentIdx + 1) % COURSES_OPTIONS.length;
    if (onUpdateItemCourse) {
      onUpdateItemCourse(idx, COURSES_OPTIONS[nextIdx].id);
    } else {
      cartItems[idx].course = COURSES_OPTIONS[nextIdx].id;
      forceUpdate((n) => n + 1);
    }
  };

  const sendKey = useRef(null);
  if (!sendKey.current) sendKey.current = createSendKey();

  const handleSendOrder = async () => {
    if (!table.trim()) {
      setError(say('Укажите номер стола'));
      return;
    }

    setError(null);
    setIsSubmitting(true);
    try {
      if (onSetTableNumber) onSetTableNumber(table.trim());

      const orderComment = isRepeatOrder
        ? `🔁 ДОЗАКАЗ блюд к столу №${table.trim()}`
        : 'Заказ блюд через интерактивное мобильное меню';
      // Разделение видит официант: иначе гостям пришлось бы объяснять его ещё раз
      const splitComment = canFinance && cartUI.show_split_bill !== false && splitCount > 1
        ? `. Разделить счёт на ${splitCount} чел.`
        : '';

      const order = {
        table_number: table.trim(),
        table_token: tokenForTable(table, tableNumber, tableSignature),
        guest_session_id: guestSessionId || undefined,
        request_type: isRepeatOrder ? 'repeat_order' : 'order',
        guest_comment: orderComment + splitComment,
        tip_percent: (canFinance && cartUI.show_tip_tiers !== false) ? tipPercent : undefined,
        // Сосед мог изменить свой выбор за секунду до отправки: чаевые со всего стола считает сервер по проценту
        tip_amount: (canFinance && cartUI.show_tip_tiers !== false && !whole) ? tipAmount : undefined,
        whole_table: whole || undefined,
        cart_items: cartItems.map((item) => ({
          ...orderLine(item, t(item.dish.name)),
          id: item.dish.id,
          currency: item.dish.currency || activeCurrency
        }))
      };
      await menuService.createServiceRequest(restaurantSlug, { ...order, client_key: sendKey.current.of(order) });
      sendKey.current.reset();

      if (typeof window !== 'undefined') {
        sessionStorage.setItem('guest_ordered_' + (restaurantSlug || 'menu'), 'true');
      }

      setSentAsRepeat(isRepeatOrder);
      setOrderSentSuccess(true);
      onClearCart();
    } catch (err) {
      setError(say('Заказ не отправлен: {n}', { n: err.message }));
    } finally {
      setIsSubmitting(false);
    }
  };

  if (showWaiterScreen && cartUI.show_waiter_screen_btn !== false) {
    return (
      <div
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 110,
          backgroundColor: '#09090b',
          padding: '24px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          color: '#fff'
        }}
      >
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <span style={{ fontSize: '13px', color: 'var(--accent-gold)', textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: '700' }}>
              {say('Стол №{n}', { n: table || '—' })}
            </span>
            <button
              onClick={() => setShowWaiterScreen(false)}
              style={{
                background: 'rgba(255, 255, 255, 0.1)',
                border: 'none',
                borderRadius: '50%',
                width: '36px',
                height: '36px',
                color: '#fff',
                cursor: 'pointer'
              }}
            >
              <X size={20} />
            </button>
          </div>

          <h2 style={{ fontFamily: 'var(--font-serif)', fontSize: '28px', color: '#fff', marginBottom: '20px' }}>
            {say('Выбранные блюда')}
          </h2>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', maxHeight: '55vh', overflowY: 'auto' }}>
            {cartItems.map((item, idx) => (
              <div
                key={idx}
                style={{
                  backgroundColor: 'rgba(255, 255, 255, 0.05)',
                  border: '1px solid rgba(255, 255, 255, 0.1)',
                  borderRadius: '14px',
                  padding: '14px 16px'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '18px', fontWeight: '700' }}>
                  <span>{item.quantity}x {t(item.dish.name)}</span>
                  <span style={{ color: 'var(--accent-gold)' }}>{(item.totalPrice * item.quantity).toFixed(0)} {activeCurrency}</span>
                </div>
                {coursesEnabled && item.course && (
                  <div style={{ display: 'inline-block', marginTop: '6px', backgroundColor: 'rgba(212, 175, 55, 0.15)', border: '1px solid var(--accent-gold)', borderRadius: '6px', padding: '2px 8px', fontSize: '11px', color: 'var(--accent-gold)', fontWeight: '600' }}>
                    {say(item.course)}
                  </div>
                )}
                {item.chosenOptions?.length > 0 && (
                  <div style={{ fontSize: '13px', color: 'rgba(255, 255, 255, 0.75)', marginTop: '4px' }}>
                    {item.chosenOptions.map((o) => o.name).join(' • ')}
                  </div>
                )}
                {item.comment && (
                  <div style={{ fontSize: '12px', color: '#94a3b8', fontStyle: 'italic', marginTop: '4px' }}>
                    «{item.comment}»
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        <div style={{ borderTop: '1px solid rgba(255, 255, 255, 0.15)', paddingTop: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '14px', color: 'var(--text-muted)' }}>
            <span>{say('Блюда')}</span>
            <span>{subtotal.toFixed(0)} {activeCurrency}</span>
          </div>
          {cartUI.show_service_charge !== false && serviceCharge > 0 && (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px', color: 'rgba(212, 175, 55, 0.9)' }}>
              <span>{say('Обслуживание {n}%', { n: serviceChargePercent })}</span>
              <span>+{serviceCharge.toFixed(1)} {activeCurrency}</span>
            </div>
          )}
          {cartUI.show_tip_tiers !== false && tipAmount > 0 && (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px', color: '#4ade80' }}>
              <span>{say('Чаевые {n}%', { n: tipPercent })}</span>
              <span>+{tipAmount.toFixed(1)} {activeCurrency}</span>
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '4px 0 12px', borderTop: '1px dashed rgba(255,255,255,0.1)', paddingTop: '8px' }}>
            <span style={{ fontSize: '16px', fontWeight: '700', color: '#fff' }}>{say('Итого')}</span>
            <span style={{ fontSize: '28px', fontWeight: '800', color: 'var(--accent-gold)' }}>
              {grandTotal.toFixed(1)} {activeCurrency}
            </span>
          </div>
          <button
            onClick={() => setShowWaiterScreen(false)}
            style={{
              width: '100%',
              backgroundColor: 'var(--accent-gold)',
              border: 'none',
              borderRadius: '14px',
              padding: '16px',
              color: '#09090b',
              fontWeight: '700',
              fontSize: '16px',
              cursor: 'pointer'
            }}
          >
            {say('Закрыть')}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        backgroundColor: 'rgba(0, 0, 0, 0.75)',
        backdropFilter: 'blur(10px)',
        WebkitBackdropFilter: 'blur(10px)',
        display: 'flex',
        alignItems: 'flex-end',
        justifyContent: 'center'
      }}
      onClick={onClose}
    >
      <div
        style={{
          width: '100%',
          maxWidth: '520px',
          backgroundColor: '#0c0c10',
          borderTopLeftRadius: '24px',
          borderTopRightRadius: '24px',
          borderTop: '1px solid var(--glass-border)',
          borderLeft: '1px solid rgba(255, 255, 255, 0.08)',
          borderRight: '1px solid rgba(255, 255, 255, 0.08)',
          padding: '20px 20px calc(24px + env(safe-area-inset-bottom))',
          boxShadow: '0 -10px 40px rgba(0, 0, 0, 0.9)',
          animation: 'slideUp 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
          maxHeight: '92vh',
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column'
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <h2 style={{ fontFamily: 'var(--font-serif)', fontSize: '24px', color: '#fff', margin: 0 }}>
              {say('Ваш заказ')}
            </h2>
            {isRepeatOrder && cartItems.length > 0 && (
              <span
                style={{
                  background: 'rgba(212, 175, 55, 0.2)',
                  color: 'var(--accent-gold)',
                  border: '1px solid var(--accent-gold)',
                  borderRadius: '6px',
                  padding: '2px 6px',
                  fontSize: '10px',
                  fontWeight: '700',
                  letterSpacing: '0.04em'
                }}
              >
                {say('Дозаказ')}
              </span>
            )}
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'rgba(255, 255, 255, 0.06)',
              border: 'none',
              borderRadius: '50%',
              width: '32px',
              height: '32px',
              color: 'var(--text-muted)',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center'
            }}
          >
            <X size={18} />
          </button>
        </div>

        {orderSentSuccess ? (
          <div style={{ textAlign: 'center', padding: '36px 16px' }}>
            <div
              style={{
                width: '64px',
                height: '64px',
                borderRadius: '50%',
                background: 'rgba(212, 175, 55, 0.15)',
                border: '1px solid var(--accent-gold)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 16px auto',
                color: 'var(--accent-gold)'
              }}
            >
              <CheckCircle2 size={36} />
            </div>
            <h3 style={{ fontSize: '20px', color: '#fff', marginBottom: '8px' }}>
              {say(sentAsRepeat ? 'Дозаказ отправлен' : 'Заказ отправлен')}
            </h3>
            <p style={{ fontSize: '13px', color: 'var(--text-muted)', lineHeight: '1.5', marginBottom: '20px' }}>
              {say('Стол №{n}. Состояние заказа видно здесь и по кнопке «Мой заказ».', { n: table })}
            </p>

            {cartUI.show_live_status_tracker !== false && (
              <OrderStatusTracker restaurantSlug={restaurantSlug} guestSessionId={guestSessionId} />
            )}
            <button
              onClick={onClose}
              style={{
                background: 'var(--accent-gold-gradient)',
                border: 'none',
                borderRadius: '12px',
                padding: '12px 28px',
                color: '#000',
                fontWeight: '700',
                fontSize: '14px',
                cursor: 'pointer'
              }}
            >
              {say('Вернуться в меню')}
            </button>
          </div>
        ) : cartItems.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '40px 16px', color: 'var(--text-muted)' }}>
            {canDeliver && delivery.token && <DeliveryStatus token={delivery.token} currency={activeCurrency} onClear={() => delivery.setToken(null)} />}
            <p style={{ fontSize: '16px', color: '#fff', marginBottom: '6px' }}>{say(hasOrder ? 'Новых блюд нет' : 'В заказе пока пусто')}</p>
            <p style={{ fontSize: '13px' }}>{say('Листайте меню и нажимайте «В заказ»')}</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', marginTop: '20px' }}>
              <TableCartOthers others={tableOthers} currency={activeCurrency} />
              {hasOrder && cartUI.show_live_status_tracker !== false && <OrderStatusTracker restaurantSlug={restaurantSlug} guestSessionId={guestSessionId} />}
              <TableBill bill={bill} canSplit={cartUI.show_split_bill !== false}
                onSplitByDishes={cartUI.show_smart_item_split !== false ? () => setSplitSource('bill') : null} />
              {hasOrder && hasModule(MODULES.SERVICE_DISPATCH) && ui?.service_bar?.show_nps_rating !== false
                && <VisitRating restaurantSlug={restaurantSlug} guestSessionId={guestSessionId} />}
            </div>
          </div>
        ) : (
          <>
            {canDeliver && delivery.token && <DeliveryStatus token={delivery.token} currency={activeCurrency} onClear={() => delivery.setToken(null)} />}
            {canDeliver && delivery.kinds.length > 0 && <DeliverySwitch kinds={delivery.kinds} value={orderKind} onChange={setOrderKind} />}
            {orderKind === 'HALL' && <div style={{ marginBottom: '14px' }}><TableField tableNumber={tableNumber} signature={tableSignature} table={table} onChange={setTable} availableTables={availableTables} /></div>}

            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', maxHeight: '36vh', overflowY: 'auto', flexShrink: 0, marginBottom: '14px' }}>
              {cartItems.map((item, idx) => (
                <div
                  key={idx}
                  style={{
                    backgroundColor: 'rgba(255, 255, 255, 0.03)',
                    border: '1px solid rgba(255, 255, 255, 0.06)',
                    borderRadius: '12px',
                    padding: '12px 14px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '10px'
                  }}
                >
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: '14px', fontWeight: '600', color: '#fff' }}>
                      {t(item.dish.name)}
                    </div>
                    {coursesEnabled && orderKind === 'HALL' && !cartUI.wishlist_only_mode && (
                      <button
                        type="button"
                        onClick={() => handleCycleCourse(idx)}
                        title={say('Сменить порядок подачи')}
                        style={{
                          marginTop: '4px',
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '4px',
                          background: 'rgba(212, 175, 55, 0.12)',
                          border: '1px solid rgba(212, 175, 55, 0.3)',
                          borderRadius: '6px',
                          padding: '2px 8px',
                          color: 'var(--accent-gold)',
                          fontSize: '11px',
                          fontWeight: '600',
                          cursor: 'pointer'
                        }}
                      >
                        <span>{say(item.course || 'По готовности кухни')}</span>
                        <span style={{ fontSize: '9px', opacity: 0.7 }}>⇄</span>
                      </button>
                    )}
                    {item.chosenOptions?.length > 0 && (
                      <div style={{ fontSize: '11px', color: 'rgba(255, 255, 255, 0.6)', marginTop: '3px' }}>
                        {item.chosenOptions.map((o) => o.name).join(' • ')}
                      </div>
                    )}
                    <div style={{ fontSize: '13px', color: 'var(--accent-gold)', marginTop: '4px', fontWeight: '700' }}>
                      {item.totalPrice} {item.dish.currency}
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <button
                      onClick={() => onUpdateQty(idx, -1)}
                      style={{
                        width: '40px',
                        height: '40px',
                        borderRadius: '8px',
                        background: 'rgba(255,255,255,0.08)',
                        border: 'none',
                        color: '#fff',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center'
                      }}
                    >
                      <Minus size={14} />
                    </button>
                    <span style={{ fontSize: '14px', fontWeight: '700', color: '#fff', minWidth: '16px', textAlign: 'center' }}>
                      {item.quantity}
                    </span>
                    <button
                      onClick={() => onUpdateQty(idx, 1)}
                      style={{
                        width: '40px',
                        height: '40px',
                        borderRadius: '8px',
                        background: 'rgba(255,255,255,0.08)',
                        border: 'none',
                        color: '#fff',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center'
                      }}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {orderKind === 'HALL' && <TableCartOthers others={tableOthers} currency={activeCurrency} whole={whole} onWhole={canSendWhole ? setWholeTable : null} />}

            {orderKind === 'HALL' && canFinance && !cartUI.wishlist_only_mode && ((cartUI.show_split_bill !== false) || (cartUI.show_tip_tiers !== false)) && (
              <div style={{ backgroundColor: 'rgba(255, 255, 255, 0.02)', borderRadius: '12px', padding: '10px 12px', marginBottom: '12px', border: '1px solid rgba(255, 255, 255, 0.05)', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {cartUI.show_split_bill !== false && (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#fff' }}>
                        <Users size={14} color="var(--accent-gold)" />
                        <span>{say('Разделить на гостей')}</span>
                      </div>
                      <div style={{ display: 'flex', gap: '4px' }}>
                        {[1, 2, 3, 4, 5, 6].map((num) => (
                          <button
                            key={num}
                            type="button"
                            onClick={() => setSplitCount(num)}
                            style={{
                              background: splitCount === num ? 'var(--accent-gold-gradient)' : 'rgba(255, 255, 255, 0.06)',
                              color: splitCount === num ? '#09090b' : 'rgba(255, 255, 255, 0.8)',
                              border: 'none',
                              borderRadius: '6px',
                              width: '40px',
                              height: '40px',
                              fontSize: '14px',
                              fontWeight: '700',
                              cursor: 'pointer'
                            }}
                          >
                            {num}
                          </button>
                        ))}
                      </div>
                    </div>

                    {splitCount > 1 && (
                      <div style={{ fontSize: '11px', color: 'var(--accent-gold)', textAlign: 'right' }}>
                        {say('По {n} с каждого', { n: `${splitAmount.toFixed(2).replace(/\.00$/, '')} ${activeCurrency}` })}
                      </div>
                    )}

                    {cartUI.show_smart_item_split !== false && (
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '4px' }}>
                        <span style={{ fontSize: '11px', color: 'rgba(255, 255, 255, 0.6)' }}>{say('Кто что ел')}</span>
                        <button
                          type="button"
                          onClick={() => setSplitSource('cart')}
                          style={{
                            background: 'rgba(212, 175, 55, 0.15)',
                            border: '1px solid var(--accent-gold)',
                            color: 'var(--accent-gold)',
                            borderRadius: '8px',
                            padding: '4px 10px',
                            fontSize: '11px',
                            fontWeight: '700',
                            cursor: 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            gap: '5px'
                          }}
                        >
                          <span>{say('Разделить по блюдам')}</span>
                        </button>
                      </div>
                    )}
                  </>
                )}

                {cartUI.show_tip_tiers !== false && (
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: cartUI.show_split_bill !== false ? '4px' : '0', borderTop: cartUI.show_split_bill !== false ? '1px solid rgba(255, 255, 255, 0.05)' : 'none' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#fff' }}>
                      <Heart size={14} color="#f43f5e" />
                      <span>{say('Чаевые')}</span>
                    </div>
                    <div style={{ display: 'flex', gap: '4px' }}>
                      {[
                        { pct: 0, label: '0%' },
                        { pct: 10, label: '10%' },
                        { pct: 15, label: '15%' },
                        { pct: 20, label: '20%' }
                      ].map((tTier) => (
                        <button
                          key={tTier.pct}
                          type="button"
                          onClick={() => setTipPercent(tTier.pct)}
                          style={{
                            background: tipPercent === tTier.pct ? 'rgba(244, 63, 94, 0.25)' : 'rgba(255, 255, 255, 0.06)',
                            color: tipPercent === tTier.pct ? '#fda4af' : 'rgba(255, 255, 255, 0.8)',
                            border: tipPercent === tTier.pct ? '1px solid #f43f5e' : '1px solid rgba(255, 255, 255, 0.08)',
                            borderRadius: '6px',
                            minHeight: '40px',
                            padding: '3px 12px',
                            fontSize: '14px',
                            fontWeight: '600',
                            cursor: 'pointer'
                          }}
                        >
                          {tTier.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {orderKind !== 'HALL' ? (
              <DeliveryCheckout slug={restaurantSlug} kind={orderKind} config={delivery.config} cartItems={cartItems} currency={activeCurrency}
                onSent={(order) => { delivery.setToken(order.token); setOrderKind('HALL'); onClearCart(); }} />
            ) : (
            <div style={{ borderTop: '1px solid rgba(255, 255, 255, 0.1)', paddingTop: '12px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'var(--text-muted)' }}>
                <span>{say('Блюда')}</span>
                <span>{subtotal.toFixed(0)} {activeCurrency}</span>
              </div>
              {cartUI.show_service_charge !== false && serviceCharge > 0 && (
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'rgba(212, 175, 55, 0.9)' }}>
                  <span>{say('Обслуживание {n}%', { n: serviceChargePercent })}</span>
                  <span>+{serviceCharge.toFixed(1)} {activeCurrency}</span>
                </div>
              )}
              {cartUI.show_tip_tiers !== false && tipAmount > 0 && (
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: '#4ade80' }}>
                  <span>{say('Чаевые {n}%', { n: tipPercent })}</span>
                  <span>+{tipAmount.toFixed(1)} {activeCurrency}</span>
                </div>
              )}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '2px 0 6px' }}>
                <span style={{ fontSize: '14px', fontWeight: '600', color: '#fff' }}>
                  {say('Итого')}
                </span>
                <span style={{ fontSize: '24px', fontWeight: '800', color: 'var(--accent-gold)' }}>
                  {grandTotal.toFixed(1)} {activeCurrency}
                </span>
              </div>

              {error && <p className="gs-note bad" role="alert">{error}</p>}
              {/* Режим витрины / черновика: если включен wishlist_only_mode, скрываем отправку и финансовые обязательства */}
              {!cartUI.wishlist_only_mode && (cartUI.show_waiter_screen_btn !== false || cartUI.allow_self_ordering !== false) && (
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: (cartUI.show_waiter_screen_btn !== false && cartUI.allow_self_ordering !== false) ? '1fr 1fr' : '1fr',
                    gap: '10px',
                    marginTop: '8px'
                  }}
                >
                  {cartUI.show_waiter_screen_btn !== false && (
                    <button
                      type="button"
                      onClick={() => setShowWaiterScreen(true)}
                      style={{
                        backgroundColor: 'rgba(255, 255, 255, 0.08)',
                        border: '1px solid rgba(255, 255, 255, 0.15)',
                        borderRadius: '12px',
                        padding: '12px',
                        color: '#fff',
                        fontWeight: '600',
                        fontSize: '13px',
                        cursor: 'pointer'
                      }}
                    >
                      {say('Показать официанту')}
                    </button>
                  )}

                  {cartUI.allow_self_ordering !== false && (
                    <button
                      type="button"
                      disabled={isSubmitting || needsScan}
                      onClick={handleSendOrder}
                      style={{
                        background: 'var(--accent-gold-gradient)',
                        border: 'none',
                        borderRadius: '12px',
                        padding: '12px',
                        color: '#09090b',
                        fontWeight: '700',
                        fontSize: '13px',
                        cursor: isSubmitting ? 'not-allowed' : 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: '6px'
                      }}
                    >
                      <Send size={15} />
                      <span>{say(isSubmitting ? 'Отправляем…' : whole ? 'Отправить заказ стола' : 'Отправить заказ')}</span>
                    </button>
                  )}
                </div>
              )}
            </div>
            )}
          </>
        )}
      </div>

      {splitSource === 'bill' && bill && (
        <SmartBillSplitModal cartItems={billAsCart(bill)} currency={bill.currency} serviceChargePercent={0} tipPercent={0} onClose={() => setSplitSource(null)} />
      )}
      {canFinance && splitSource === 'cart' && cartUI.show_smart_item_split !== false && (
        <SmartBillSplitModal
          cartItems={cartItems}
          currency={activeCurrency}
          serviceChargePercent={cartUI.show_service_charge !== false ? serviceChargePercent : 0}
          tipPercent={cartUI.show_tip_tiers !== false ? tipPercent : 0}
          onClose={() => setSplitSource(null)}
        />
      )}
    </div>
  );
};
