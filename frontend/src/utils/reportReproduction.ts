export interface ReproductionReport {
  schema_version: 1;
  publication: { doi: string; result_locator: string };
  population: { samples: number; spectral_bands: number };
  status: "Reproduced" | "Partly reproduced" | "Unverified";
  reason: string | null;
  components: Array<{
    component: number;
    published_value: string;
    observed_percent: number;
    difference_pp: number;
    absolute_tolerance: string;
    within_tolerance: boolean;
  }>;
}

const reproductionReasons: Record<string, string> = {
  settings_mismatch: "Workflow settings differ from the published method.",
  source_mismatch: "The source differs from the bundled publication data.",
  population_mismatch: "The fitted population differs from the published analysis.",
  run_incomplete: "The run did not complete.",
  invalid_variance_shares: "The run did not retain ten valid variance shares.",
  outside_published_tolerance: "At least one variance share fell outside its published tolerance.",
};

export function reproductionReason(reason: string): string {
  return reproductionReasons[reason] || "The reproduction check was unavailable.";
}

export function reproductionRows(report: ReproductionReport): string[][] {
  return report.components.map((row) => [
    String(row.component),
    row.published_value,
    row.observed_percent.toFixed(6),
    row.difference_pp.toFixed(6),
    row.absolute_tolerance,
    row.within_tolerance ? "Pass" : "Fail",
  ]);
}

export const reproductionColumns = [
  "PC", "Published (%)", "Observed (%)", "Difference (pp)", "Tolerance (pp)", "Result",
];

export function reproductionContext(report: ReproductionReport): { scope: string; citation: string; reason: string | null } {
  const status = report.status === "Partly reproduced" ? "Partially reproduced" : report.status;
  return {
    scope: `${status} · ${report.population.samples} plots · ${report.population.spectral_bands} bands`,
    citation: `DOI ${report.publication.doi} · ${report.publication.result_locator}`,
    reason: report.reason ? reproductionReason(report.reason) : null,
  };
}
