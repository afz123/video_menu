import React, { createContext, useContext, useMemo, useCallback } from 'react';

export const MODULES = {
  MENU: 'menu',
  ORDERING: 'ordering',
  SERVICE_DISPATCH: 'service_dispatch',
  GUEST_FINANCE: 'guest_finance',
  RESERVATIONS: 'reservations',
  KIOSK: 'kiosk',
  KDS: 'kds',
  POS: 'pos',
  INVENTORY: 'inventory',
  FINANCE: 'finance',
  ANALYTICS: 'analytics',
  STAFF: 'staff',
  LOYALTY: 'loyalty',
  DELIVERY: 'delivery'
};

// Набор ресторана, у которого список модулей не задан. Как DEFAULT_MODULES в licensing.py:
// модули учёта подключаются только явно.
const OPT_IN_MODULES = [MODULES.POS, MODULES.INVENTORY, MODULES.FINANCE, MODULES.ANALYTICS,
  MODULES.STAFF, MODULES.LOYALTY, MODULES.DELIVERY];
export const DEFAULT_MODULES = Object.values(MODULES).filter((m) => !OPT_IN_MODULES.includes(m));

const ModuleContext = createContext({
  hasModule: () => true,
  enabledModules: DEFAULT_MODULES
});

export const ModuleProvider = ({ enabledModules = DEFAULT_MODULES, children }) => {
  const modulesSet = useMemo(() => {
    const list = Array.isArray(enabledModules) ? enabledModules : DEFAULT_MODULES;
    const set = new Set(list);
    set.add(MODULES.MENU); // Core модуль menu всегда активен
    return set;
  }, [enabledModules]);

  const hasModule = useCallback((moduleKey) => {
    if (moduleKey === MODULES.MENU) return true;
    return modulesSet.has(moduleKey);
  }, [modulesSet]);

  const value = useMemo(() => ({
    hasModule,
    enabledModules: Array.from(modulesSet)
  }), [hasModule, modulesSet]);

  return (
    <ModuleContext.Provider value={value}>
      {children}
    </ModuleContext.Provider>
  );
};

export const useModules = () => useContext(ModuleContext);
