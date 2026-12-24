import React from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { ExternalLink } from 'lucide-react';
import { TableQrGenerator } from './TableQrGenerator';
import { Card, SectionTitle } from './ui';

const ScreenCard = ({ title, hint, url, rel = 'noreferrer', children }) => (
  <Card>
    <SectionTitle hint={hint}>{title}</SectionTitle>
    {children}
    <div className="ad-sub" style={{ margin: '12px 0', overflowWrap: 'anywhere' }}>{url}</div>
    <a href={url} target="_blank" rel={rel} className="ad-btn outline" style={{ textDecoration: 'none' }}>
      <ExternalLink size={16} strokeWidth={1.5} aria-hidden="true" />Открыть
    </a>
  </Card>
);

export const LinksPanel = ({ restaurant, slug, showKiosk, showKds }) => {
  const url = (screen) => `${window.location.origin}/${screen}/${slug}`;
  return (
    <div className="ad-stack">
      <div className="no-print" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: '16px', alignItems: 'start' }}>
        <ScreenCard title="Меню гостя" hint="Общая ссылка без номера стола: для входа, рекламы и соцсетей" url={url('menu')}>
          <div style={{ display: 'inline-block', padding: '12px', background: '#fff', borderRadius: '8px' }}>
            <QRCodeSVG value={url('menu')} size={128} level="H" />
          </div>
        </ScreenCard>
        {showKds && <ScreenCard title="Экран кухни" hint="Планшет на раздаче, в цехе или на баре" url={url('kds')} rel="opener" />}
        {showKiosk && <ScreenCard title="Уличный экран" hint="Сенсорная витрина или планшет у входа" url={url('kiosk')} />}
      </div>
      <TableQrGenerator restaurant={restaurant} availableTables={restaurant?.available_tables || []} />
    </div>
  );
};
