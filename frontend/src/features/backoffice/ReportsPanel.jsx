import React, { useEffect, useState } from 'react';
import { formatDateTime } from './format';
import { Button, Field, Input, Note, Panel, useAction, useRemote } from './shared';

/** Разметка Telegram превращается в обычный текст: вставлять чужой HTML в страницу незачем. */
const plain = (html) => new DOMParser().parseFromString(html, 'text/html').body.textContent;

export const ReportsPanel = ({ svc, modules }) => {
  const remote = useRemote(() => svc.reportSettings(), [svc]);
  const [form, setForm] = useState(null);
  const [preview, setPreview] = useState(null);
  useEffect(() => { if (remote.data) setForm(remote.data); }, [remote.data]);
  const { busy, note, run } = useAction();
  if (!form) return <Note error={remote.error} />;
  const set = (key) => (v) => setForm({ ...form, [key]: v });
  const check = (key, label) => <label className="bo-check"><input type="checkbox" checked={form[key]} onChange={(e) => set(key)(e.target.checked)} />{label}</label>;
  const save = async () => {
    const saved = await svc.saveReportSettings({
      is_enabled: form.is_enabled, chat_id: form.chat_id || null, kitchen_chat_id: form.kitchen_chat_id || null, send_time: form.send_time,
      weekly: form.weekly, monthly: form.monthly, alerts_enabled: form.alerts_enabled, skip_modules: form.skip_modules
    });
    setForm(saved);
    return saved;
  };
  const target = (id, title, chat) => (
    <div className="bo-row">
      <Button disabled={busy} onClick={() => run(async () => { const r = await svc.previewReport(id); setPreview({ title, text: r.messages.map(plain).join('\n\n') }); })}>Посмотреть: {title}</Button>
      <Button disabled={busy || !chat || !form.has_bot} onClick={() => run(async () => { await save(); await svc.sendReport(id); }, 'Отправлено. Проверьте Telegram')}>Отправить сейчас</Button>
    </div>
  );
  return (
    <>
      <Note error={remote.error} note={note} />
      {!form.has_bot && <Note note={{ ok: false, text: 'Сначала подключите бота: токен указывается в настройках ресторана, раздел Telegram.' }} />}
      {form.last_error && <Note note={{ ok: false, text: `Последняя отправка не удалась: ${form.last_error}` }} />}
      <Panel title="Отчёты и оповещения в Telegram">
        <div className="bo" style={{ gap: 14 }}>
          {check('is_enabled', 'Отправлять отчёты')}
          <p className="bo-hint">Напишите своему боту команду /start: он пришлёт номер чата. Для группы сначала добавьте туда бота. Чат официантов не подойдёт: в отчётах выручка и прибыль.</p>
          <div className="bo-row" style={{ alignItems: 'flex-end' }}>
            <Field label="Чат владельца"><Input value={form.chat_id} placeholder="123456789" onChange={set('chat_id')} /></Field>
            <Field label="Чат кухни, без денег"><Input value={form.kitchen_chat_id} placeholder="Необязательно" onChange={set('kitchen_chat_id')} /></Field>
            <Field label="Время отправки"><Input type="time" value={form.send_time} onChange={set('send_time')} /></Field>
          </div>
          <div className="bo-row">
            {check('weekly', 'Итоги недели по понедельникам')}{check('monthly', 'Итоги месяца первого числа')}
            {check('alerts_enabled', 'Срочное сразу: закрытие смены, возврат, нехватка продуктов, опоздание поставки')}
          </div>
          <p className="bo-hint">Какие модули включать в отчёт</p>
          <div className="bo-row">{modules.filter((m) => m.enabled).map((m) => (
            <label className="bo-check" key={m.id}><input type="checkbox" checked={!form.skip_modules.includes(m.id)}
              onChange={(e) => set('skip_modules')(e.target.checked ? form.skip_modules.filter((x) => x !== m.id) : [...form.skip_modules, m.id])} />{m.title}</label>))}</div>
          <div className="bo-row">
            <Button kind="primary" disabled={busy || !form.send_time} onClick={() => run(save, 'Сохранено')}>Сохранить</Button>
            {form.last_sent_at && <span className="bo-hint">Последний отчёт: {formatDateTime(form.last_sent_at)}</span>}
          </div>
        </div>
      </Panel>
      <Panel title="Проверить">
        <div className="bo" style={{ gap: 12 }}>
          {target('owner', 'отчёт владельцу', form.chat_id)}
          {target('kitchen', 'сводка кухни', form.kitchen_chat_id)}
          <p className="bo-hint">В чате владельца бот понимает команды: /report показывает сегодняшний день, /week — последние 7 дней.</p>
          {preview && <pre className="bo-message" aria-label={preview.title}>{preview.text}</pre>}
        </div>
      </Panel>
    </>
  );
};
