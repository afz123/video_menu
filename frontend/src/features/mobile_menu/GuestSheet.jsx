import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import { useLanguage } from '../../context/LanguageContext';
import './guest.css';

/** Окно снизу экрана: закрывается крестиком, касанием мимо и клавишей Escape. */
export const GuestSheet = ({ title, onClose, tall = false, children }) => {
  const { say } = useLanguage();
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="gs-veil" onClick={onClose}>
      <div className={`gs-sheet${tall ? ' tall' : ''}`} role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="gs-head">
          <h2>{title}</h2>
          <button type="button" className="gs-icon" onClick={onClose} aria-label={say('Закрыть')}><X size={20} /></button>
        </div>
        {children}
      </div>
    </div>
  );
};
