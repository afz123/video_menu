import React, { useEffect, useRef } from 'react';
import { ChefHat, KeyRound, LogOut, Plus, Sliders, Smartphone, Tv } from 'lucide-react';

const icon = { size: 18, strokeWidth: 1.5, 'aria-hidden': true };

export const AdminSidebar = ({
  groups, activeTab, onOpenTab, restaurant, restaurants, slug, onSelectSlug, onAddBranch,
  showKiosk, showKds, showRescue, onLogout, onPassword, isOpen, onClose
}) => {
  const navRef = useRef(null);

  // Открытый раздел всегда виден в панели, даже если список длиннее экрана
  useEffect(() => {
    navRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest' });
  }, [activeTab, isOpen]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  // Экран кухни получает вход сотрудника (opener) и не просит пароль снова. Меню и киоск видят гости: им вход не передаём
  const screens = [
    { href: `/menu/${slug}`, label: 'Меню гостя', Icon: Smartphone, visible: true },
    { href: `/kds/${slug}`, label: 'Экран кухни', Icon: ChefHat, visible: showKds, rel: 'opener' },
    { href: `/kiosk/${slug}`, label: 'Уличный экран', Icon: Tv, visible: showKiosk }
  ].filter((screen) => screen.visible);

  return (
    <>
      {isOpen && <button type="button" className="ad-veil" aria-label="Закрыть меню" onClick={onClose} />}
      <aside className={`ad-rail no-print${isOpen ? ' open' : ''}`} id="admin-nav">
        <div className="ad-place">
          {restaurants.length > 1 ? (
            <select value={slug} onChange={(e) => onSelectSlug(e.target.value)} aria-label="Заведение">
              {restaurants.map((r) => <option key={r.slug} value={r.slug}>{r.name}</option>)}
            </select>
          ) : <b>{restaurant?.name || 'Заведение'}</b>}
          {onAddBranch && (
            <button type="button" className="ad-icon" onClick={onAddBranch} title="Добавить заведение" aria-label="Добавить заведение">
              <Plus {...icon} />
            </button>
          )}
        </div>

        <nav ref={navRef} className="ad-nav" aria-label="Разделы админки">
          {groups.map((group) => (
            <section key={group.title}>
              <h2>{group.title}</h2>
              {group.items.map(({ id, label, icon: Icon, count, highlight }) => (
                <button key={id} type="button" data-tab={id} className="ad-link"
                  aria-current={activeTab === id ? 'page' : undefined} onClick={() => onOpenTab(id)}>
                  <Icon {...icon} />
                  <span>{label}</span>
                  {count > 0 && <small className={highlight ? 'new' : undefined}>{count}</small>}
                </button>
              ))}
            </section>
          ))}
          <section>
            <h2>Экраны</h2>
            {screens.map(({ href, label, Icon, rel = 'noreferrer' }) => (
              <a key={href} href={href} target="_blank" rel={rel} className="ad-link"><Icon {...icon} /><span>{label}</span></a>
            ))}
          </section>
        </nav>

        <div className="ad-foot">
          {showRescue && (
            <button type="button" className="ad-link" onClick={() => onOpenTab('ui_config')}
              title="Аварийный доступ к конструктору интерфейса">
              <Sliders {...icon} /><span>Конструктор (SOS)</span>
            </button>
          )}
          {onPassword && <button type="button" className="ad-link" onClick={onPassword}><KeyRound {...icon} /><span>Сменить пароль</span></button>}
          <button type="button" className="ad-link" onClick={onLogout}><LogOut {...icon} /><span>Выйти</span></button>
        </div>
      </aside>
    </>
  );
};
