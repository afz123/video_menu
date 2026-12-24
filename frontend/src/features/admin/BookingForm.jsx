import React, { useState } from 'react';
import { Banner, Button, Card, Segments, notify } from './ui';
import { menuService } from '../../services/menuService';
import { toISODate } from '../backoffice/format';

const nowTime = () => new Date().toTimeString().slice(0, 5);

/** Бронь, которую заводит или переносит хостес: по звонку или для гостя у входа. */
export const BookingForm = ({ slug, booking = null, zones, onClose, onSaved }) => {
  const [form, setForm] = useState(() => ({
    source: booking?.source || 'PHONE_CALL', guest_name: booking?.guest_name || '', guest_phone: booking?.guest_phone || '',
    guests_count: booking?.guests_count || 2, reservation_date: booking?.reservation_date || toISODate(new Date()),
    start_time: booking?.start_time || nowTime(), table_id: booking?.table_id ? String(booking.table_id) : '',
    guest_wishes: booking?.guest_wishes || '', admin_notes: booking?.admin_notes || ''
  }));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const isWalkIn = !booking && form.source === 'WALK_IN';

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const table_id = form.table_id ? Number(form.table_id) : null;
    const guests_count = Number(form.guests_count);
    try {
      if (booking) {
        const moved = ['reservation_date', 'start_time'].some((k) => form[k] !== booking[k]) || guests_count !== booking.guests_count;
        await menuService.updateReservation(booking.id, {
          ...(moved ? { reservation_date: form.reservation_date, start_time: form.start_time, guests_count } : {}),
          ...(table_id && table_id !== booking.table_id ? { table_id } : {}),
          admin_notes: form.admin_notes
        });
        notify('Бронь изменена', 'good');
      } else {
        const res = await menuService.createHostBooking(slug, {
          ...form, table_id, guests_count,
          ...(isWalkIn ? { reservation_date: toISODate(new Date()), start_time: nowTime() } : {})
        });
        notify(`${isWalkIn ? 'Гости за столом' : 'Бронь записана: стол'} №${res.table_number}, до ${res.end_time}`, 'good');
      }
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const field = (label, control) => (
    <label className="ad-grow"><span className="ad-sub" style={{ marginBottom: 6 }}>{label}</span>{control}</label>
  );

  return (
    <div role="dialog" aria-modal="true" aria-label={booking ? 'Изменить бронь' : 'Новая бронь'} onClick={(e) => e.target === e.currentTarget && onClose()}
      style={{ position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0, 0, 0, .75)', display: 'grid', placeItems: 'center', padding: 16, overflowY: 'auto' }}>
      <Card style={{ width: '100%', maxWidth: 520 }}>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <h3 style={{ fontSize: 18 }}>{booking ? `Бронь ${booking.booking_code}` : 'Новая бронь'}</h3>
          {error && <Banner>{error}</Banner>}
          {!booking && <Segments label="Откуда гость" value={form.source} onChange={(source) => setForm({ ...form, source })} items={[
            { id: 'PHONE_CALL', label: 'По звонку' }, { id: 'WALK_IN', label: 'Гость у входа' }]} />}
          <div className="ad-row" style={{ gap: 12 }}>
            {field('Имя', <input className="ad-input" value={form.guest_name} onChange={set('guest_name')} disabled={Boolean(booking)} required autoFocus={!booking} />)}
            {field(isWalkIn ? 'Телефон, если есть' : 'Телефон', <input className="ad-input" type="tel" value={form.guest_phone} onChange={set('guest_phone')} disabled={Boolean(booking)} required={!isWalkIn} />)}
          </div>
          <div className="ad-row" style={{ gap: 12 }}>
            {field('Гостей', <input className="ad-input" type="number" min="1" value={form.guests_count} onChange={set('guests_count')} required />)}
            {!isWalkIn && field('Дата', <input className="ad-input" type="date" value={form.reservation_date} onChange={set('reservation_date')} required />)}
            {!isWalkIn && field('Время', <input className="ad-input" type="time" value={form.start_time} onChange={set('start_time')} required />)}
          </div>
          {field('Стол', (
            <select className="ad-input" value={form.table_id} onChange={set('table_id')}>
              <option value="">{booking ? 'Не назначен' : 'Подобрать свободный'}</option>
              {zones.flatMap((z) => (z.tables || []).filter((t) => t.is_active)
                .map((t) => <option key={t.id} value={t.id}>{`№${t.table_number}, ${z.name}, до ${t.max_capacity} гостей`}</option>))}
            </select>
          ))}
          {!booking && field('Пожелания гостя', <input className="ad-input" value={form.guest_wishes} onChange={set('guest_wishes')} maxLength={1000} />)}
          {field('Заметка для своих, гость её не видит', <input className="ad-input" value={form.admin_notes} onChange={set('admin_notes')} maxLength={1000} />)}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <Button variant="outline" onClick={onClose}>Отмена</Button>
            <Button type="submit" disabled={busy}>{busy ? 'Сохраняю…' : isWalkIn ? 'Посадить' : 'Сохранить'}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
};
