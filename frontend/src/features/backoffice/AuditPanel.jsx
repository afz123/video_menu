import React, { useEffect, useMemo, useState } from 'react';
import { backofficeService } from '../../services/backofficeService';
import { formatDateTime, formatMoney } from './format';
import { Button, DataTable, Field, Input, Note, Panel, Select, useAction, usePeriod, useRemote } from './shared';

/** Кто делал скидки, отмены и возвраты, менял цены, права и настройки. */
export const AuditPanel = ({ slug, currency }) => {
  const svc = useMemo(() => backofficeService(slug), [slug]);
  const { from, to, control } = usePeriod('week');
  const [action, setAction] = useState('');
  const [text, setText] = useState('');
  const [search, setSearch] = useState('');
  const [more, setMore] = useState({ rows: [], has_more: null });
  useEffect(() => {
    const timer = setTimeout(() => setSearch(text), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const query = { from, to, action, search };
  const { data, error } = useRemote(() => svc.audit(query), [svc, from, to, action, search]);
  const { busy, note, run } = useAction();
  useEffect(() => setMore({ rows: [], has_more: null }), [data]);
  const rows = [...(data?.rows || []), ...more.rows];

  return (
    <div className="bo">
      {control}
      <Panel>
        <div className="bo-row" style={{ alignItems: 'flex-end', marginBottom: 12 }}>
          <Field label="Действие"><Select value={action} onChange={setAction} placeholder="Все"
            options={(data?.actions || []).map((a) => ({ value: a.id, label: a.label }))} /></Field>
          <Field label="Сотрудник, стол или блюдо"><Input value={text} onChange={setText} /></Field>
        </div>
        <Note note={note} error={error} />
        <DataTable rows={rows} empty="За этот период действий не было" columns={[
          { title: 'Когда', render: (r) => formatDateTime(r.at) },
          { title: 'Кто', render: (r) => r.user },
          { title: 'Действие', render: (r) => r.action },
          { title: 'Что', render: (r) => <>{r.text}{r.reason && <div className="bo-hint">{r.reason}</div>}</> },
          { title: 'Сумма', num: true, render: (r) => (r.amount === null ? '' : formatMoney(r.amount, currency)) }
        ]} />
        {(more.has_more ?? data?.has_more) && (
          <Button disabled={busy} onClick={() => run(async () => {
            const page = await svc.audit({ ...query, before: rows[rows.length - 1].id });
            setMore((m) => ({ rows: [...m.rows, ...page.rows], has_more: page.has_more }));
          })}>Показать ещё</Button>
        )}
      </Panel>
    </div>
  );
};
