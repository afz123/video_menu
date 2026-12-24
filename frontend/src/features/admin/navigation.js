/** Разделы боковой панели. Порядок групп и страниц задаёт и то, что откроется сотруднику первым. */
export const NAV_GROUPS = [
  { title: 'Смена', tabs: ['overview', 'pos', 'reservations', 'service_requests', 'delivery', 'my_work'] },
  { title: 'Меню', tabs: ['dishes', 'categories', 'recipes'] },
  { title: 'Деньги и запасы', tabs: ['analytics', 'finance', 'purchasing', 'inventory'] },
  { title: 'Люди', tabs: ['guests', 'team', 'staff', 'audit'] },
  { title: 'Настройки', tabs: ['settings', 'theme', 'ui_config', 'preview', 'licenses'] }
];

/** Раскладывает доступные вкладки по группам. Вкладка без группы не пропадает, а уходит в последнюю. */
export const groupTabs = (tabs) => {
  const known = new Set(NAV_GROUPS.flatMap((group) => group.tabs));
  return NAV_GROUPS
    .map((group, index) => ({
      title: group.title,
      items: [
        ...group.tabs.map((id) => tabs.find((tab) => tab.id === id)).filter(Boolean),
        ...(index === NAV_GROUPS.length - 1 ? tabs.filter((tab) => !known.has(tab.id)) : [])
      ]
    }))
    .filter((group) => group.items.length > 0);
};

export const tabFromHash = (hash) => decodeURIComponent(String(hash || '').replace(/^#/, ''));

/** Запрошенная страница, если она доступна, иначе первая из доступных сотруднику. */
export const resolveTab = (requested, groups) => {
  const ids = groups.flatMap((group) => group.items.map((tab) => tab.id));
  return ids.includes(requested) ? requested : ids[0] || null;
};
