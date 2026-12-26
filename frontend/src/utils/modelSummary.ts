import { regressionErrorName, regressionLabels } from "@/utils/metricNames";
/**
 * Model-centric summary of a saved run, in the order a chemometrician reads a
 * model: what it is, how its data were pretreated, how many samples each
 * statistic rests on, and calibration / cross-validation / test statistics
 * side by side.
 *
 * Every number comes from a retained, backend-computed record (regression
 * comparison statistics, evaluator metric records, classification metric
 * contracts). Nothing is recomputed here, and each statistic keeps the
 * population role its producer recorded, so a calibration fit can never be
 * shown as validation.
 */

export type SummaryRole = "calibration" | "cross_validation" | "held_out_test";
export const SUMMARY_ROLES: SummaryRole[] = ["calibration", "cross_validation", "held_out_test"];

export interface SavedNode {
  node_id: string;
  node_type: string;
  label?: string;
  parameters: Record<string, unknown>;
}
export interface SavedEdge { from_node_id: string; to_node_id: string; from_output: string; to_input: string }
export interface SavedDefinition { nodes: SavedNode[]; edges: SavedEdge[] }

interface PresentationEntry { presentation_id: string; kind: string; source_ports: string[] }
export type PresentationContracts = Record<string, { contract?: { presentations?: PresentationEntry[] } } | undefined>;

export interface SummarySource { nodeId: string; port: string; kind: string }

export interface RegressionStatistics {
  role: SummaryRole;
  target: string;
  target_units?: unknown;
  n: number | null;
  rmse: number | null;
  r2: number | null;
  bias: number | null;
  sep: number | null;
  slope: number | null;
  source: string;
}

export interface ClassificationStatistics {
  role: SummaryRole;
  n: number | null;
  accuracy: number | null;
  balancedAccuracy: number | null;
  labels: string[];
  confusion: number[][] | null;
  source: string;
}

export interface ComponentSelectionRow {
  components: number;
  rmsec: number | null;
  rmsecv: number | null;
  r2x: number | null;
  r2y: number | null;
  q2: number | null;
  foldMeanRmse: number | null;
  foldRmseSe: number | null;
}

export interface ComponentSelectionResponse {
  name: string;
  unit: string | null;
  rows: ComponentSelectionRow[];
  minimumMeanFoldRmse: number | null;
  oneStandardError: number | null;
}

export interface ComponentSelectionSummary {
  selectedComponents: number;
  selectionRule: string;
  selectionRuleStatus: string;
  automaticFit?: boolean;
  requestedComponents: number;
  selectedInCurve: boolean;
  nCalibration: number;
  cvStatus: "available" | "unavailable";
  cvReason: string | null;
  cvMethod: string | null;
  cvRepeats?: number;
  repeatScores?: { rmsecv: number | null; q2: number | null };
  cvFolds: number | null;
  cvGroups: number | null;
  foldAssignments?: number[];
  splitDigest: string | null;
  scaling: string;
  responses: ComponentSelectionResponse[];
  source: string;
}

export interface PcaComponentSelectionSummary {
  selectedComponents: number;
  selectedInCurve: boolean;
  nCalibration: number;
  reconstructionSpace: string;
  cvMethod: string | null;
  cvFolds: number | null;
  cvReason: string | null;
  rows: Array<{ components: number; explainedIncremental: number | null; explainedCumulative: number | null;
    calibrationReconstruction: number | null; cvReconstruction: number | null }>;
}

export interface PlsdaComponentSelectionSummary {
  selectedComponents: number;
  requestedComponents: number;
  nCalibration: number;
  classes: string[];
  cvMethod: string | null;
  cvFolds: number | null;
  cvReason: string | null;
  rows: Array<{ components: number; calibrationBalancedAccuracy: number | null;
    cvBalancedAccuracy: number | null; cvAccuracy: number | null; cvMacroF1: number | null }>;
  suggestedComponents: number | null;
}

export interface ModelSummary {
  model: {
    nodeId: string; method: string; label: string; settings: Array<[string, string]>;
    /** Automatic component choice whose fitted count this run did not record. */
    componentCountMissing?: boolean;
  } | null;
  preprocessing: string[];
  regression: RegressionStatistics[];
  classification: ClassificationStatistics[];
  componentSelection: ComponentSelectionSummary | null;
  pcaComponentSelection: PcaComponentSelectionSummary | null;
  plsdaComponentSelection: PlsdaComponentSelectionSummary | null;
}

