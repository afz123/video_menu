import React, { useState, useMemo, useEffect } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { Button, Card, SectionTitle, Segments } from './ui';
import { menuService } from '../../services/menuService';
import { Printer, ExternalLink, Copy, Check, Info, UtensilsCrossed } from 'lucide-react';

export const TableQrGenerator = ({ restaurant, availableTables = [] }) => {
  const dynamicTables = useMemo(() => {
    if (availableTables && availableTables.length > 0) return availableTables;
    if (restaurant?.available_tables && restaurant.available_tables.length > 0) return restaurant.available_tables;
    return [];
  }, [availableTables, restaurant]);

  const [tableCount, setTableCount] = useState(15);
  const [mode, setMode] = useState(() => (dynamicTables.length > 0 ? 'active' : 'range')); // 'active' | 'range' | 'custom'
  const [customTablesStr, setCustomTablesStr] = useState('1, 2, 3, 4, 5, 6, 7, 8, 9, 10, VIP-1, VIP-2, Терраса-1, Терраса-2');
  const [copiedTable, setCopiedTable] = useState(null);
  const [signaturesMap, setSignaturesMap] = useState({});
  const [signError, setSignError] = useState(null);

  useEffect(() => {
    if (dynamicTables.length > 0 && mode !== 'custom') {
      setMode('active');
    }
  }, [dynamicTables.length]);

  const slug = restaurant?.slug || 'menu';
  const restaurantName = restaurant?.name || 'ASR Maison Royale';

  // Base mobile menu URL with customizable public domain/IP
  const [customDomain, setCustomDomain] = useState(() => {
    if (typeof window !== 'undefined') {
      const saved = localStorage.getItem(`qr_custom_domain_${slug}`);
      if (saved) return saved;
      return window.location.origin;
    }
    return 'http://localhost:3033';
  });

  const handleDomainChange = (val) => {
    setCustomDomain(val);
    if (typeof window !== 'undefined') {
      localStorage.setItem(`qr_custom_domain_${slug}`, val);
    }
  };

  const cleanBase = (customDomain || '').trim().replace(/\/+$/, '');
  const baseUrl = cleanBase ? `${cleanBase}/menu/${slug}` : `http://localhost:3033/menu/${slug}`;
  const isLocalhost = cleanBase.includes('localhost') || cleanBase.includes('127.0.0.1');

  // Compute table list
  const tables = useMemo(() => {
    if (mode === 'active') {
      return dynamicTables.length > 0 ? dynamicTables : ['1', '2', '3'];
    }
    if (mode === 'range') {
      const count = Math.max(1, Math.min(100, parseInt(tableCount, 10) || 1));
      return Array.from({ length: count }, (_, i) => String(i + 1));
    } else {
      return customTablesStr
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
    }
  }, [mode, dynamicTables, tableCount, customTablesStr]);

  // Fetch HMAC digital signatures from backend for anti-spoofing
  useEffect(() => {
    let isSubscribed = true;
    // Диапазон сервер нумерует сам; реальные и свои столы (VIP-1, Терраса-2) передаём по именам
    const tablesParam = mode === 'range' ? '' : tables.join(',');
    menuService.getTableSignatures(slug, tables.length, tablesParam)
      .then((res) => {
        if (!isSubscribed || !Array.isArray(res)) return;
        const map = {};
        res.forEach((item) => {
          map[item.table_number] = item.signature;
        });
        setSignaturesMap(map);
        setSignError(null);
      })
      .catch((err) => {
        if (!isSubscribed) return;
        setSignaturesMap({});
        setSignError(err.message);
      });
    return () => { isSubscribed = false; };
  }, [slug, mode, tables]);

  const getTableUrl = (tableNum) => {
    const sig = signaturesMap[tableNum];
    const signParam = sig ? `&sign=${encodeURIComponent(sig)}` : '';
    return `${baseUrl}?table=${encodeURIComponent(tableNum)}${signParam}`;
  };

  const handleCopy = (tableNum) => {
    const url = getTableUrl(tableNum);
    if (navigator.clipboard) {
      navigator.clipboard.writeText(url);
      setCopiedTable(tableNum);
      setTimeout(() => setCopiedTable(null), 2000);
    }
  };

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="table-qr-generator">
      {/* Print styles for physical table tents */}
      <style>{`
        @media print {
          body * {
            visibility: hidden;
          }
          .print-area, .print-area * {
            visibility: visible;
          }
          .print-area {
            position: absolute;
            left: 0;
            top: 0;
            width: 100%;
            background: #ffffff !important;
            color: #000000 !important;
            display: grid !important;
            grid-template-columns: repeat(2, 1fr) !important;
            gap: 20px !important;
            padding: 20px !important;
          }
          .print-card {
            border: 2px dashed #333333 !important;
            border-radius: 16px !important;
            padding: 24px !important;
            text-align: center !important;
            page-break-inside: avoid !important;
            background: #ffffff !important;
            color: #000000 !important;
            box-shadow: none !important;
          }
          .no-print {
            display: none !important;
          }
        }
      `}</style>

      {/* Screen View Controls (Hidden when printing) */}
      <div className="no-print" style={{ marginBottom: '24px' }}>
        <Card style={{ padding: '24px', marginBottom: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '20px' }}>
            <div>
              <SectionTitle hint="Гость сканирует код, и номер стола определяется сам">QR-коды столов</SectionTitle>
            </div>

            <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
              <Button
                variant="primary"
                size="md"
                icon={Printer}
                onClick={handlePrint}
                disabled={Boolean(signError)}
              >
                Напечатать {tables.length}
              </Button>
            </div>
          </div>

          {signError && (
            <p role="alert" style={{ marginTop: '12px', fontSize: '13px', color: 'var(--bad)' }}>
              Не удалось получить подписи столов: {signError}. Не печатайте эти QR-коды, войдите заново и обновите страницу.
            </p>
          )}

          <div style={{ height: '1px', background: 'var(--surface-2)', margin: '20px 0' }} />

          {/* Configuration Form */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '20px', alignItems: 'flex-end' }}>
            <div>
              <Segments label="Какие столы печатать" value={mode} onChange={setMode} items={[
                ...(dynamicTables.length > 0 ? [{ id: 'active', label: 'Столы заведения', count: dynamicTables.length }] : []),
                { id: 'range', label: 'По порядку' },
                { id: 'custom', label: 'Свой список' }
              ]} />
            </div>

            {mode === 'range' ? (
              <div>
                <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  Количество столов
                </label>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                  <input
                    type="number"
                    min="1"
                    max="100"
                    value={tableCount}
                    onChange={(e) => setTableCount(e.target.value)}
                    className="ad-input" style={{ flex: 1 }}
                  />
                  <div style={{ display: 'flex', gap: '4px' }}>
                    {[10, 20, 30].map((num) => (
                      <button
                        key={num}
                        type="button"
                        onClick={() => setTableCount(num)}
                        className="ad-btn outline small"
                      >
                        {num}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : mode === 'custom' && (
              <div>
                <label style={{ display: 'block', fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', marginBottom: '8px' }}>
                  Номера столов через запятую
                </label>
                <input
                  type="text"
                  value={customTablesStr}
                  onChange={(e) => setCustomTablesStr(e.target.value)}
                  placeholder="1, 2, 3, VIP-1, VIP-2, Терраса-1"
                  className="ad-input"
                />
              </div>
            )}
          </div>

          {/* Public Base URL / Network IP configuration */}
          <div style={{ marginTop: '20px', paddingTop: '16px', borderTop: '1px solid var(--line)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
              <label style={{ fontSize: '12px', fontWeight: '500', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <span>Адрес сайта в QR-кодах</span>
              </label>
              {typeof window !== 'undefined' && (
                <button
                  type="button"
                  onClick={() => handleDomainChange(window.location.origin)}
                  className="ad-btn outline small"
                >
                  Вернуть текущий адрес
                </button>
              )}
            </div>
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <input
                type="text"
                value={customDomain}
                onChange={(e) => handleDomainChange(e.target.value)}
                placeholder="https://menu.myelegantrestaurant.com или http://192.168.1.50:3033"
                className="ad-input" style={{ flex: '1 1 320px', fontFamily: 'monospace' }}
              />
              <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                Ссылка стола 1: <code style={{ color: 'var(--accent-gold)' }}>{baseUrl}?table=1</code>
              </span>
            </div>

            {isLocalhost && (
              <div
                style={{
                  marginTop: '8px',
                  backgroundColor: 'var(--warn-soft)',
                  border: '1px solid var(--warn-line)',
                  borderRadius: '8px',
                  padding: '8px 12px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  fontSize: '12px',
                  color: 'var(--warn)'
                }}
              >
                <Info size={16} style={{ flexShrink: 0 }} />
                <span>
                  Адрес localhost открывается только на этом компьютере. Укажите домен или IP-адрес сервера в сети заведения, например <code>http://192.168.1.50:3033</code>
                </span>
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* Grid of Table QR Cards (Visible on screen and styled for print) */}
      <div
        className="print-area"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
          gap: '24px'
        }}
      >
        {tables.map((tableNum) => {
          const tableUrl = getTableUrl(tableNum);
          const isCopied = copiedTable === tableNum;

          return (
            <div
              key={tableNum}
              className="print-card"
              style={{
                backgroundColor: 'var(--card)',
                border: '1px solid var(--line-strong)',
                borderRadius: '8px',
                padding: '24px',
                textAlign: 'center',
                position: 'relative',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                transition: 'transform 0.2s ease, border-color 0.2s ease'
              }}
            >
              {/* Header on tent */}
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px', color: 'var(--accent-gold)', marginBottom: '6px' }}>
                  <UtensilsCrossed size={16} />
                  <span style={{ fontSize: '12px', fontWeight: '600' }}>
                    {restaurantName}
                  </span>
                </div>

                <div
                  style={{
                    fontSize: '20px',
                    fontWeight: '600',
                    color: 'var(--text-main)',
                    margin: '4px 0 12px 0',
                  }}
                >
                  Стол <span style={{ color: 'var(--accent-gold)' }}>№{tableNum}</span>
                </div>

                {/* QR Code with white background for maximum contrast & scannability */}
                <div
                  style={{
                    display: 'inline-block',
                    background: '#ffffff',
                    padding: '12px',
                    borderRadius: '12px',
                    marginBottom: '12px'
                  }}
                >
                  <QRCodeSVG
                    value={tableUrl}
                    size={160}
                    level="H"
                    includeMargin={false}
                  />
                </div>

                <div style={{ fontSize: '12px', fontWeight: '500', color: 'var(--text-main)', marginBottom: '4px' }}>
                  Наведите камеру телефона
                </div>
                <div style={{ fontSize: '12px', color: 'var(--text-muted)', lineHeight: '1.4', marginBottom: '16px' }}>
                  Меню, заказ, вызов официанта и счёт
                </div>
              </div>

              {/* Action buttons (Screen Only) */}
              <div className="no-print" style={{ display: 'flex', gap: '8px', paddingTop: '12px', borderTop: '1px solid var(--line)' }}>
                <a
                  href={tableUrl}
                  target="_blank"
                  rel="noreferrer"
                  style={{ flex: 1, textDecoration: 'none' }}
                >
                  <button
                    type="button"
                    className="ad-btn outline small" style={{ width: '100%' }}
                  >
                    <ExternalLink size={13} />
                    <span>Открыть</span>
                  </button>
                </a>

                <button
                  type="button"
                  onClick={() => handleCopy(tableNum)}
                  style={{
                    background: isCopied ? 'var(--good-soft)' : 'var(--surface-2)',
                    border: isCopied ? '1px solid var(--good)' : '1px solid var(--line-strong)',
                    color: isCopied ? 'var(--good)' : 'var(--text-main)',
                    borderRadius: '8px',
                    padding: '8px 12px',
                    fontSize: '12px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '4px'
                  }}
                  title="Скопировать ссылку для стола"
                >
                  {isCopied ? <Check size={14} /> : <Copy size={14} />}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
