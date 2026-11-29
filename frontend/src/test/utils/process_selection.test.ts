import { describe, expect, it } from "vitest";
import {
  processActivated,
  processChoices,
  processGroupKey,
  processRows,
} from "@/utils/processSelection";
import type { DataMatrixResponse } from "@/stores/data";

const matrix = (table: Record<string, unknown[]>): DataMatrixResponse =>
  ({
    total_rows: table.sample_id.length,
    sample_axis: { axis_class: "SampleAxis", sample_table: table },
  }) as DataMatrixResponse;
const wafer = () =>
  matrix({
    sample_id: ["a", "b", "c", "d"],
    material: ["wafer", "wafer", "wafer", "wafer"],
    wafer_id: ["w1", "w1", "w2", "w2"],
    measurement_step: [2, 6, 2, 6],
    metrology_tool: ["A", "B", "A", "B"],
    timestamp_utc: [
      "2026-01-01T00:00:00Z",
      "2026-01-01T01:00:00Z",
      "2026-01-02T00:00:00Z",
      "2026-01-02T01:00:00Z",
    ],
  });

describe("typed process selection", () => {
  it("detects multi-step and multi-equipment sources without source-name heuristics", () => {
    const rows = processRows("one", wafer());
    expect(processActivated(rows)).toBe(true);
    expect(processChoices(rows, new Set([processGroupKey(rows[1])]))).toEqual({ one: ["b"] });
    const corn = processRows(
      "corn",
      matrix({ sample_id: ["c1", "c2"], specimen_id: ["one", "two"], instrument: ["M5", "MP5"] }),
    );
    expect(processActivated(corn)).toBe(true);
    expect(corn[0].batch).toBe("one");
    expect(corn[0].material).toBe("");
    expect(
      processActivated(
        processRows("one", matrix({ sample_id: ["a", "b"], metrology_tool: ["A", "A"] })),
      ),
    ).toBe(false);
  });
  it("retains membership by source and selects recorded time inclusively", () => {
    const rows = [...processRows("psi", wafer()), ...processRows("delta", wafer())];
    const chosen = new Set(rows.map(processGroupKey));
    expect(processChoices(rows, chosen, "2026-01-01T01:00:00Z", "2026-01-01T01:00:00Z")).toEqual({
      psi: ["b"],
      delta: ["b"],
    });
    rows[1].time = "";
    expect(processChoices(rows, chosen, "2026-01-01T01:00:00Z", "2026-01-01T01:00:00Z")).toEqual({
      psi: [],
      delta: ["b"],
    });
  });
  it("never invents IDs, metadata alignment or inclusion", () => {
    expect(processRows("bad", matrix({ sample_id: ["a", "a"], instrument: ["A", "B"] }))).toEqual(
      [],
    );
    expect(processRows("bad", matrix({ sample_id: ["a", "b"], instrument: ["A"] }))).toEqual([]);
    const m = wafer();
    m.sample_axis!.include_mask = [true, false, true, true];
    expect(processRows("masked", m).map((row) => row.id)).toEqual(["a", "c", "d"]);
    expect(processChoices(processRows("none", wafer()), new Set())).toEqual({ none: [] });
  });
});
