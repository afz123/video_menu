import { describe, expect, it } from 'vitest';
import { BACKOFFICE_TABS, canOpen } from '../index';
import { DEFAULT_MODULES } from '../../../context/ModuleContext';
import { DEFAULT_UI_CONFIG } from '../../../context/UIConfigContext';

const visible = (role, permissions) => BACKOFFICE_TABS.filter((t) => canOpen(t, role, permissions)).map((t) => t.id);

describe('Доступ к вкладкам учёта', () => {
  it('управляющий видит всё, официант только кассу', () => {
    expect(visible('manager', [])).toHaveLength(BACKOFFICE_TABS.length);
    expect(visible('waiter', ['view_menu', 'operate_pos'])).toEqual(['pos']);
    expect(visible('chef', ['manage_inventory'])).toEqual(['inventory', 'recipes']);
    expect(visible('waiter', null)).toEqual([]);
  });
  it('платные модули учёта не включаются сами, если список модулей пуст', () => {
    expect(DEFAULT_MODULES).toHaveLength(7);
    // «Обзор» и журнал действий входят в ядро: они нужны и тем, кто учёт не подключил
    BACKOFFICE_TABS.filter((t) => !['overview', 'audit'].includes(t.id)).forEach((t) => expect(DEFAULT_MODULES).not.toContain(t.module));
  });
  it('у каждой вкладки есть флаг конструктора интерфейса', () => {
    BACKOFFICE_TABS.forEach((t) => expect(DEFAULT_UI_CONFIG.admin_tabs[t.flag]).toBe(true));
  });
});
