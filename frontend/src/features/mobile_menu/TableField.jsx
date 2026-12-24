import React, { useState } from 'react';
import { QrCode } from 'lucide-react';
import { useLanguage } from '../../context/LanguageContext';
import { useUI } from '../../context/UIConfigContext';
import { tableMode } from './menuRules';
import './guest.css';

/** Номер стола в корзине, вызове и шапке. Что можно сделать, решает правило ресторана service_bar.table_check. */
export const TableField = ({ tableNumber, signature, table, onChange, availableTables = [] }) => {
  const { say } = useLanguage();
  const ui = useUI();
  const [editing, setEditing] = useState(false);
  const mode = tableMode({ tableNumber, signature, tableCheck: ui?.service_bar?.table_check, editing });

  if (mode === 'scan') return <p className="gs-card gs-note warn" role="status">{say('Отсканируйте QR-код на столе: так заказ придёт за ваш стол.')}</p>;
  if (mode === 'locked') {
    return (
      <div className="gs-card" style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '15px' }}>
          <QrCode size={18} color="var(--accent-gold)" />{say('Стол №{n}', { n: table })}
        </span>
        {ui?.service_bar?.table_check === 'signed'
          ? <small style={{ color: 'var(--text-muted)' }}>{say('Пересели? Отсканируйте QR на новом столе')}</small>
          : <button type="button" className="gs-chip" onClick={() => setEditing(true)}>{say('Изменить')}</button>}
      </div>
    );
  }
  return (
    <div className="gs-label">
      <label className="gs-label">{say('Номер вашего стола')}
        <input className="gs-input" value={table} maxLength={16} autoComplete="off" placeholder={say('Например, 12')} onChange={(e) => onChange(e.target.value)} />
      </label>
      {availableTables.length > 0 && (
        <div className="gs-chips" style={{ maxHeight: '104px', overflowY: 'auto' }}>
          {availableTables.map((n) => <button key={n} type="button" className="gs-chip" aria-pressed={table === n} onClick={() => onChange(n)}>{n}</button>)}
        </div>
      )}
    </div>
  );
};
