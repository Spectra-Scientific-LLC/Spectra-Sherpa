import type { components } from "@/types/api/v1";

type Portfolio = components["schemas"]["PortfolioOut"];
export type AveragingMode = "step" | "phase_across_cycles" | "cycle_phase" | "raw";

/** Graph assembly only. All numerical work belongs to registered canonical nodes. */
export function portfolioWorkflow(
  portfolio: Portfolio,
  mode: AveragingMode,
  references: number[],
  statistic: "mean" | "median" = "median",
): components["schemas"]["WorkflowCreate"] {
  if (
    mode !== "raw" &&
    (!references.length ||
      references.some((x) => !Number.isFinite(x)) ||
      new Set(references).size !== references.length)
  )
    throw new Error("Enter distinct finite reference peak positions.");
  const pin = {
    project_id: portfolio.project_id,
    portfolio_id: portfolio.id,
    selection_sha256: portfolio.selection_sha256,
  };
  if (mode === "raw")
    return {
      name: `${portfolio.name} · peaks above 200 counts`,
      project_id: portfolio.project_id,
      description:
        "Exact saved comparison acquisitions. Raw peak height ≥200 counts; no smoothing, normalization or averaging. Distance 1 channel; consensus tolerance 0.4 nm. Peak identities require independent spectral reference review.",
      nodes: [
        {
          node_id: "load",
          node_type: "data.portfolio_load",
          parameters: pin,
          position_x: 100,
          position_y: 180,
        },
        {
          node_id: "spectra",
          node_type: "data.portfolio_spectra",
          parameters: pin,
          position_x: 360,
          position_y: 180,
        },
        {
          node_id: "peaks",
          node_type: "analysis.peak_finding",
          parameters: { height: 200, distance: 1, consensus_tolerance: 0.4 },
          position_x: 620,
          position_y: 180,
        },
      ],
      edges: [
        {
          from_node_id: "load",
          to_node_id: "spectra",
          from_output: "default",
          to_input: "default",
        },
        {
          from_node_id: "spectra",
          to_node_id: "peaks",
          from_output: "default",
          to_input: "default",
        },
      ],
    };
  const nodes = [
    { node_id: "load", node_type: "data.portfolio_load", label: portfolio.name, parameters: pin },
    {
      node_id: "average",
      node_type: "preprocess.portfolio_average",
      parameters: { ...pin, mode, statistic, transition_trim_seconds: 0 },
    },
    {
      node_id: "smooth",
      node_type: "preprocess.smooth",
      parameters: { method: "savitzky_golay", size: 7, order: 2 },
    },
    { node_id: "normalize", node_type: "preprocess.normalize", parameters: { method: "snv" } },
    {
      node_id: "peaks",
      node_type: "analysis.partitioned_peaks",
      parameters: { reference_positions: references.map(String), matching_tolerance: 0.5 },
    },
    {
      node_id: "wide",
      node_type: "data.wide_peak_table",
      parameters: { reference_positions: references.map(String), tolerance: 0.5 },
    },
    {
      node_id: "csv",
      node_type: "output.peak_csv",
      parameters: { filename: "peak-intensities.csv" },
    },
  ].map((node, i) => ({ ...node, position_x: 100 + i * 240, position_y: 180 }));
  return {
    name: `${portfolio.name} · peak extraction`,
    project_id: portfolio.project_id,
    nodes,
    edges: nodes
      .slice(1)
      .map((node, i) => ({
        from_node_id: nodes[i].node_id,
        to_node_id: node.node_id,
        from_output: nodes[i].node_id === "peaks" ? "per_spectrum" : "default",
        to_input: "default",
      })),
  };
}
