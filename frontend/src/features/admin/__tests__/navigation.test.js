import { describe, expect, it } from 'vitest';
import { groupTabs, resolveTab, tabFromHash } from '../navigation';

const tabs = (...ids) => ids.map((id) => ({ id, label: id }));

describe('боковая панель', () => {
  it('пустые группы не показываются, порядок не зависит от порядка вкладок', () => {
    const groups = groupTabs(tabs('settings', 'dishes', 'pos'));
    expect(groups.map((g) => g.title)).toEqual(['Смена', 'Меню', 'Настройки']);
    expect(groups[0].items[0].id).toBe('pos');
  });

  it('новая вкладка без группы остаётся видимой', () => {
    expect(groupTabs(tabs('pos', 'brand_new')).at(-1).items.map((t) => t.id)).toEqual(['brand_new']);
  });

  it('официанту первой открывается касса, а не список блюд', () => {
    expect(resolveTab('', groupTabs(tabs('dishes', 'pos', 'service_requests', 'preview')))).toBe('pos');
  });

  it('закрытая правами страница из адреса не открывается', () => {
    const groups = groupTabs(tabs('dishes', 'pos'));
    expect(resolveTab(tabFromHash('#finance'), groups)).toBe('pos');
    expect(resolveTab(tabFromHash('#dishes'), groups)).toBe('dishes');
    expect(resolveTab('pos', [])).toBe(null);
  });
});