const METHODS: Record<string, string> = {
  "model.fitted_pls": "PLS regression",
  "model.fitted_pcr": "Principal component regression",
  "classification.plsda": "PLS-DA",
  "classification.knn": "k-nearest neighbours",
  "classification.simca": "SIMCA",
  "model.pca": "PCA",
  "model.mcr_als": "MCR-ALS",
};

export function modelMethodLabel(nodeType: string): string {
  return METHODS[nodeType] ?? nodeType;
}

export function compactModelMethod(method: string): string {
  if (method === METHODS["model.fitted_pcr"]) return "PCR";
  if (method === METHODS["model.fitted_pls"]) return "PLS";
  return method;
}

const SUMMARY_KINDS = new Set(["regression_comparison", "metric_record", "statistics_summary"]);
const EVALUATOR = /^diagnostics\.(labeled_)?(regression|classification)_evaluator(?:_v2)?$|^diagnostics\.cross_validation$|^selection\.nested_cv$/;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === "object" && !Array.isArray(value);
const finite = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

function normalizeRole(value: unknown): SummaryRole | null {
  if (value === "calibration" || value === "training" || value === "train") return "calibration";
  if (value === "cross_validation" || value === "cv") return "cross_validation";
  if (value === "held_out_test" || value === "test") return "held_out_test";
  return null;
}

/** The primary fitted model: the first saved node of a known model family. */
export function primaryModelNode(definition: SavedDefinition | null): SavedNode | null {
  return definition?.nodes.find((node) => node.node_type in METHODS)
    ?? definition?.nodes.find((node) => /^(model|classification)\.(fitted_|pls|pca|mcr|simca|knn)/.test(node.node_type)
      && !/apply|predict/.test(node.node_type))
    ?? null;
}

/** Pretreatment steps upstream of the model, in the order they are applied. */
export function preprocessingChain(definition: SavedDefinition | null, modelNodeId: string): string[] {
  if (!definition) return [];
  const byId = new Map(definition.nodes.map((node) => [node.node_id, node]));
  const depth = new Map<string, number>();
  const visit = (id: string, level: number) => {
    for (const edge of definition.edges.filter((item) => item.to_node_id === id)) {
      if ((depth.get(edge.from_node_id) ?? -1) >= level) continue;
      depth.set(edge.from_node_id, level);
      visit(edge.from_node_id, level + 1);
    }
  };
  visit(modelNodeId, 1);
  return [...depth]
    .filter(([id]) => /^(preprocess\.|baseline\.|selection\.|data\.filter_samples$)/.test(byId.get(id)?.node_type ?? ""))
    .sort((left, right) => right[1] - left[1])
    .map(([id]) => byId.get(id)?.label || byId.get(id)?.node_type.replace(/^[^.]+\./, "").replace(/_/g, " ") || id);
}

/** Retained outputs the summary reads: comparisons and metric records of models and evaluators. */
export function summarySources(definition: SavedDefinition | null, contracts: PresentationContracts | null, modelNodeId: string | null): SummarySource[] {
  if (!definition) return [];
  const sources: SummarySource[] = [];
  for (const node of definition.nodes) {
    if (node.node_type === "selection.anton_publisher_replay" || (node.node_type === "diagnostics.regression_evaluator" && node.parameters?.response_set === "publisher")) {
      sources.push({ nodeId: node.node_id, port: "default", kind: "publisher_fold_replay" });
      continue;
    }
    if (node.node_type === "diagnostics.calibration_cv") {
      sources.push({ nodeId: node.node_id, port: "default", kind: "calibration_cv" });
      continue;
    }
    if (node.node_id !== modelNodeId && !EVALUATOR.test(node.node_type)) continue;
    if (node.node_id === modelNodeId && (node.node_type === "model.fitted_pls" || node.node_type === "model.pca" || node.node_type === "classification.plsda")) {
      sources.push({ nodeId: node.node_id, port: "component_curve", kind: "component_selection" });
    }
    if (node.node_type === "diagnostics.cross_validation") {
      sources.push({ nodeId: node.node_id, port: "cv_metrics", kind: "cross_validation_report" });
      continue;
    }
    for (const presentation of contracts?.[node.node_id]?.contract?.presentations ?? []) {
      if (!SUMMARY_KINDS.has(presentation.kind)) continue;
      for (const port of presentation.source_ports) {
        if (!sources.some((item) => item.nodeId === node.node_id && item.port === port)) {
          sources.push({ nodeId: node.node_id, port, kind: presentation.kind });
        }
      }
    }
  }
  return sources;
}

