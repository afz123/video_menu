/** Правила конструктора без разметки. level: item — считаем по блюдам, order — по счетам целиком. */
export const levelOf = (fields, dimensions) =>
  (dimensions.some((id) => fields.dimensions.find((d) => d.id === id)?.level === 'item') ? 'item' : 'order');

/** Показатели, которые есть у такой разбивки. Чаевые или гостей на блюдо не разделить. */
export const metricsFor = (fields, dimensions) => {
  const level = levelOf(fields, dimensions);
  return fields.metrics.filter((m) => m.levels.includes(level));
};

/** Сменили разбивку: недоступные показатели уходят, пустым отчёт не остаётся. */
export const keepMetrics = (fields, dimensions, metrics) => {
  const allowed = metricsFor(fields, dimensions).map((m) => m.id);
  const kept = metrics.filter((id) => allowed.includes(id));
  return kept.length ? kept : allowed.slice(0, 1);
};
