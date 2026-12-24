import React, { useState } from 'react';
import { Button, Card, PageHead, SectionTitle, Switch, notify } from './ui';
import { menuService } from '../../services/menuService';
import { Check } from 'lucide-react';

// 1. ПАКЕТНЫЕ ТАРИФЫ СО СКИДКОЙ
const BUNDLE_TIERS = [
  {
    id: 'tier_start',
    name: 'Старт',
    price: 2000,
    priceStr: '2 000 сомони/мес',
    modules: ['menu'],
    desc: 'Видеоменю, QR-коды столов, языки и стоп-лист'
  },
  {
    id: 'tier_business',
    name: 'Зал',
    price: 3000,
    priceStr: '3 000 сомони/мес',
    modules: ['menu', 'ordering', 'service_dispatch', 'guest_finance'],
    desc: 'Меню, заказы со стола, вызовы в Telegram, деление счёта и чаевые'
  },
  {
    id: 'tier_premium',
    name: 'Полный зал',
    price: 4200,
    priceStr: '4 200 сомони/мес',
    modules: ['menu', 'ordering', 'service_dispatch', 'guest_finance', 'reservations', 'kiosk', 'kds'],
    desc: 'Всё из пакета «Зал», брони столов, уличный экран и экран кухни'
  }
];

// 2. ПОШТУЧНАЯ СЕТКА МОДУЛЕЙ (2000 смн база + 500 смн за каждый доп)
const PACKAGES = [
  {
    id: 'menu',
    name: 'Видеоменю',
    price: 2000,
    priceStr: '2 000 смн/мес',
    desc: 'Видео блюд со звуком, языки гостя, QR-коды и стоп-лист.',
    required: true
  },
  {
    id: 'ordering',
    name: 'Заказ со стола',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Корзина гостя, порядок подачи, прожарка и соусы, отправка заказа на кухню.'
  },
  {
    id: 'service_dispatch',
    name: 'Вызовы персонала',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Вызов официанта и других сотрудников, просьба принести счёт, сообщения в Telegram смены.'
  },
  {
    id: 'guest_finance',
    name: 'Деление счёта и чаевые',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Гости делят счёт поровну или по блюдам, оставляют чаевые. Включает сервисный сбор.'
  },
  {
    id: 'reservations',
    name: 'Брони столов',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Бронь на сайте и с уличного экрана, карта залов, журнал хостес, лимит посадки.'
  },
  {
    id: 'kiosk',
    name: 'Уличный экран',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Витрина для прохожих: видео блюд, бронь, передача меню на телефон.'
  },
  {
    id: 'kds',
    name: 'Экран кухни',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Заказы по цехам, время готовки, звук нового заказа, сигнал официанту о готовности.'
  },
  {
    id: 'pos',
    name: 'Касса и счета',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Счета столов, оплата, скидки, возвраты и кассовые смены.'
  },
  {
    id: 'inventory',
    name: 'Склад, закупки и техкарты',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Поставщики, заявки, накладные, остатки, себестоимость и автостоп блюд.'
  },
  {
    id: 'finance',
    name: 'Финансы',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Счета, расходы, прибыль и убытки, движение денег, долги поставщикам.'
  },
  {
    id: 'analytics',
    name: 'Аналитика и подсказки',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Показатели, роли блюд в меню, скорость кухни и подсказки, что исправить.'
  },
  {
    id: 'staff',
    name: 'Персонал и зарплата',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'График и табель смен, расчёт зарплаты, премии, штрафы, выплаты и чаевые.'
  },
  {
    id: 'loyalty',
    name: 'Гости и бонусы',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'База гостей по телефону, история визитов, начисление и списание бонусов на кассе. Для бонусов нужна касса.'
  },
  {
    id: 'delivery',
    name: 'Доставка и самовывоз',
    price: 500,
    priceStr: '+500 смн/мес',
    desc: 'Заказы из меню и по телефону без стола: подтверждение, кухня, курьер, оплата. Нужна касса.'
  }
];