function plsdaComponentSelectionFromRecord(value: unknown): PlsdaComponentSelectionSummary | null {
  if (!isRecord(value) || value.schema_version !== "spectrasherpa-plsda-component-curve/1"
    || !Array.isArray(value.calibration) || !isRecord(value.cross_validation) || !Array.isArray(value.classes)) return null;
  const selected = finite(value.selected_components);
  const nCalibration = finite(value.n_calibration);
  if (selected == null || nCalibration == null || !value.classes.every((item) => typeof item === "string")) return null;
  const cv = value.cross_validation;
  const cvRows = cv.status === "available" && Array.isArray(cv.rows) ? cv.rows as unknown[] : [];
  const rows = (value.calibration as unknown[]).flatMap((entry, index) => {
    if (!isRecord(entry) || finite(entry.components) !== index + 1) return [];
    const held = isRecord(cvRows[index]) && cvRows[index].components === entry.components ? cvRows[index] : null;
    return [{ components: index + 1, calibrationBalancedAccuracy: finite(entry.balanced_accuracy),
      cvBalancedAccuracy: held ? finite(held.balanced_accuracy) : null,
      cvAccuracy: held ? finite(held.accuracy) : null, cvMacroF1: held ? finite(held.f1_macro) : null }];
  });
  const suggestion = isRecord(cv.suggestion) ? finite(cv.suggestion.maximum_balanced_accuracy) : null;
  return { selectedComponents: selected, requestedComponents: finite(value.requested_components) ?? selected,
    nCalibration, classes: value.classes as string[],
    cvMethod: cv.status === "available" && typeof cv.method === "string" ? cv.method : null,
    cvFolds: cv.status === "available" ? finite(cv.n_folds) : null,
    cvReason: cv.status === "available" ? null : typeof cv.reason === "string" ? cv.reason : "Cross-validation was not saved.",
    rows, suggestedComponents: suggestion };
}

function pcaComponentSelectionFromRecord(value: unknown): PcaComponentSelectionSummary | null {
  if (!isRecord(value) || value.schema_version !== "spectrasherpa-pca-component-curve/1"
    || !Array.isArray(value.calibration) || !isRecord(value.cross_validation)) return null;
  const selected = finite(value.selected_components);
  const nCalibration = finite(value.n_calibration);
  if (selected == null || nCalibration == null) return null;
  const cv = value.cross_validation;
  const cvRows = cv.status === "available" && Array.isArray(cv.rows) ? cv.rows as unknown[] : [];
  const rows = (value.calibration as unknown[]).flatMap((entry, index) => {
    if (!isRecord(entry) || finite(entry.components) !== index + 1) return [];
    const held = isRecord(cvRows[index]) && cvRows[index].components === entry.components ? cvRows[index] : null;
    return [{ components: index + 1, explainedIncremental: finite(entry.explained_x_incremental),
      explainedCumulative: finite(entry.explained_x_cumulative),
      calibrationReconstruction: finite(entry.reconstruction_rmse),
      cvReconstruction: held ? finite(held.pooled_reconstruction_rmse) : null }];
  });
  return { selectedComponents: selected, selectedInCurve: value.selected_in_curve === true, nCalibration,
    reconstructionSpace: typeof value.reconstruction_space === "string" ? value.reconstruction_space : "unknown",
    cvMethod: cv.status === "available" && typeof cv.method === "string" ? cv.method : null,
    cvFolds: cv.status === "available" ? finite(cv.n_folds) : null,
    cvReason: cv.status === "available" ? null : typeof cv.reason === "string" ? cv.reason : "Cross-validation was not saved.",
    rows };
}

