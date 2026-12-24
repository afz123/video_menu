import React, { useState } from 'react';
import { Star } from 'lucide-react';
import { useLanguage } from '../../context/LanguageContext';
import { menuService } from '../../services/menuService';
import './guest.css';

const LOW_SCORE = 3;

/** Оценка визита отдельно от запроса счёта: счёт часто просят у официанта вслух. */
export const VisitRating = ({ restaurantSlug, guestSessionId }) => {
  const { say } = useLanguage();
  const [score, setScore] = useState(null);
  const [comment, setComment] = useState('');
  const [state, setState] = useState({ busy: false, sent: false, error: null });
  const send = async () => {
    setState({ busy: true, sent: false, error: null });
    try {
      await menuService.rateVisit(restaurantSlug, { guest_session_id: guestSessionId, score, comment: comment.trim() || null });
      setState({ busy: false, sent: true, error: null });
    } catch (e) {
      setState({ busy: false, sent: false, error: e.message });
    }
  };
  if (state.sent) return <p className="gs-card gs-note" role="status">{say('Спасибо, оценка у управляющего.')}</p>;
  return (
    <section className="gs-card">
      <h3>{say('Как прошёл визит')}</h3>
      <div className="gs-stars">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" aria-pressed={n <= score} aria-label={say('{n} из 5', { n })} onClick={() => setScore(n)}>
            <Star size={22} fill={n <= score ? 'currentColor' : 'none'} />
          </button>
        ))}
      </div>
      {score !== null && <>
        <input className="gs-input" value={comment} maxLength={500} onChange={(e) => setComment(e.target.value)}
          placeholder={say(score <= LOW_SCORE ? 'Что было не так' : 'Что понравилось')} aria-label={say('Комментарий')} />
        <button type="button" className="gs-btn main" disabled={state.busy} onClick={send}>{say('Отправить оценку')}</button>
      </>}
      {state.error && <p className="gs-note bad" role="alert">{state.error}</p>}
    </section>
  );
};
