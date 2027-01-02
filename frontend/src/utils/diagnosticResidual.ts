/** Retained PLS review receipts store reference minus prediction. Convert only for display. */
export function diagnosticResidual(stored: number | null | undefined): number | null {
  return stored == null || !Number.isFinite(stored) ? null : stored === 0 ? 0 : -stored;
}

/** Both Quick Plot and the plot panel can display a persisted visualization. */
export function regressionHoverData(data: any[], schema: unknown) {
  if (schema !== "spectrasherpa-regression-comparison/1" || !Array.isArray(data)) return data;
  return data.map((trace: any) => {
    if (trace?.mode !== "markers" || !Array.isArray(trace.customdata)) return trace;
    return {
      ...trace,
      customdata: trace.customdata.map((row: unknown, i: number) =>
        Array.isArray(row) && Number.isFinite(trace.x?.[i]) && Number.isFinite(trace.y?.[i])
          ? [trace.y[i] - trace.x[i], ...row.slice(1)]
          : row,
      ),
    };
  });
}