export function componentSelectionFromRecord(value: unknown, source: string): ComponentSelectionSummary | null {
  if (!isRecord(value) || value.schema_version !== "spectrasherpa-pls-component-curve/1"
    || !Array.isArray(value.calibration) || !isRecord(value.cross_validation)
    || !Array.isArray(value.response_names) || !Array.isArray(value.response_units)) return null;
  const selected = finite(value.selected_components);
  const count = finite(value.n_calibration);
  if (selected == null || count == null || value.response_names.length === 0
    || value.response_names.length !== value.response_units.length) return null;
  const cv = value.cross_validation;
  const cvAvailable = cv.status === "available" && Array.isArray(cv.rows);
  const cvRows = cvAvailable ? cv.rows as unknown[] : [];
  const study = isRecord(cv.study) ? cv.study : null;
  const score = study && study.selected_components === selected && isRecord(study.selected)
    && study.selected.components === selected && value.response_names.length === 1 ? study.selected : null;
  const calibrationRows = value.calibration as unknown[];
  const responseUnits = value.response_units as unknown[];
  const responses = (value.response_names as unknown[]).flatMap((name, responseIndex) => {
    if (typeof name !== "string" || !name.trim()) return [];
    const rows: ComponentSelectionRow[] = calibrationRows.flatMap((entry, index) => {
      if (!isRecord(entry) || finite(entry.components) !== index + 1) return [];
      const cvEntry = isRecord(cvRows[index]) && cvRows[index].components === entry.components ? cvRows[index] : null;
      const pick = (record: Record<string, unknown> | null, key: string) =>
        record && Array.isArray(record[key]) ? finite((record[key] as unknown[])[responseIndex]) : null;
      return [{
        components: index + 1,
        rmsec: pick(entry, "rmsec"), rmsecv: pick(cvEntry, "rmsecv"),
        r2x: finite(entry.r2x_cumulative), r2y: pick(entry, "r2y_cumulative"), q2: pick(cvEntry, "q2"),
        foldMeanRmse: pick(cvEntry, "fold_rmse_mean"), foldRmseSe: pick(cvEntry, "fold_rmse_standard_error"),
      }];
    });
    const suggestion = cvAvailable && Array.isArray(cv.suggestions) && isRecord(cv.suggestions[responseIndex])
      ? cv.suggestions[responseIndex] as Record<string, unknown> : null;
    return [{ name, unit: typeof responseUnits[responseIndex] === "string" ? responseUnits[responseIndex] as string : null,
      rows, minimumMeanFoldRmse: finite(suggestion?.minimum_mean_fold_rmse),
      oneStandardError: finite(suggestion?.one_standard_error) }];
  });
  if (!responses.length) return null;
  return {
    selectedComponents: selected, requestedComponents: finite(value.requested_components) ?? selected,
    selectionRule: typeof value.selection_rule === "string" ? value.selection_rule : "manual_parameter",
    automaticFit: value.component_fit_mode === "one_standard_error",
    selectionRuleStatus: typeof value.selection_rule_status === "string" ? value.selection_rule_status : "unverified",
    selectedInCurve: value.selected_in_curve === true,
    nCalibration: count, cvStatus: cvAvailable ? "available" : "unavailable",
    cvReason: cvAvailable ? null : typeof cv.reason === "string" ? cv.reason : "Cross-validation evidence was not saved.",
    cvMethod: cvAvailable && typeof cv.method === "string" ? cv.method : null,
    repeatScores: score ? { rmsecv: finite(score.rmsecv), q2: finite(score.q2) } : undefined,
    cvRepeats: cvAvailable && cv.method === "random" ? finite(cv.repeats) ?? 1 : 1,
    cvFolds: cvAvailable ? finite(cv.n_folds) : null,
    foldAssignments: cvAvailable && Array.isArray(cv.fold_assignments) && cv.fold_assignments.length === count
      && cv.fold_assignments.every(fold => Number.isInteger(fold) && fold >= 0 && fold < Number(cv.n_folds))
      ? cv.fold_assignments.map(fold => fold + 1) : undefined,
    cvGroups: cvAvailable ? finite(cv.n_groups) : null,
    splitDigest: cvAvailable && typeof cv.split_digest === "string" ? cv.split_digest : null,
    scaling: typeof value.scaling === "string" ? value.scaling : "unknown",
    responses, source,
  };
}

