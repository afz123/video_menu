/** Звонок о новом заказе или вызове: один на кухне и в админке. */
let context = null;

const audio = () => {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (AudioCtx && !context) context = new AudioCtx();
  if (context?.state === 'suspended') context.resume();
  return context;
};

const note = (ctx, frequency, volume, start, length) => {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = 'sine';
  osc.frequency.setValueAtTime(frequency, start);
  gain.gain.setValueAtTime(volume, start);
  gain.gain.exponentialRampToValueAtTime(0.001, start + length);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(start);
  osc.stop(start + length);
};

export const playChime = () => {
  try {
    const ctx = audio();
    if (!ctx) return;
    note(ctx, 587.33, 0.3, ctx.currentTime, 0.5);
    note(ctx, 880, 0.35, ctx.currentTime + 0.12, 0.68);
  } catch (_) { /* без звука остаётся счётчик на экране */ }
};

/** Safari разрешает звук только после касания: готовим его заранее, иначе первый заказ придёт молча. */
export const unlockSoundOnTouch = () => {
  const unlock = () => { try { audio(); } catch (_) { /* звук недоступен */ } };
  window.addEventListener('pointerdown', unlock);
  return () => window.removeEventListener('pointerdown', unlock);
};

/** Номера новых записей. Первая загрузка — уже известное, а не новое. */
export const newIds = (known, rows) => (known ? rows.filter((r) => !known.has(r.id)).map((r) => r.id) : []);
