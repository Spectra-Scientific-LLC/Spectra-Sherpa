import { compactModelMethod, modelMethodLabel, type RegressionStatistics } from './modelSummary';

/** Links proven by the server from the saved graph. No scores travel with them. */
export interface RunModel {
  model_id: string;
  node_id: string | null;
  label: string | null;
  method: string | null;
  settings: Record<string, unknown>;
  fitted_components?: number | null;
  preparation: Array<{ node_id: string; node_type: string; label: string | null }>;
  evaluations: Array<{ node_id: string; role: 'calibration' | 'held_out_test' }>;
  evaluation_state: 'linked' | 'not_evaluated' | 'unverified' | 'unsupported' | 'unavailable';
}

const STATES: Record<Exclude<RunModel['evaluation_state'], 'linked'>, string> = {
  not_evaluated: 'Not evaluated',
  unverified: 'Evaluation not verified',
  unsupported: 'Not applicable',
  unavailable: 'Training step not recorded',
};

/** Steps whose results the server proved to belong to the model trained at this step. */
export function modelResultSteps(models: RunModel[], trainingStep: string): Set<string> {
  const matches = models.filter(model => model.node_id === trainingStep);
  // Without a proven link, only what the training step itself recorded belongs to the model.
  return new Set([trainingStep, ...(matches.length === 1 ? matches[0].evaluations.map(item => item.node_id) : [])]);
}

/** Labels can repeat, so add the step when they do. */
export function runModelNames(models: RunModel[]): Record<string, string> {
  const base = (model: RunModel) => model.label || model.node_id || model.model_id;
  const counts = new Map<string, number>();
  for (const model of models) counts.set(base(model), (counts.get(base(model)) ?? 0) + 1);
  return Object.fromEntries(models.map(model => {
    const name = base(model);
    return [model.model_id, (counts.get(name) ?? 0) > 1 ? `${name} (${model.node_id ?? model.model_id})` : name];
  }));
}

export function runModelRows(models: RunModel[], regression: RegressionStatistics[] | null, stepLabels: Record<string, string>) {
  const names = runModelNames(models);
  return models.map(model => {
    const evaluators = model.evaluations.filter(item => item.role === 'held_out_test').map(item => item.node_id);
    const scores = evaluators.length === 1
      ? (regression ?? []).filter(item => item.role === 'held_out_test' && item.source.startsWith(`${evaluators[0]}/`)) : [];
    const score = model.evaluation_state === 'linked' && scores.length === 1 && scores[0].rmse != null ? scores[0] : null;
    const units = typeof score?.target_units === 'string' && score.target_units.trim() ? ` ${score.target_units}` : '';
    // An evaluator can refit PLS with the count it selected, so its saved setting is not evidence of the fit.
    const settingIsFit = model.method !== 'model.fitted_pls' && model.settings.component_fit_mode !== 'one_standard_error';
    const components = model.fitted_components ?? (settingIsFit ? model.settings.n_components : null);
    const method = model.method ? compactModelMethod(modelMethodLabel(model.method)) : '—';
    return {
      id: model.model_id,
      step: model.node_id ?? 'not recorded',
      name: names[model.model_id],
      method: typeof components === 'number' ? `${method} · ${components} component${components === 1 ? '' : 's'}` : method,
      preparation: model.preparation.map(step => stepLabels[step.node_id] || step.label || step.node_id).join(' → ') || 'None',
      rmse: score ? `${Number(score.rmse!.toPrecision(4))}${units}`
        : model.evaluation_state !== 'linked' ? STATES[model.evaluation_state]
          : evaluators.length > 1 ? 'Several evaluations' : regression === null ? 'Loading…' : 'Score not available',
      samples: score?.n ?? '—',
    };
  });
}