/** Read only rows retained for the LV that the model actually fitted. */
export function selectedPlsCvComparison(value: unknown): unknown {
  if (!isRecord(value) || value.schema_version !== "spectrasherpa-pls-component-curve/1"
    || !isRecord(value.cross_validation) || value.cross_validation.status !== "available") return null;
  const selected = value.cross_validation.selected_comparison;
  if (!isRecord(selected) || selected.components !== value.selected_components) return null;
  const comparison = selected.comparison;
  return isRecord(comparison) && isRecord(comparison.metadata)
    && comparison.metadata.role === "cross_validation" ? comparison : null;
}

function regressionFromComparison(value: unknown, source: string): RegressionStatistics[] {
  if (!isRecord(value) || value.schema_version !== "spectrasherpa-regression-comparison/1") return [];
  const role = normalizeRole(isRecord(value.metadata) ? value.metadata.role : null);
  const statistics = isRecord(value.statistics) ? value.statistics.targets : null;
  if (!role || !Array.isArray(statistics)) return [];
  return statistics.flatMap((entry, index) => {
    if (!isRecord(entry) || !isRecord(entry.metrics)) return [];
    const metrics = entry.metrics;
    const metadata = isRecord(value.metadata) ? value.metadata : {};
    const response = isRecord(metadata.response_identity) ? metadata.response_identity : {};
    const units = metadata.target_units ?? response.units;
    return [{
      role, target: typeof entry.target === "string" ? entry.target : "Response", n: finite(metrics.n_samples),
      target_units: "units" in entry ? entry.units : (Array.isArray(units) ? units[index] : units),
      rmse: finite(metrics.rmse), r2: finite(metrics.r2), bias: finite(metrics.bias), sep: finite(metrics.sep),
      slope: finite(metrics.slope), source,
    }];
  });
}

function regressionFromCrossValidation(value: unknown, source: string): RegressionStatistics[] {
  if (!isRecord(value) || value.task_type !== "regression" || !isRecord(value.overall_metrics)) return [];
  const metrics = value.overall_metrics;
  return [{
    role: "cross_validation", target: "Response", n: finite(metrics.n_samples ?? value.n_samples),
    target_units: value.target_units,
    rmse: finite(metrics.rmsecv ?? metrics.rmse), r2: finite(metrics.r2_cv ?? metrics.r2), bias: finite(metrics.bias),
    sep: finite(metrics.sep), slope: finite(metrics.slope), source,
  }];
}

function classificationFromEvaluation(value: unknown, source: string): ClassificationStatistics[] {
  if (!isRecord(value) || value.task_type !== "classification" || !Array.isArray(value.confusion_matrix)) return [];
  const authority = isRecord(value.population_authority) ? value.population_authority : null;
  const role = normalizeRole(authority?.role) ?? null;
  if (!role) return [];
  return [{
    role, n: finite(value.n_samples), accuracy: finite(value.accuracy), balancedAccuracy: finite(value.balanced_accuracy),
    labels: Array.isArray(value.labels) ? value.labels.map(String) : [],
    confusion: value.confusion_matrix as number[][], source,
  }];
}

function classificationFromModelMetrics(value: unknown, source: string): ClassificationStatistics[] {
  if (!isRecord(value) || value.task_type !== "classification" || !isRecord(value.splits)) return [];
  const matrices = isRecord(value.confusion_matrices) ? value.confusion_matrices : {};
  const labels = Array.isArray(value.classes) ? value.classes.map(String) : [];
  return Object.entries(value.splits).flatMap(([split, metrics]) => {
    const role = normalizeRole(split);
    if (!role || !isRecord(metrics)) return [];
    const confusion = Array.isArray(matrices[split]) ? matrices[split] as number[][] : null;
    const n = confusion ? confusion.flat().reduce((total, item) => total + (finite(item) ?? 0), 0) : null;
    return [{
      role, n, accuracy: finite(metrics.accuracy), balancedAccuracy: finite(metrics.balanced_accuracy),
      labels, confusion, source,
    }];
  });
}

