export { CONTINUOUS_COLORSCALE, continuousColor } from "@/theme/plotTheme";

/**
 * Numeric sample-table columns that can colour spectra on a gradient: one finite
 * number per row and more distinct values than a category legend can show.
 */
export function numericSampleColumns(sampleTable: unknown, rows: number): Array<{ name: string; values: number[] }> {
  if (!sampleTable || typeof sampleTable !== "object" || Array.isArray(sampleTable)) return [];
  return Object.entries(sampleTable as Record<string, unknown>)
    .filter(([name, raw]) => name !== "sample_id" && Array.isArray(raw) && raw.length === rows
      && raw.every((value) => typeof value === "number" && Number.isFinite(value))
      && new Set(raw).size > 2)
    .map(([name, raw]) => ({ name, values: raw as number[] }));
}

/**
 * A dataset's numeric responses by name. A single response arrives as one value per
 * sample; several (e.g. synthetic mixture concentrations) as one row per sample in
 * the order of `target_names`.
 */
export function targetColumns(
  target: unknown,
  context?: { target_name?: string | null; target_names?: string[] | null } | null,
): Record<string, unknown[]> {
  if (!Array.isArray(target) || !target.length) return {};
  const names = context?.target_names ?? [];
  if (Array.isArray(target[0])) {
    const width = (target[0] as unknown[]).length;
    if (names.length !== width || !target.every(row => Array.isArray(row) && row.length === width)) return {};
    return Object.fromEntries(names.map((name, column) => [name, target.map(row => (row as unknown[])[column])]));
  }
  const name = context?.target_name || names[0];
  return name ? { [name]: target } : {};
}

/** Min, max, mean and sample SD of each finite numeric response. */
export function targetStatistics(columns: Record<string, unknown[]>): Array<{ name: string; n: number; min: number; max: number; mean: number; sd: number | null }> {
  return Object.entries(columns).flatMap(([name, raw]) => {
    const values = raw.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
    if (!values.length) return [];
    const mean = values.reduce((total, value) => total + value, 0) / values.length;
    const sd = values.length > 1
      ? Math.sqrt(values.reduce((total, value) => total + (value - mean) ** 2, 0) / (values.length - 1)) : null;
    return [{ name, n: values.length, min: Math.min(...values), max: Math.max(...values), mean, sd }];
  });
}