export const LicenseModuleManager = ({ restaurant, onSaved }) => {
  const [enabledModules, setEnabledModules] = useState(
    restaurant?.enabled_modules || ['menu', 'ordering', 'service_dispatch', 'guest_finance', 'reservations', 'kiosk', 'kds']
  );
  const [isSaving, setIsSaving] = useState(false);
  const [success, setSuccess] = useState(false);

  const toggleModule = (modId) => {
    if (modId === 'menu') return; // Core нельзя выключить
    setEnabledModules((prev) =>
      prev.includes(modId) ? prev.filter((m) => m !== modId) : [...prev, modId]
    );
  };

  const handleSelectAll = () => {
    setEnabledModules(PACKAGES.map((p) => p.id));
  };

  const handleSelectCoreOnly = () => {
    setEnabledModules(['menu']);
  };

  // Расчет стоимости с учетом пакетных скидок
  const calculateTotal = () => {
    // Скидка пакета действует на его состав, модули учёта добавляются поштучно
    const premium = BUNDLE_TIERS.find((t) => t.id === 'tier_premium').modules;
    const bundled = enabledModules.filter((m) => premium.includes(m));
    const addons = (enabledModules.length - bundled.length) * 500;
    const activeCount = bundled.length;
    // Проверяем точное совпадение с пакетными тарифами
    if (activeCount === premium.length) return 4200 + addons; // Пакет Премиум со скидкой
    if (
      activeCount === 4 &&
      ['menu', 'ordering', 'service_dispatch', 'guest_finance'].every((m) => enabledModules.includes(m))
    ) {
      return 3000 + addons; // Пакет Бизнес со скидкой
    }
    if (activeCount === 1 && enabledModules.includes('menu')) {
      return 2000 + addons; // Базовый
    }
    // Поштучный расчет (2000 база + по 500 за каждый включенный)
    const extraCount = enabledModules.filter((m) => m !== 'menu').length;
    return 2000 + extraCount * 500;
  };

  const totalMonthly = calculateTotal();

  const handleApplyTier = (tierModules) => {
    setEnabledModules(tierModules);
  };

  const handleSave = async () => {
    if (!restaurant?.slug) return;
    setIsSaving(true);
    try {
      await menuService.updateRestaurant(restaurant.slug, {
        enabled_modules: enabledModules
      });

      setSuccess(true);
      setTimeout(() => setSuccess(false), 3500);
      if (onSaved) onSaved();
    } catch (err) {
      notify('Ошибка обновления коммерческой лицензии: ' + err.message);
    } finally {
      setIsSaving(false);
    }
  };

  const isActiveTier = (tier) => tier.modules.length === enabledModules.length && tier.modules.every((m) => enabledModules.includes(m));

  return (
    <div className="ad-stack">
      <PageHead actions={(
        <>
          {success && <span className="ad-tag good" role="status">Сохранено</span>}
          <b style={{ fontSize: '16px', fontWeight: 600 }}>{totalMonthly.toLocaleString('ru-RU')} сомони в месяц</b>
          <Button icon={Check} disabled={isSaving} onClick={handleSave}>{isSaving ? 'Сохраняю…' : 'Сохранить'}</Button>
        </>
      )}>
        Выключенный модуль исчезает у гостей и персонала, его данные сохраняются
      </PageHead>

      <Card>
        <SectionTitle hint="Пакет заменяет весь набор модулей, цена со скидкой">Пакеты</SectionTitle>
        {BUNDLE_TIERS.map((tier) => (
          <div key={tier.id} className="ad-toggle">
            <span>{tier.name}<small>{tier.desc}</small></span>
            <b style={{ fontWeight: 500, whiteSpace: 'nowrap' }}>{tier.priceStr}</b>
            <Button size="sm" variant="outline" disabled={isActiveTier(tier)} onClick={() => handleApplyTier(tier.modules)}>
              {isActiveTier(tier) ? 'Выбран' : 'Выбрать'}
            </Button>
          </div>
        ))}
      </Card>

      <Card>
        <div className="ad-head" style={{ marginBottom: '8px' }}>
          <div className="ad-section" style={{ margin: 0 }}>
            <h3>Модули</h3>
            <p>Включено {enabledModules.length} из {PACKAGES.length}</p>
          </div>
          <div className="ad-row">
            <Button size="sm" variant="outline" onClick={handleSelectAll}>Включить все</Button>
            <Button size="sm" variant="outline" onClick={handleSelectCoreOnly}>Только меню</Button>
          </div>
        </div>
        <div className="ad-toggles">
          {PACKAGES.map((pkg) => (
            <div key={pkg.id} className="ad-toggle">
              <span>{pkg.name}<small>{pkg.desc}</small></span>
              <small style={{ whiteSpace: 'nowrap' }}>{pkg.priceStr}</small>
              <Switch on={enabledModules.includes(pkg.id)} disabled={pkg.required} onChange={() => toggleModule(pkg.id)} label={pkg.name} />
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
};
