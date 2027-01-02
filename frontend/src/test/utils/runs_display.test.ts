import { diagnosticResidual } from "@/utils/diagnosticResidual";
import { describe, it, expect } from "vitest";
import { usesManualBasis } from "@/utils/nodeParameterVisibility";
import { buildRegressionComparisonPlot } from "@/utils/scientificPlots";
import { resultChoiceLabel, presentationSupports, type ResolvedScientificPresentation } from "@/utils/scientificPresentation";
import { extractValidationLedgerRows } from "@/utils/validationLedger";

describe("Runs scientific presentation", () => {
  it("hides only inactive manual basis and enables the retained component plot", () => {
    const options = { component_fit_mode: "one_standard_error", component_selection_rule: "manual_parameter" };
    expect(usesManualBasis("component_selection_rule", options)).toBe(false);
    expect(usesManualBasis("component_fit_mode", options)).toBe(true);
    expect(usesManualBasis("component_selection_rule", { component_fit_mode: "manual" })).toBe(true);
    const choice = { presentation: { kind: "validation_result", presentation_id: "component_selection",
      modes: ["record"], label: "Choose Latent Variables" }, sourcePort: "component_curve" } as ResolvedScientificPresentation;
    expect(resultChoiceLabel(choice)).toBe("Component CV curve");
    expect(presentationSupports(choice, "plot")).toBe(true);
  });
  it("keeps the saved convention intact and displays prediction minus reference everywhere", () => {
    const target = "Casein (wt %)";
    const saved = { schema_version: "spectrasherpa-regression-comparison/1", shape: [2, 6], metadata: { target_units: "wt %" },
      data: [2, -1].map((error, index) => ({ target, sample: String(index), reference: 4,
        predicted: 4 + error, residual: -error, role: "held_out_test" })) };
    const plot = buildRegressionComparisonPlot(saved);
    expect(plot.layout.xaxis).toMatchObject({ title: "Reference — Casein (wt %)" });
    expect(plot.data[0].customdata).toEqual([[2, "held_out_test"], [-1, "held_out_test"]]);
    expect(extractValidationLedgerRows(saved).map(row => row.residual)).toEqual([2, -1]);
    expect(saved.data.map(row => row.residual)).toEqual([-2, 1]);
  });
});

it("converts retained PLS review errors once without inventing missing values", () => {
  expect([-1, 2, 0, null, undefined, NaN].map(diagnosticResidual)).toEqual([1, -2, 0, null, null, null]);
});
