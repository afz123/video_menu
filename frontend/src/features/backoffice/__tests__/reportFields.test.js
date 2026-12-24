import { describe, expect, it } from 'vitest';
import { keepMetrics, metricsFor } from '../reportFields';

const fields = {
  dimensions: [{ id: 'waiter', level: 'order' }, { id: 'dish', level: 'item' }],
  metrics: [{ id: 'revenue', levels: ['order', 'item'] }, { id: 'tips', levels: ['order'] }]
};

describe('конструктор отчётов', () => {
  it('по блюдам предлагает только то, что делится на блюда', () => {
    expect(metricsFor(fields, ['waiter']).map((m) => m.id)).toEqual(['revenue', 'tips']);
    expect(metricsFor(fields, ['waiter', 'dish']).map((m) => m.id)).toEqual(['revenue']);
  });
  it('после смены разбивки отчёт не остаётся пустым', () => {
    expect(keepMetrics(fields, ['dish'], ['tips', 'revenue'])).toEqual(['revenue']);
    expect(keepMetrics(fields, ['dish'], ['tips'])).toEqual(['revenue']);
  });
});
