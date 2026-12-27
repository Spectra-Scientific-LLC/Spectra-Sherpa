import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import RunModelsTable from '@/components/results/RunModelsTable.vue';
import { runModelNames, runModelRows, type RunModel } from '@/utils/runModels';
import type { RegressionStatistics } from '@/utils/modelSummary';

const model = (key: string, components: number, extra: Partial<RunModel> = {}): RunModel => ({
  model_id: `${key}-id`, node_id: `${key}_fit`, label: `${key.toUpperCase()} model`, method: 'model.fitted_pls',
  settings: { component_fit_mode: 'manual', n_components: components },
  fitted_components: components,
  preparation: [{ node_id: `${key}_train`, node_type: 'preprocess.normalize', label: key.toUpperCase() }],
  evaluations: [{ node_id: `${key}_fit`, role: 'calibration' }, { node_id: `${key}_score`, role: 'held_out_test' }],
  evaluation_state: 'linked', ...extra,
});
const score = (source: string, rmse: number, role: RegressionStatistics['role'] = 'held_out_test'): RegressionStatistics => ({
  role, source, rmse, target: 'Moisture', target_units: '%', n: 34, r2: 0.9, bias: 0, sep: 0, slope: 1,
});

describe('models in one run', () => {
  it('joins each score to its model by evaluator step, never by order', () => {
    const rows = runModelRows([model('snv', 3), model('msc', 5)],
      [score('msc_score/comparison', 0.13273), score('snv_fit/calibration_comparison', 0.2285, 'calibration'), score('snv_score/comparison', 0.20819)], {});
    expect(rows.map(row => [row.name, row.method, row.preparation, row.rmse, row.samples])).toEqual([
      ['SNV model', 'PLS · 3 components', 'SNV', '0.2082 %', 34],
      ['MSC model', 'PLS · 5 components', 'MSC', '0.1327 %', 34],
    ]);
  });

  it('names the fitted component count, not the setting an evaluator replaced', () => {
    const method = (extra: Partial<RunModel>) => runModelRows([model('snv', 1, extra)], null, {})[0].method;
    expect(method({ fitted_components: 5 })).toBe('PLS · 5 components');
    expect(method({ fitted_components: 1 })).toBe('PLS · 1 component');
    // The saved setting cannot say what cross-validation chose.
    expect(method({ fitted_components: null })).toBe('PLS');
    expect(method({ fitted_components: null, method: 'model.pca' })).toContain('1 component');
  });

  it('shows no score when the link is unproven, missing or not unique', () => {
    const scores = [score('snv_score/comparison', 0.2)];
    const state = (extra: Partial<RunModel>) => runModelRows([model('snv', 3, extra)], scores, {})[0].rmse;
    expect(state({ evaluation_state: 'unverified' })).toBe('Evaluation not verified');
    expect(state({ evaluation_state: 'not_evaluated', evaluations: [] })).toBe('Not evaluated');
    expect(state({ evaluations: [{ node_id: 'snv_score', role: 'held_out_test' }, { node_id: 'b', role: 'held_out_test' }] })).toBe('Several evaluations');
    expect(runModelRows([model('snv', 3)], [score('snv_score_2/comparison', 0.2)], {})[0].rmse).toBe('Score not available');
    expect(runModelRows([model('snv', 3)], null, {})[0].rmse).toBe('Loading…');
  });

  it('separates repeated labels and hides the table for one model', () => {
    const same = [model('snv', 3, { label: 'PLS' }), model('msc', 5, { label: 'PLS' })];
    expect(runModelNames(same)).toEqual({ 'snv-id': 'PLS (snv_fit)', 'msc-id': 'PLS (msc_fit)' });
    const shown = mount(RunModelsTable, { props: { models: same, regression: [], stepLabels: {} } });
    expect(shown.findAll('tbody tr')).toHaveLength(2);
    expect(shown.text()).toContain('same held-out samples');
    expect(shown.text()).not.toContain('describe');
    const first = mount(RunModelsTable, { props: { models: same, regression: [], stepLabels: {}, detailedStep: 'snv_fit' } });
    expect(first.text()).toContain('describe PLS (snv_fit) only');
    expect(mount(RunModelsTable, { props: { models: same.slice(0, 1), regression: [], stepLabels: {} } }).find('table').exists()).toBe(false);
  });
});