const METHOD_SETTINGS: Array<[string, string, (value: unknown, nodeType: string) => string | null]> = [
  ["n_components", "Components", (value, type) => typeof value === "number"
    ? `${value} ${/pls|plsda/.test(type) ? "latent variable" : "component"}${value === 1 ? "" : "s"}` : null],
  ["scale", "X scaling", (value) => typeof value === "boolean" ? (value ? "Autoscaled" : "Mean-centred") : null],
  ["n_neighbors", "Neighbours", (value) => typeof value === "number" ? String(value) : null],
  ["metric", "Distance", (value) => typeof value === "string" ? value : null],
  ["confidence_level", "Confidence level", (value) => typeof value === "number" ? `${Number((value * 100).toPrecision(4))}%` : null],
];

/** Assemble the summary from the saved definition, effective parameters and retained records. */
export function buildModelSummary(
  definition: SavedDefinition | null,
  effectiveParameters: Record<string, Record<string, unknown>> | null | undefined,
  records: Array<{ source: SummarySource; value: unknown }>,
  /** Component count recorded on the fitted model this run produced, when no curve was saved. */
  modelComponents: number | null = null,
): ModelSummary {
  const node = primaryModelNode(definition);
  const regression: RegressionStatistics[] = [];
  const classification: ClassificationStatistics[] = [];
  let componentSelection: ComponentSelectionSummary | null = null;
  let pcaComponentSelection: PcaComponentSelectionSummary | null = null;
  let plsdaComponentSelection: PlsdaComponentSelectionSummary | null = null;
  for (const { source, value } of records) {
    const key = `${source.nodeId}/${source.port}`;
    if (source.kind === "component_selection" && source.nodeId === node?.node_id) {
      componentSelection = componentSelectionFromRecord(value, key);
      pcaComponentSelection = pcaComponentSelectionFromRecord(value);
      plsdaComponentSelection = plsdaComponentSelectionFromRecord(value);
    }
    regression.push(...regressionFromComparison(value, key), ...regressionFromCrossValidation(value, key));
    classification.push(...classificationFromEvaluation(value, key), ...classificationFromModelMetrics(value, key));
  }
  let model: ModelSummary["model"] = null;
  if (node) {
    // Retained curves report the fitted dimension; parameters may contain an
    // inactive manual value in automatic mode, or a count capped during fitting.
    const parameters = effectiveParameters?.[node.node_id] ?? node.parameters ?? {};
    const fittedComponents = componentSelection?.selectedComponents
      ?? pcaComponentSelection?.selectedComponents ?? plsdaComponentSelection?.selectedComponents
      ?? (Number.isSafeInteger(modelComponents) && modelComponents! > 0 ? modelComponents! : undefined);
    const selectsOnEvaluator = node.node_type === "model.fitted_pls" && definition?.nodes.some(step => {
      if (step.node_type !== "diagnostics.regression_evaluator" || !definition.edges.some(edge =>
        edge.from_node_id === node.node_id && edge.to_node_id === step.node_id && edge.to_input === "default")) return false;
      const design = effectiveParameters?.[step.node_id] ?? step.parameters;
      return design?.cv_method && design.cv_method !== "reference"
        && (design.selection_rule === "minimum" || design.selection_rule === "one_standard_error");
    });
    const componentCountMissing = fittedComponents == null
      && (parameters.component_fit_mode === "one_standard_error" || !!selectsOnEvaluator);
    const settings = METHOD_SETTINGS.flatMap(([key, label, format]) => {
      if (key === "n_components" && componentCountMissing) {
        return [[label, "Automatic · fitted count not saved"] as [string, string]];
      }
      const text = format(key === "n_components" ? fittedComponents ?? parameters[key] : parameters[key], node.node_type);
      return text ? [[label, text] as [string, string]] : [];
    });
    model = { nodeId: node.node_id, method: METHODS[node.node_type] ?? node.label ?? node.node_type, label: node.label ?? node.node_id, settings, componentCountMissing };
  }
  const unique = <T extends { role: SummaryRole; source: string }>(items: T[], key: (item: T) => string) =>
    [...new Map(items.map((item) => [key(item), item])).values()];
  const responseUnits = new Map(
    (componentSelection?.responses ?? [])
      .filter((response) => response.unit)
      .map((response) => [response.name, response.unit]),
  );
  // Legacy evaluators sometimes repeat the fitted calibration as "Target 1".
  // Never collapse responses on the strength of rounded statistics alone.
  const comparisonRows = (item: RegressionStatistics) => {
    const value = records.find(({ source }) => item.source === `${source.nodeId}/${source.port}`)?.value;
    if (!isRecord(value) || !isRecord(value.statistics) || !Array.isArray(value.statistics.targets)
      || value.statistics.targets.length !== 1 || !Array.isArray(value.data)
      || !item.n || value.data.length !== item.n) return null;
    return value.data;
  };
  const named = regression.filter((r) => r.role === "calibration" && r.source.endsWith("/calibration_comparison")
    && r.target !== "Response" && !/^Target \d+$/.test(r.target));
  const repeatedCalibration = (item: RegressionStatistics) => {
    if (item.role !== "calibration" || item.target !== "Target 1" || !item.source.endsWith("/comparison")
      || named.length !== 1 || item.target_units != null) return false;
    const fit = named[0];
    if (fit.rmse !== item.rmse || fit.r2 !== item.r2 || fit.bias !== item.bias
      || fit.sep !== item.sep || fit.slope !== item.slope) return false;
    const rows = comparisonRows(item);
    const fitted = comparisonRows(fit);
    return rows && fitted && rows.length === fitted.length && rows.every((row, i) => {
      const other = fitted[i];
      return isRecord(row) && isRecord(other) && row.sample != null && row.sample === other.sample
        && row.target === item.target && other.target === fit.target
        && finite(row.reference) != null && finite(row.predicted) != null
        && row.reference === other.reference && row.predicted === other.predicted;
    });
  };
  // A visible study publishes the selected curve comparison again at its
  // evaluator. Keep the exact model source, preserving unrelated evaluations.
  const duplicatedStudySources = new Set<string>();
  if (node && componentSelection && regression.some(row =>
    row.role === "cross_validation" && row.source === componentSelection?.source)) {
    for (const step of definition?.nodes ?? []) {
      if (step.node_type === "diagnostics.regression_evaluator" && step.parameters?.cv_method
        && step.parameters.cv_method !== "reference" && definition?.edges.some(edge =>
          edge.from_node_id === node.node_id && edge.to_node_id === step.node_id)) {
        duplicatedStudySources.add(`${step.node_id}/comparison`);
      }
    }
  }
  const qualifiedRegression = regression.filter(item => !repeatedCalibration(item)
    && !(item.role === "cross_validation" && duplicatedStudySources.has(item.source))).map((item) => {
    // The plotted prediction is a sample mean. The reported error is the
    // mean of the independently scored repeats, as saved by the evaluator.
    if (item.role === "cross_validation" && item.source === componentSelection?.source
      && (componentSelection.cvRepeats ?? 1) > 1) {
      const response = componentSelection.responses.find(response => response.name === item.target);
      // The study can select up to 30 LVs while calibration plots stop at 20.
      const selected = response && (componentSelection.repeatScores
        ?? response.rows.find(row => row.components === componentSelection?.selectedComponents));
      item = { ...item, rmse: selected?.rmsecv ?? null, r2: selected?.q2 ?? null };
    }
    const recorded = item.target_units;
    const matched = responseUnits.get(item.target);
    return (recorded == null || recorded === "") && matched
      ? { ...item, target_units: matched } : item;
  });
  return {
    model,
    preprocessing: node ? preprocessingChain(definition, node.node_id) : [],
    regression: unique(qualifiedRegression, (item) => `${item.role}|${item.target}|${item.source}`),
    classification: unique(classification, (item) => `${item.role}|${item.source}`),
    componentSelection,
    pcaComponentSelection,
    plsdaComponentSelection,
  };
}

/** Name of the error statistic in the conventional chemometric vocabulary. */
export function rmseName(role: SummaryRole): string {
  return regressionErrorName(role);
}

/** Name of the coefficient of determination for each population. */
export function r2Name(role: SummaryRole): string {
  return role === "calibration" ? "R² (calibration)" : role === "cross_validation" ? regressionLabels.r2_cv : "R² (test set)";
}

// Saved Anton 532 replays keep the publisher's column keys (Lange et al. 2025).
// Show them as analyte names; the record itself is unchanged.
const PUBLISHER_ANALYTE_NAMES: Record<string, string> = {
  glucose: "Glucose",
  Na_acetate: "Sodium acetate",
  Mg_SO4: "Magnesium sulfate",
};

export function publisherAnalyteLabel(key: string): string {
  return PUBLISHER_ANALYTE_NAMES[key] ?? key;
}
