import { describe, expect, it } from "vitest";
import { buildRegressionComparisonPlot } from "@/utils/scientificPlots";

describe("regression comparison population authority", () => {
  const rows = [
    { sample: "train-a", target: "Concentration", reference: 1, predicted: 1.1, residual: -0.1, role: "calibration" },
    { sample: "test-b", target: "Concentration", reference: 2, predicted: 2.1, residual: -0.1, role: "held_out_test" },
  ];
  it.each([{ input: rows }, { input: [...rows].reverse() }])("does not label pooled populations with the first row's role", ({ input }) => {
    const plot = buildRegressionComparisonPlot(input);
    const points = plot.data.filter((trace) => trace.mode === "markers");
    expect(points).toHaveLength(2);
    expect(points.map((trace) => trace.name).sort()).toEqual([
      "Concentration · calibration fit", "Concentration · test set",
    ]);
    for (const trace of points) {
      expect(new Set((trace.customdata as unknown[][]).map((row) => row[1])).size).toBe(1);
    }
    expect(JSON.stringify(plot.layout.title)).toContain("multiple populations");
    expect(plot.layout.showlegend).toBe(true);
  });
  it("keeps the original single-cohort meaning", () => {
    const plot = buildRegressionComparisonPlot([rows[1]]);
    expect(plot.data[0].name).toBe("Concentration");
    expect(JSON.stringify(plot.layout.title)).toContain("test set");
    expect(plot.data[0].text).toEqual(["test-b"]);
  });
  it("colours calibration fits apart from validation predictions", () => {
    const plot = buildRegressionComparisonPlot(rows);
    const colors = Object.fromEntries(plot.data.filter((trace) => trace.mode === "markers")
      .map((trace) => [String(trace.name), (trace.marker as { color: string }).color]));
    expect(colors["Concentration · calibration fit"]).not.toBe(colors["Concentration · test set"]);
  });
  it("retains producer statistics without printing a metric panel over the graph", () => {
    const value = {
      schema_version: "spectrasherpa-regression-comparison/1",
      data: [rows[1]],
      metadata: { role: "held_out_test" },
      statistics: { targets: [{ target: "Concentration", metrics: { rmse: 0.3974920466885316, r2: 0.9991506638934449, bias: -0.1411081585168226, slope: 0.9897439737800676, n_samples: 10 } }] },
    };
    const plot = buildRegressionComparisonPlot(value);
    expect(plot.layout.annotations).toBeUndefined();
    expect(plot.layout.meta.producer_statistics).toEqual(value.statistics);
    const calibration = { ...value, data: [rows[0]], metadata: { role: "calibration" } };
    expect(buildRegressionComparisonPlot(calibration).layout.meta.producer_statistics).toEqual(value.statistics);
    // Rows alone carry no producer statistics: nothing is recomputed.
    expect(buildRegressionComparisonPlot([rows[1]]).layout.meta).toBeUndefined();
  });
});

describe("response-specific comparison axes", () => {
  const data = [
    { sample: "A", target: "Proline", reference: 100, predicted: 101, residual: -1, role: "held_out_test" },
    { sample: "A", target: "Moisture", reference: 1, predicted: 1.1, residual: -0.1, role: "held_out_test" },
    { sample: "B", target: "Moisture", reference: 2, predicted: 1.9, residual: 0.1, role: "calibration" },
  ];
  it("binds units by name even when the first rows arrive in reverse target order", () => {
    const metadata = { target_names: ["Moisture", "Proline"], target_units: ["%", "mg/L"] };
    const plot = buildRegressionComparisonPlot({ data, metadata });
    expect(plot.layout.xaxis.title).toBe("Reference — Proline (mg/L)");
    expect(plot.layout.yaxis2.title).toBe("Predicted — Moisture (%)");
    expect(plot.layout.yaxis2.scaleanchor).toBe("x2");
    expect(plot.layout.xaxis2.range[1]).toBeLessThan(3);
    expect(plot.layout.xaxis.range[0]).toBeGreaterThan(90);
    expect(plot.layout.yaxis2.domain[1]).toBeLessThan(plot.layout.yaxis.domain[0]);
    const second = plot.data.filter(t => t.xaxis === "x2");
    expect(second.map(t => t.yaxis)).toEqual(["y2", "y2", "y2"]);
    expect(second.map(t => t.mode)).toEqual(["markers", "markers", "lines"]);
    expect(second[2].x).toEqual(plot.layout.yaxis2.range);
    expect(plot.layout.title.text).toContain("multiple populations");
  });
  it("does not borrow units from an absent, ambiguous or incomplete mapping", () => {
    for (const metadata of [
      { target_names: ["Moisture", "Proline"], target_units: [null, "mg/L"] },
      { target_names: ["Moisture", "Moisture"], target_units: ["%", "mg/L"] },
      { target_names: ["Moisture", "Proline"], target_units: ["%"] },
      { target_units: ["%", "mg/L"] },
    ]) {
      expect(buildRegressionComparisonPlot({ data, metadata }).layout.xaxis2.title).toBe("Reference — Moisture");
    }
  });
});
