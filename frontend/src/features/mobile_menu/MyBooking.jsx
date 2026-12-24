import React, { useEffect, useState } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import { GuestSheet } from './GuestSheet';

const key = (slug) => `guest_booking_${slug}`;
export const readBooking = (slug) => { try { return JSON.parse(localStorage.getItem(key(slug))); } catch (_) { return null; } };
/** Код и телефон остаются только в телефоне гостя. На общем киоске не вызывать. */
export const saveBooking = (slug, value) => {
  try { if (value) localStorage.setItem(key(slug), JSON.stringify(value)); else localStorage.removeItem(key(slug)); } catch (_) { /* приватный режим */ }
};

export const BOOKING_STATUS = {
  PENDING: 'Ждёт подтверждения ресторана', CONFIRMED: 'Подтверждена', SEATED: 'Вы за столом',
  COMPLETED: 'Визит завершён', CANCELLED: 'Отменена', NO_SHOW: 'Гости не пришли'
};

export const MyBooking = ({ slug, onClose }) => {
  const { say } = useLanguage();
  const [form, setForm] = useState(() => ({ booking_code: '', guest_phone: '', ...readBooking(slug) }));
  const [booking, setBooking] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (request) => {
    setBusy(true);
    setError(null);
    try {
      setBooking(await request({ booking_code: form.booking_code.trim(), guest_phone: form.guest_phone.trim() }));
      saveBooking(slug, { booking_code: form.booking_code.trim(), guest_phone: form.guest_phone.trim() });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const find = () => run((data) => menuService.findBooking(slug, data));
  useEffect(() => {
    if (form.booking_code) find();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const cancel = () => window.confirm(say('Отменить бронь? Стол отдадут другим гостям.')) && run((data) => menuService.cancelBooking(slug, data));
  const forget = () => { saveBooking(slug, null); setBooking(null); setForm({ booking_code: '', guest_phone: '' }); };
  return (
    <GuestSheet title={say('Моя бронь')} onClose={onClose}>
      {booking ? (
        <div className="gs-card">
          <h3>{say(BOOKING_STATUS[booking.status] || BOOKING_STATUS.PENDING)}</h3>
          <div className="gs-row"><span>{say('Когда')}</span><span>{booking.reservation_date.split('-').reverse().join('.')}, {booking.start_time}</span></div>
          <div className="gs-row"><span>{say('Гостей')}</span><span>{booking.guests_count}</span></div>
          {booking.table_number && <div className="gs-row"><span>{say('Стол')}</span><span>{[booking.table_number, booking.zone_name].filter(Boolean).join(', ')}</span></div>}
          <div className="gs-row muted"><span>{say('Код брони')}</span><span>{booking.booking_code}</span></div>
          <div className="gs-actions">
            {booking.can_cancel && <button type="button" className="gs-btn bad" disabled={busy} onClick={cancel}>{say('Отменить бронь')}</button>}
            <button type="button" className="gs-btn" onClick={forget}>{say('Другая бронь')}</button>
          </div>
        </div>
      ) : (
        <>
          <label className="gs-label">{say('Код брони')}
            <input className="gs-input" value={form.booking_code} maxLength={16} autoCapitalize="characters" autoComplete="off" onChange={(e) => setForm({ ...form, booking_code: e.target.value })} placeholder="BK-1A2B3C" />
          </label>
          <label className="gs-label">{say('Телефон, на который бронировали')}
            <input className="gs-input" type="tel" autoComplete="tel" maxLength={32} value={form.guest_phone} onChange={(e) => setForm({ ...form, guest_phone: e.target.value })} />
          </label>
          <button type="button" className="gs-btn main" disabled={busy || form.booking_code.trim().length < 4 || form.guest_phone.replace(/\D/g, '').length < 6} onClick={find}>{say('Найти бронь')}</button>
        </>
      )}
      {error && <p className="gs-note bad" role="alert">{error}</p>}
    </GuestSheet>
  );
};
