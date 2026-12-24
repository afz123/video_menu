import React, { useState, useEffect, useCallback } from 'react';
import { Card, Empty, Segments, notify } from './ui';
import { menuService } from '../../services/menuService';
import { Search, RefreshCw, UserX, Check, Ban, Plus, Edit2, Trash2, Image as ImageIcon } from 'lucide-react';
import { BookingForm } from './BookingForm';
import { InteractiveFloorPlan } from '../kiosk/InteractiveFloorPlan';
import { toISODate } from '../backoffice/format';
import { LuxuryDatePicker } from '../../components/ui/LuxuryDatePicker';

const SOURCES = { KIOSK_STREET: 'уличный экран', MOBILE_QR: 'меню гостя', PHONE_CALL: 'по звонку', WALK_IN: 'без записи' };

export const ReservationManager = ({ restaurantSlug }) => {
  const [activeView, setActiveView] = useState('reservations'); // 'floor_editor' | 'reservations' | 'tables_and_zones'
  const [reservations, setReservations] = useState([]);
  const [selectedDate, setSelectedDate] = useState(() => toISODate(new Date()));
  const [allUpcoming, setAllUpcoming] = useState(true);
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [actionLoadingId, setActionLoadingId] = useState(null);

  const [bookingForm, setBookingForm] = useState(null); // 'new' или бронь, которую меняют

  // Tables & Zones State
  const [zones, setZones] = useState([]);
  const [isLoadingZones, setIsLoadingZones] = useState(false);
  const [isZoneModalOpen, setIsZoneModalOpen] = useState(false);
  const [isTableModalOpen, setIsTableModalOpen] = useState(false);
  const [editingZone, setEditingZone] = useState(null);
  const [editingTable, setEditingTable] = useState(null);

  // Form states for Zone modal
  const [zoneName, setZoneName] = useState('');
  const [zoneDesc, setZoneDesc] = useState('');
  const [zoneImage, setZoneImage] = useState('');
  const [zoneFloor, setZoneFloor] = useState(1);
  const [zoneOrder, setZoneOrder] = useState(0);

  // Form states for Table modal
  const [tableNumber, setTableNumber] = useState('');
  const [tableZoneId, setTableZoneId] = useState('');
  const [tableMinCap, setTableMinCap] = useState(2);
  const [tableMaxCap, setTableMaxCap] = useState(4);
  const [tableShape, setTableShape] = useState('square');
  const [tablePhoto, setTablePhoto] = useState('');
  const [tableFeatures, setTableFeatures] = useState('');
  const [tablePosX, setTablePosX] = useState(50);
  const [tablePosY, setTablePosY] = useState(50);
  const [tableIsActive, setTableIsActive] = useState(true);

  // Visual Editor State
  const [editorSelectedZoneId, setEditorSelectedZoneId] = useState(null);
  const [editorSelectedTableId, setEditorSelectedTableId] = useState(null);
  const [editorNotice, setEditorNotice] = useState('');

  // 1. Load Reservations
  const loadReservations = useCallback(async (isSilent = false) => {
    if (!isSilent) setIsLoading(true);
    try {
      const data = await menuService.getAdminReservations(
        restaurantSlug,
        allUpcoming ? null : selectedDate,
        statusFilter === 'ALL' ? null : statusFilter,
        allUpcoming ? toISODate(new Date()) : null
      );
      setReservations(data || []);
    } catch (err) {
      console.error('Failed to load reservations:', err);
    } finally {
      if (!isSilent) setIsLoading(false);
    }
  }, [restaurantSlug, selectedDate, statusFilter, allUpcoming]);

  // 2. Load Zones and Tables
  const loadZonesAndTables = useCallback(async () => {
    setIsLoadingZones(true);
    try {
      const data = await menuService.getAdminZones(restaurantSlug);
      setZones(data || []);
      if (data && data.length > 0) {
        setEditorSelectedZoneId((prev) => prev || data[0].id);
      }
    } catch (err) {
      console.error('Failed to load zones and tables:', err);
    } finally {
      setIsLoadingZones(false);
    }
  }, [restaurantSlug]);

  // Initial load of layout structure (zones & tables)
  useEffect(() => {
    loadZonesAndTables();
  }, [loadZonesAndTables]);

  // Periodic polling and filtered updates for reservations
  useEffect(() => {
    loadReservations();
    const interval = setInterval(() => {
      loadReservations(true);
    }, 10000);
    return () => clearInterval(interval);
  }, [loadReservations]);

  const handleUpdateStatus = async (id, newStatus) => {
    setActionLoadingId(id);
    try {
      await menuService.updateReservation(id, { status: newStatus });
      await loadReservations(true);
    } catch (err) {
      notify('Ошибка обновления статуса брони: ' + (err.message || 'Ошибка'));
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleAssignTable = async (id, tableId) => {
    setActionLoadingId(id);
    try {
      await menuService.updateReservation(id, { table_id: Number(tableId) });
      await loadReservations(true);
    } catch (err) {
      notify('Стол не назначен: ' + err.message);
    } finally {
      setActionLoadingId(null);
    }
  };

  // Zone handlers
  const handleOpenZoneModal = (zone = null, defaultFloor = null) => {
    if (zone) {
      setEditingZone(zone);
      setZoneName(zone.name);
      setZoneDesc(zone.description || '');
      setZoneImage(zone.image_url || '');
      setZoneFloor(zone.floor || 1);
      setZoneOrder(zone.display_order || 0);
    } else {
      setEditingZone(null);
      setZoneName('');
      setZoneDesc('');
      setZoneImage('');
      setZoneFloor(defaultFloor !== null ? defaultFloor : 1);
      setZoneOrder(zones.length + 1);
    }
    setIsZoneModalOpen(true);
  };

  const handleSaveZone = async (e) => {
    e.preventDefault();
    if (!zoneName.trim()) {
      notify('Укажите название зала/зоны');
      return;
    }
    try {
      if (editingZone) {
        await menuService.updateZone(editingZone.id, {
          name: zoneName.trim(),
          description: zoneDesc.trim(),
          image_url: zoneImage.trim() || null,
          floor: Number(zoneFloor) || 1,
          display_order: Number(zoneOrder)
        });
      } else {
        await menuService.createZone(restaurantSlug, {
          name: zoneName.trim(),
          description: zoneDesc.trim(),
          image_url: zoneImage.trim() || null,
          floor: Number(zoneFloor) || 1,
          display_order: Number(zoneOrder)
        });
      }
      setIsZoneModalOpen(false);
      await loadZonesAndTables();
    } catch (err) {
      notify('Ошибка сохранения зала: ' + err.message);
    }
  };

  const handleDeleteZone = async (zoneId) => {
    if (!window.confirm('Удалить эту зону и все относящиеся к ней столы?')) return;
    try {
      await menuService.deleteZone(zoneId);
      await loadZonesAndTables();
    } catch (err) {
      notify('Ошибка удаления зоны: ' + err.message);
    }
  };

  // Table handlers
  const handleOpenTableModal = (tbl = null, defaultZoneId = null) => {
    if (tbl) {
      setEditingTable(tbl);
      setTableNumber(tbl.table_number);
      setTableZoneId(tbl.zone_id || zones[0]?.id || '');
      setTableMinCap(tbl.min_capacity);
      setTableMaxCap(tbl.max_capacity);
      setTableShape(tbl.shape || 'square');
      setTablePhoto(tbl.photo_url || '');
      setTableFeatures(Array.isArray(tbl.features) ? tbl.features.join(', ') : '');
      setTablePosX(tbl.pos_x ?? 50);
      setTablePosY(tbl.pos_y ?? 50);
      setTableIsActive(tbl.is_active);
    } else {
      setEditingTable(null);
      setTableNumber('');
      setTableZoneId(defaultZoneId || editorSelectedZoneId || zones[0]?.id || '');
      setTableMinCap(2);
      setTableMaxCap(4);
      setTableShape('square');
      setTablePhoto('');
      setTableFeatures('У окна, Диваны');
      setTablePosX(50);
      setTablePosY(50);
      setTableIsActive(true);
    }
    setIsTableModalOpen(true);
  };

  const handleSaveTable = async (e) => {
    e.preventDefault();
    if (!tableNumber.trim() || !tableZoneId) {
      notify('Укажите номер стола и выберите зал');
      return;
    }
    try {
      const featArray = tableFeatures
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);

      if (editingTable) {
        await menuService.updateTable(editingTable.id, {
          table_number: tableNumber.trim(),
          zone_id: Number(tableZoneId),
          min_capacity: Number(tableMinCap),
          max_capacity: Number(tableMaxCap),
          shape: tableShape,
          photo_url: tablePhoto.trim() || null,
          features: featArray,
          pos_x: Number(tablePosX),
          pos_y: Number(tablePosY),
          is_active: tableIsActive
        });
      } else {
        await menuService.createTable(restaurantSlug, {
          table_number: tableNumber.trim(),
          zone_id: Number(tableZoneId),
          min_capacity: Number(tableMinCap),
          max_capacity: Number(tableMaxCap),
          shape: tableShape,
          photo_url: tablePhoto.trim() || null,
          features: featArray,
          pos_x: Number(tablePosX),
          pos_y: Number(tablePosY),
          is_active: tableIsActive
        });
      }
      setIsTableModalOpen(false);
      await loadZonesAndTables();
    } catch (err) {
      notify('Ошибка сохранения стола: ' + err.message);
    }
  };

  // Instant Drag / Click repositioning for Visual Editor
  const handleUpdateTablePosition = async (tableId, posX, posY) => {
    try {
      // Optimistic state update
      setZones((prev) =>
        prev.map((z) => ({
          ...z,
          tables: (z.tables || []).map((t) =>
            Number(t.id) === Number(tableId) ? { ...t, pos_x: posX, pos_y: posY } : t
          )
        }))
      );
      const tblNum = zones.flatMap((z) => z.tables || []).find((t) => Number(t.id) === Number(tableId))?.table_number;
      setEditorNotice(`Стол №${tblNum || tableId} сохранён: X=${posX}%, Y=${posY}%`);
      await menuService.updateTable(tableId, { pos_x: posX, pos_y: posY });
      setTimeout(() => setEditorNotice(''), 3000);
    } catch (err) {
      console.error('Failed to update table position:', err);
      notify('Ошибка сохранения позиции стола: ' + err.message);
      await loadZonesAndTables();
    }
  };

  const handleToggleTableActive = async (tbl) => {
    try {
      await menuService.updateTable(tbl.id, { is_active: !tbl.is_active });
      await loadZonesAndTables();
    } catch (err) {
      notify('Ошибка изменения активности стола: ' + err.message);
    }
  };

  const handleDeleteTable = async (tableId) => {
    if (!window.confirm('Удалить этот стол?')) return;
    try {
      await menuService.deleteTable(tableId);
      await loadZonesAndTables();
    } catch (err) {
      notify('Ошибка удаления стола: ' + err.message);
    }
  };

  const filtered = reservations.filter((r) => {
    const q = searchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (r.guest_name || '').toLowerCase().includes(q) ||
      (r.guest_phone || '').includes(q) ||
      (r.booking_code || '').toLowerCase().includes(q) ||
      (r.table_number || '').toLowerCase().includes(q)
    );
  });

  const counts = {
    all: reservations.length,
    pending: reservations.filter((r) => r.status === 'PENDING').length,
    confirmed: reservations.filter((r) => r.status === 'CONFIRMED').length,
    seated: reservations.filter((r) => r.status === 'SEATED').length
  };

  // Floor stats
  const existingFloors = Array.from(
    new Set(zones.map((z) => (typeof z.floor === 'number' ? z.floor : parseInt(z.floor, 10) || 1)))
  ).sort((a, b) => a - b);
  const quickFloorOptions = existingFloors.length > 0 ? existingFloors : [1];
  const nextSuggestedFloor = existingFloors.length > 0 ? Math.max(...existingFloors) + 1 : 2;

  const handleCreateNewFloor = () => {
    // Открывает модалку создания зоны, сразу предзаполняя новый этаж
    handleOpenZoneModal(null, nextSuggestedFloor);
    setZoneName(`Зал (${nextSuggestedFloor}-й этаж)`);
  };

  const totalTables = zones.reduce((acc, z) => acc + (z.tables?.length || 0), 0);
  const totalCapacity = zones.reduce(
    (acc, z) => acc + (z.tables || []).reduce((tAcc, t) => tAcc + (t.max_capacity || 0), 0),
    0
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div>
        <Segments label="Вид" value={activeView} onChange={setActiveView} items={[
          { id: 'reservations', label: 'Журнал броней' },
          { id: 'floor_editor', label: 'Карта зала' },
          { id: 'tables_and_zones', label: 'Столы', count: totalTables }
        ]} />
      </div>

      {/* РЕЖИМ: ВИЗУАЛЬНЫЙ РЕДАКТОР С РЕАЛЬНЫМИ ФОТОГРАФИЯМИ ИНТЕРЬЕРА */}
      {activeView === 'floor_editor' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
              <p style={{ flex: '1 1 320px', color: 'var(--text-muted)' }}>Нажмите на стол, затем на новое место. Положение сохраняется сразу</p>

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                {editorNotice && (
                  <div style={{ backgroundColor: 'var(--good-soft)', border: '1px solid var(--good)', color: 'var(--good)', padding: '6px 12px', borderRadius: '8px', fontSize: '12px', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Check size={14} />
                    <span>{editorNotice}</span>
                  </div>
                )}

                <button
                  type="button"
                  onClick={handleCreateNewFloor}
                  className="ad-btn outline small"
                  title="Создать новый этаж в заведении"
                >
                  <Plus size={16} />
                  <span>Этаж</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    const currentZ = zones.find(z => Number(z.id) === Number(editorSelectedZoneId || zones[0]?.id));
                    handleOpenZoneModal(currentZ);
                  }}
                  className="ad-btn outline small"
                >
                  <ImageIcon size={15} />
                  <span>Фото зала</span>
                </button>

                <button
                  type="button"
                  onClick={() => handleOpenTableModal(null, editorSelectedZoneId || zones[0]?.id)}
                  className="ad-btn primary small"
                >
                  <Plus size={16} />
                  <span>Стол</span>
                </button>
              </div>
            </div>
          </div>

          {/* Интерактивный компонент фото-маппинга */}
          {zones.length === 0 ? (
            <Card style={{ padding: '40px', textAlign: 'center' }}>
              <p style={{ color: 'var(--text-muted)' }}>Сначала создайте хотя бы один зал в заведении</p>
            </Card>
          ) : (
            <Card style={{ padding: '24px 24px' }}>
              <InteractiveFloorPlan
                zones={zones}
                selectedZoneId={editorSelectedZoneId || zones[0]?.id}
                onSelectZone={(zId) => {
                  setEditorSelectedZoneId(zId);
                  setEditorSelectedTableId(null);
                }}
                tables={zones.flatMap((z) => z.tables || [])}
                selectedTableId={editorSelectedTableId}
                onSelectTable={(tId) => setEditorSelectedTableId(tId)}
                isEditor={true}
                onUpdateTablePosition={handleUpdateTablePosition}
                onEditTableDetails={(tbl) => handleOpenTableModal(tbl, editorSelectedZoneId || zones[0]?.id)}
              />

              {/* Информационный бар подсказки редактора */}
              <div
                style={{
                  marginTop: '16px',

                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '8px'
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', color: 'var(--text-main)' }}>
                  <span>
                    {editorSelectedTableId ? (
                      <>
                        Выбран стол <b>№{zones.flatMap(z => z.tables || []).find(t => Number(t.id) === Number(editorSelectedTableId))?.table_number}</b>.
                        Нажмите на новое место на фото
                      </>
                    ) : (
                      ''
                    )}
                  </span>
                </div>

                {editorSelectedTableId && (
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                      type="button"
                      onClick={() => {
                        const tbl = zones.flatMap(z => z.tables || []).find(t => Number(t.id) === Number(editorSelectedTableId));
                        if (tbl) handleOpenTableModal(tbl, editorSelectedZoneId || zones[0]?.id);
                      }}
                      className="ad-btn outline small"
                    >
                      Настроить стол
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditorSelectedTableId(null)}
                      style={{
                        background: 'transparent',
                        border: 'none',
                        color: 'var(--text-muted)',
                        padding: '6px 8px',
                        fontSize: '12px',
                        cursor: 'pointer'
                      }}
                    >
                      Снять выбор
                    </button>
                  </div>
                )}
              </div>
            </Card>
          )}
        </div>
      )}

      {bookingForm && <BookingForm slug={restaurantSlug} zones={zones} booking={bookingForm === 'new' ? null : bookingForm}
        onClose={() => setBookingForm(null)} onSaved={() => { setBookingForm(null); loadReservations(true); }} />}

      {/* РЕЖИМ 1: ЖУРНАЛ БРОНИРОВАНИЙ */}
      {activeView === 'reservations' && (
        <>
          {/* Верхний бар управления */}
          <Card style={{ padding: '24px 24px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
              <div>
                <h2 style={{ fontSize: '20px', color: 'var(--text-main)', margin: '4px 0 0' }}>
                  {allUpcoming ? 'Все предстоящие' : new Date(`${selectedDate}T00:00`).toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' })}
                </h2>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => setBookingForm('new')} className="ad-btn primary">
                  <Plus size={16} />
                  <span>Новая бронь</span>
                </button>
                <button
                  type="button"
                  onClick={() => setAllUpcoming((v) => !v)}
                  aria-pressed={allUpcoming}
                  className="ad-btn outline"
                >
                  Все предстоящие
                </button>
                <LuxuryDatePicker
                  value={selectedDate}
                  onChange={(d) => { setSelectedDate(d); setAllUpcoming(false); }}
                  compact={true}
                  minDate={null}
                />
                <button
                  type="button"
                  onClick={() => loadReservations(false)}
                  className="ad-btn outline small"
                >
                  <RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} />
                  <span>Обновить</span>
                </button>
              </div>
            </div>

            <div style={{ height: '1px', background: 'var(--surface-2)', margin: '16px 0' }} />

            {/* Фильтры и быстрый поиск */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
              <Segments label="Состояние брони" value={statusFilter} onChange={setStatusFilter} items={[
                { id: 'ALL', label: 'Все', count: counts.all },
                { id: 'PENDING', label: 'Ждут подтверждения', count: counts.pending },
                { id: 'CONFIRMED', label: 'Подтверждены', count: counts.confirmed },
                { id: 'SEATED', label: 'За столом', count: counts.seated },
                { id: 'COMPLETED', label: 'Завершены' },
                { id: 'NO_SHOW', label: 'Не пришли' },
                { id: 'CANCELLED', label: 'Отменены' }
              ]} />

              <div style={{ position: 'relative', width: '250px' }}>
                <Search size={14} style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                <input
                  type="text"
                  placeholder="Имя, телефон или код"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="ad-input" style={{ padding: '8px 12px 8px 32px' }}
                />
              </div>
            </div>
          </Card>

          {/* Таблица бронирований */}
          <Card style={{ padding: 0, overflow: 'hidden' }}>
            {filtered.length === 0 ? (
              <Empty title="Броней нет"><p>Заявки из меню гостя и с уличного экрана появятся здесь сами</p></Empty>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="ad-table cards">
                  <thead><tr><th>Время</th><th>Гость</th><th>Гостей</th><th>Стол</th><th>Пожелания</th><th>Состояние</th><th /></tr></thead>
                  <tbody>
                    {filtered.map((item) => (
                      <tr key={item.id} className={item.status === 'PENDING' ? 'fresh' : undefined}>
                        {/* Код и время */}
                        <td>
                          <div style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                            {allUpcoming ? `${item.reservation_date.split('-').reverse().slice(0, 2).join('.')}, ` : ''}{item.start_time} — {item.end_time}
                          </div>
                          <span className="ad-sub">{item.booking_code}, {SOURCES[item.source] || SOURCES.MOBILE_QR}</span>
                        </td>

                        {/* Имя и телефон */}
                        <td>
                          <div style={{ fontWeight: '500', color: 'var(--text-main)', fontSize: '14px' }}>
                            {item.guest_name}
                          </div>
                          <a
                            href={`tel:${item.guest_phone}`}
                            style={{ color: 'var(--accent-gold)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '4px', marginTop: '4px', fontSize: '13px' }}
                          >
                            <span>{item.guest_phone}</span>
                          </a>
                        </td>

                        {/* Персон */}
                        <td>
                          {item.guests_count}
                        </td>

                        {/* Назначенный стол */}
                        <td>
                          {item.table_number ? (
                            <div>
                              <span style={{ color: 'var(--accent-gold)', fontWeight: '600', fontSize: '13px' }}>
                                Стол №{item.table_number}
                              </span>
                              {item.zone_name && (
                                <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
                                  {item.zone_name}
                                </div>
                              )}
                            </div>
                          ) : (
                            <span style={{ color: 'var(--warn)' }}>Стол не назначен</span>
                          )}
                          {['PENDING', 'CONFIRMED', 'SEATED'].includes(item.status) && (
                            <select
                              value=""
                              aria-label="Сменить стол"
                              disabled={actionLoadingId === item.id}
                              onChange={(e) => handleAssignTable(item.id, e.target.value)}
                              className="ad-input" style={{ marginTop: '6px', maxWidth: '140px' }}
                            >
                              <option value="">Сменить стол</option>
                              {zones.flatMap((z) => (z.tables || []).filter((t) => t.is_active && t.max_capacity >= item.guests_count)
                                .map((t) => <option key={t.id} value={t.id}>{`№${t.table_number}, ${z.name}`}</option>))}
                            </select>
                          )}
                        </td>

                        {/* Пожелания */}
                        <td className="wide" style={{ color: 'var(--text-muted)', maxWidth: '260px' }}>
                          {item.guest_wishes ? (
                            <span style={{ color: 'var(--text-main)', fontSize: '12px' }}>
                              «{item.guest_wishes}»
                            </span>
                          ) : null}
                          {item.admin_notes && <span className="ad-sub">Заметка: {item.admin_notes}</span>}
                        </td>

                        {/* Статус бейдж */}
                        <td>
                          <span className={`ad-tag ${{ PENDING: 'warn', SEATED: 'good', NO_SHOW: 'bad' }[item.status] || ''}`}>
                            {item.status === 'PENDING' && 'Ожидает'}
                            {item.status === 'CONFIRMED' && 'Подтверждена'}
                            {item.status === 'SEATED' && 'За столом'}
                            {item.status === 'COMPLETED' && 'Завершена'}
                            {item.status === 'NO_SHOW' && 'Не явились'}
                            {item.status === 'CANCELLED' && 'Отменена'}
                          </span>
                        </td>

                        {/* Быстрые действия хостес */}
                        <td className="wide num">
                          <div style={{ display: 'inline-flex', gap: '6px', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                            {['PENDING', 'CONFIRMED', 'SEATED'].includes(item.status) && (
                              <button type="button" className="ad-btn outline small" onClick={() => setBookingForm(item)}>
                                <Edit2 size={14} />
                                <span>Изменить</span>
                              </button>
                            )}
                            {item.status === 'PENDING' && (
                              <>
                                <button
                                  type="button"
                                  disabled={actionLoadingId === item.id}
                                  onClick={() => handleUpdateStatus(item.id, 'CONFIRMED')}
                                  title="Подтвердить бронь"
                                  className="ad-btn outline small"
                                >
                                  Подтвердить
                                </button>
                                <button
                                  type="button"
                                  disabled={actionLoadingId === item.id}
                                  onClick={() => handleUpdateStatus(item.id, 'CANCELLED')}
                                  title="Отклонить бронь"
                                  className="ad-icon danger"
                                >
                                  <Ban size={14} />
                                </button>
                              </>
                            )}

                            {item.status === 'CONFIRMED' && (
                              <>
                                <button
                                  type="button"
                                  disabled={actionLoadingId === item.id}
                                  onClick={() => handleUpdateStatus(item.id, 'SEATED')}
                                  title="Гости пришли и сели за стол"
                                  className="ad-btn primary small"
                                >
                                  Посадить
                                </button>
                                <button
                                  type="button"
                                  disabled={actionLoadingId === item.id}
                                  onClick={() => handleUpdateStatus(item.id, 'NO_SHOW')}
                                  title="Гости не пришли"
                                  className="ad-icon danger"
                                >
                                  <UserX size={14} />
                                </button>
                                <button
                                  type="button"
                                  disabled={actionLoadingId === item.id}
                                  onClick={() => window.confirm('Отменить бронь? Стол освободится.') && handleUpdateStatus(item.id, 'CANCELLED')}
                                  title="Гость отменил бронь"
                                  aria-label="Гость отменил бронь"
                                  className="ad-icon danger"
                                >
                                  <Ban size={14} />
                                </button>
                              </>
                            )}

                            {item.status === 'SEATED' && (
                              <button
                                type="button"
                                disabled={actionLoadingId === item.id}
                                onClick={() => handleUpdateStatus(item.id, 'COMPLETED')}
                                title="Стол освободился"
                                className="ad-btn outline small"
                              >
                                Освободить
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}

      {/* РЕЖИМ 2: УПРАВЛЕНИЕ СТОЛАМИ И ЗАЛАМИ (ДИНАМИЧЕСКИЙ КОНСТРУКТОР) */}
      {activeView === 'tables_and_zones' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          {/* Верхняя карточка статистики и действий */}
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
              <div>
                <p style={{ color: 'var(--text-muted)' }}>Залов: {zones.length}, столов: {totalTables}, мест: {totalCapacity}. Новые столы сразу доступны для брони и QR-кодов</p>
              </div>

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  onClick={handleCreateNewFloor}
                  className="ad-btn outline small"
                  title="Создать новый этаж в заведении"
                >
                  <Plus size={16} />
                  <span>Этаж</span>
                </button>

                <button
                  type="button"
                  onClick={() => handleOpenZoneModal(null)}
                  className="ad-btn outline small"
                >
                  <Plus size={16} />
                  <span>Зал</span>
                </button>

                <button
                  type="button"
                  onClick={() => handleOpenTableModal(null)}
                  className="ad-btn primary small"
                >
                  <Plus size={16} />
                  <span>Стол</span>
                </button>
              </div>
            </div>
          </div>

          {/* Список зон и столов */}
          {isLoadingZones ? (
            <div style={{ textAlign: 'center', padding: '40px', color: 'var(--text-muted)' }}>
              Загрузка…
            </div>
          ) : zones.length === 0 ? (
            <Card style={{ padding: '48px 20px', textAlign: 'center' }}>
              <h3 style={{ color: 'var(--text-main)', fontSize: '16px', marginBottom: '6px' }}>Залов пока нет</h3>
              <p style={{ color: 'var(--text-muted)', fontSize: '13px', marginBottom: '20px' }}>
                Создайте первый зал (например: «Основной зал»), чтобы разместить столы
              </p>
              <button
                type="button"
                onClick={() => handleOpenZoneModal(null)}
                className="ad-btn primary"
              >
                Создать первый зал
              </button>
            </Card>
          ) : (
            zones.map((zone) => {
              const zoneCapacity = (zone.tables || []).reduce((acc, t) => acc + (t.max_capacity || 0), 0);
              return (
                <Card key={zone.id} style={{ padding: '24px 24px' }}>
                  {/* Заголовок зоны */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', marginBottom: '16px', paddingBottom: '12px', borderBottom: '1px solid var(--line)' }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span style={{ fontSize: '16px', fontWeight: '600', color: 'var(--text-main)' }}>
                          {zone.name}
                        </span>
                        <small style={{ color: 'var(--text-muted)' }}>этаж {zone.floor || 1}, столов {zone.tables?.length || 0}, мест {zoneCapacity}</small>
                      </div>
                      {zone.description && (
                        <p style={{ fontSize: '12px', color: 'var(--text-muted)', margin: '4px 0 0' }}>
                          {zone.description}
                        </p>
                      )}
                    </div>

                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        type="button"
                        onClick={() => handleOpenTableModal(null, zone.id)}
                        className="ad-btn outline small"
                      >
                        <Plus size={14} />
                        <span>Стол</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleOpenZoneModal(zone)}
                        className="ad-icon"
                        title="Редактировать зал"
                      >
                        <Edit2 size={13} />
                      </button>

                      <button
                        type="button"
                        onClick={() => handleDeleteZone(zone.id)}
                        className="ad-icon danger"
                        title="Удалить зал"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>

                  {/* Сетка столов зоны */}
                  {(zone.tables || []).length === 0 ? (
                    <div style={{ padding: '24px', textAlign: 'center', backgroundColor: 'var(--surface-1)', borderRadius: '8px', border: '1px solid var(--line)' }}>
                      <p style={{ margin: 0, fontSize: '13px', color: 'var(--text-muted)' }}>
                        В этом зале пока нет столов. Добавьте первый кнопкой «Стол».
                      </p>
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '12px' }}>
                      {zone.tables.map((t) => (
                        <div
                          key={t.id}
                          style={{
                            backgroundColor: t.is_active ? 'var(--surface-1)' : 'var(--bad-soft)',
                            border: t.is_active ? '1px solid var(--line)' : '1px solid var(--bad-line)',
                            borderRadius: '12px',
                            padding: '16px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '8px',
                            position: 'relative'
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                              <span style={{ fontSize: '16px', fontWeight: '600', color: t.is_active ? 'var(--text-main)' : 'var(--text-muted)' }}>
                                №{t.table_number}
                              </span>
                              <span style={{ fontSize: '12px', color: 'var(--text-dim)' }}>
                                {{ round: 'круглый', rectangle: 'прямоугольный', cabin: 'кабинка' }[t.shape] || 'квадратный'}
                              </span>
                            </div>

                            <span
                              onClick={() => handleToggleTableActive(t)}
                              style={{
                                cursor: 'pointer',
                                fontSize: '12px',
                                fontWeight: '600',
                                padding: '2px 8px',
                                borderRadius: '8px',
                                backgroundColor: t.is_active ? 'var(--good-soft)' : 'var(--bad-soft)',
                                color: t.is_active ? 'var(--good)' : 'var(--bad)'
                              }}
                              title="Нажмите, чтобы включить/выключить стол"
                            >
                              {t.is_active ? 'Работает' : 'Выключен'}
                            </span>
                          </div>

                          <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                            Гостей: {t.min_capacity}–{t.max_capacity}
                          </div>

                          <div style={{ display: 'flex', gap: '6px', marginTop: '4px', borderTop: '1px solid var(--line)', paddingTop: '8px' }}>
                            <button
                              type="button"
                              onClick={() => handleOpenTableModal({ ...t, zone_id: zone.id })}
                              className="ad-btn outline small" style={{ flex: 1 }}
                            >
                              <Edit2 size={11} />
                              <span>Изменить</span>
                            </button>

                            <button
                              type="button"
                              onClick={() => handleDeleteTable(t.id)}
                              className="ad-icon danger"
                              title="Удалить стол"
                            >
                              <Trash2 size={11} />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              );
            })
          )}
        </div>
      )}

      {/* МОДАЛЬНОЕ ОКНО: СОЗДАНИЕ / РЕДАКТИРОВАНИЕ ЗАЛА */}
      {isZoneModalOpen && (
        <div
          onClick={() => setIsZoneModalOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 150,
            backgroundColor: 'rgba(0, 0, 0, 0.8)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '20px'
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: '100%',
              maxWidth: '460px',
              backgroundColor: 'var(--card)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              padding: '24px',
              color: 'var(--text-main)',
            }}
          >
            <h3 style={{ fontSize: '20px', margin: '0 0 16px' }}>
              {editingZone ? 'Редактировать зал' : 'Добавить новый зал'}
            </h3>

            <form onSubmit={handleSaveZone} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Название зала / зоны *
                </label>
                <input
                  type="text"
                  required
                  placeholder="Например: Панорамная терраса, VIP-зал"
                  value={zoneName}
                  onChange={(e) => setZoneName(e.target.value)}
                  className="ad-input"
                />
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Описание атмосферы
                </label>
                <input
                  type="text"
                  placeholder="Например: живая музыка, вид на ночной город"
                  value={zoneDesc}
                  onChange={(e) => setZoneDesc(e.target.value)}
                  className="ad-input"
                />
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  URL фотографии интерьера зала (для фото-карты)
                </label>
                <input
                  type="url"
                  placeholder="https://images.unsplash.com/..."
                  value={zoneImage}
                  onChange={(e) => setZoneImage(e.target.value)}
                  className="ad-input"
                />
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '6px' }}>
                  {[
                    { name: 'Основной Зал', url: 'https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=1920&q=85' },
                    { name: 'Терраса', url: 'https://images.unsplash.com/photo-1544161515-4ab6ce6db874?auto=format&fit=crop&w=1920&q=85' },
                    { name: 'VIP-Комната', url: 'https://images.unsplash.com/photo-1578474846511-04ba529f0b88?auto=format&fit=crop&w=1920&q=85' },
                    { name: 'Лаунж', url: 'https://images.unsplash.com/photo-1550966871-3ed3cdb5ed0c?auto=format&fit=crop&w=1920&q=85' }
                  ].map((p) => (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => setZoneImage(p.url)}
                      className="ad-btn outline small"
                    >
                      + {p.name}
                    </button>
                  ))}
                </div>
                {zoneImage && (
                  <div style={{ marginTop: '8px', position: 'relative', height: '110px', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--line-strong)' }}>
                    <img src={zoneImage} alt="Превью интерьера" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                  </div>
                )}
              </div>

              {/* Выбор этажа заведения (Полностью динамический ввод) */}
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Номер этажа / Уровень заведения *
                </label>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                  <input
                    type="number"
                    required
                    min="-2"
                    max="99"
                    value={zoneFloor}
                    onChange={(e) => setZoneFloor(parseInt(e.target.value, 10) || 1)}
                    className="ad-input" style={{ width: '100px', textAlign: 'center' }}
                  />
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {/* Кнопки созданных в заведении этажей */}
                    {quickFloorOptions.map((num) => (
                      <button
                        key={num}
                        type="button"
                        onClick={() => setZoneFloor(num)}
                        title={`Выбрать этаж ${num}`}
                        style={{
                          background: Number(zoneFloor) === num ? 'var(--accent-gold)' : 'var(--surface-2)',
                          color: Number(zoneFloor) === num ? 'var(--on-accent)' : 'var(--text-main)',
                          border: Number(zoneFloor) === num ? '1px solid var(--accent-gold)' : '1px solid var(--line-strong)',
                          borderRadius: '8px',
                          padding: '6px 12px',
                          fontSize: '12px',
                          fontWeight: '600',
                          cursor: 'pointer'
                        }}
                      >
                        {num === -1 ? 'Цоколь (-1)' : `${num}F`}
                      </button>
                    ))}

                    {/* Кнопка создания следующего этажа */}
                    {!quickFloorOptions.includes(nextSuggestedFloor) && (
                      <button
                        type="button"
                        onClick={() => setZoneFloor(nextSuggestedFloor)}
                        title={`Задать следующий этаж: ${nextSuggestedFloor}F`}
                        style={{
                          background: Number(zoneFloor) === nextSuggestedFloor ? 'var(--accent-gold)' : 'var(--accent-soft)',
                          color: Number(zoneFloor) === nextSuggestedFloor ? 'var(--on-accent)' : 'var(--accent-gold)',
                          border: '1px solid var(--accent-gold)',
                          borderRadius: '8px',
                          padding: '6px 8px',
                          fontSize: '12px',
                          fontWeight: '600',
                          cursor: 'pointer'
                        }}
                      >
                        + {nextSuggestedFloor}F
                      </button>
                    )}
                  </div>
                </div>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Порядок отображения в фильтрах (0, 1, 2...)
                </label>
                <input
                  type="number"
                  value={zoneOrder}
                  onChange={(e) => setZoneOrder(e.target.value)}
                  className="ad-input"
                />
              </div>

              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <button
                  type="button"
                  onClick={() => setIsZoneModalOpen(false)}
                  className="ad-btn outline" style={{ flex: 1 }}
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="ad-btn primary" style={{ flex: 1 }}
                >
                  Сохранить
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* МОДАЛЬНОЕ ОКНО: СОЗДАНИЕ / РЕДАКТИРОВАНИЕ СТОЛА */}
      {isTableModalOpen && (
        <div
          onClick={() => setIsTableModalOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 150,
            backgroundColor: 'rgba(0, 0, 0, 0.8)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '20px'
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: '100%',
              maxWidth: '520px',
              maxHeight: '90vh',
              overflowY: 'auto',
              backgroundColor: 'var(--card)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              padding: '24px',
              color: 'var(--text-main)',
            }}
          >
            <h3 style={{ fontSize: '20px', margin: '0 0 16px' }}>
              {editingTable ? `Редактировать стол №${editingTable.table_number}` : 'Добавить стол в ресторан'}
            </h3>

            <form onSubmit={handleSaveTable} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Номер / Имя стола *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="Например: 12 или VIP-1"
                    value={tableNumber}
                    onChange={(e) => setTableNumber(e.target.value)}
                    className="ad-input"
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Зал / Зона *
                  </label>
                  <select
                    value={tableZoneId}
                    onChange={(e) => setTableZoneId(e.target.value)}
                    className="ad-input"
                  >
                    {zones.map((z) => (
                      <option key={z.id} value={z.id} style={{ background: 'var(--card)' }}>
                        [{z.floor || 1}F] {z.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Мин. персон
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="30"
                    value={tableMinCap}
                    onChange={(e) => setTableMinCap(e.target.value)}
                    className="ad-input"
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Макс. персон
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="50"
                    value={tableMaxCap}
                    onChange={(e) => setTableMaxCap(e.target.value)}
                    className="ad-input"
                  />
                </div>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Форма стола
                </label>
                <div style={{ display: 'flex', gap: '8px' }}>
                  {[
                    { id: 'square', label: 'Квадратный' },
                    { id: 'round', label: 'Круглый' },
                    { id: 'rectangle', label: 'Прямоугольный' }
                  ].map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setTableShape(s.id)}
                      style={{
                        flex: 1,
                        padding: '8px 8px',
                        borderRadius: '8px',
                        border: tableShape === s.id ? '1px solid var(--accent-gold)' : '1px solid var(--line)',
                        backgroundColor: tableShape === s.id ? 'var(--accent-soft)' : 'var(--surface-1)',
                        color: tableShape === s.id ? 'var(--accent-gold)' : 'var(--text-main)',
                        fontSize: '12px',
                        fontWeight: '500',
                        cursor: 'pointer'
                      }}
                    >
                      {s.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Особенности / Фичи стола */}
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Особенности столика (через запятую)
                </label>
                <input
                  type="text"
                  placeholder="Например: У панорамного окна, Мягкие диваны, У камина"
                  value={tableFeatures}
                  onChange={(e) => setTableFeatures(e.target.value)}
                  className="ad-input"
                />
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '6px' }}>
                  {['У окна', 'Мягкие диваны', 'У камина', 'При свечах', 'Рядом с роялем', 'Тихая зона'].map((tag) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => {
                        const current = tableFeatures ? tableFeatures.split(',').map((s) => s.trim()) : [];
                        if (!current.includes(tag)) {
                          setTableFeatures([...current, tag].join(', '));
                        }
                      }}
                      className="ad-btn outline small"
                    >
                      + {tag}
                    </button>
                  ))}
                </div>
              </div>

              {/* Фото стола / вид с него */}
              <div>
                <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                  Фото стола или вид с этого места (URL)
                </label>
                <input
                  type="url"
                  placeholder="https://images.unsplash.com/..."
                  value={tablePhoto}
                  onChange={(e) => setTablePhoto(e.target.value)}
                  className="ad-input"
                />
                {tablePhoto && (
                  <div style={{ marginTop: '8px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <img src={tablePhoto} alt="Превью вида" style={{ width: '48px', height: '48px', borderRadius: '8px', objectFit: 'cover', border: '1px solid var(--accent-gold)' }} />
                    <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Вид с этого стола отображается гостю при выборе</span>
                  </div>
                )}
              </div>

              {/* Координаты на фото-карте */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Позиция X на фото (%)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.5"
                    value={tablePosX}
                    onChange={(e) => setTablePosX(Number(e.target.value))}
                    className="ad-input"
                  />
                </div>

                <div>
                  <label style={{ display: 'block', fontSize: '12px', color: 'var(--text-muted)', marginBottom: '6px' }}>
                    Позиция Y на фото (%)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.5"
                    value={tablePosY}
                    onChange={(e) => setTablePosY(Number(e.target.value))}
                    className="ad-input"
                  />
                </div>
              </div>

              <div>
                <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', marginTop: '4px' }}>
                  <input
                    type="checkbox"
                    checked={tableIsActive}
                    onChange={(e) => setTableIsActive(e.target.checked)}
                    style={{ width: '18px', height: '18px', accentColor: 'var(--accent-gold)' }}
                  />
                  <span style={{ fontSize: '13px', color: 'var(--text-main)' }}>Стол активен и доступен для онлайн-бронирования</span>
                </label>
              </div>

              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <button
                  type="button"
                  onClick={() => setIsTableModalOpen(false)}
                  className="ad-btn outline" style={{ flex: 1 }}
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="ad-btn primary" style={{ flex: 1 }}
                >
                  Сохранить стол
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
