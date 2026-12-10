import type { DatasetPlotSource } from "@/types";
import type { DatasetAxisWire } from "@/utils/datasetAxisSets";
import type { DataMatrixRef, DataMatrixResponse } from "@/stores/data";

/** Browser view models derived from typed sample axes; never a genealogy declaration. */
export type ProcessSource = { key: string; label: string; ref: DataMatrixRef };
export type ProcessRow = {
  source: string;
  id: string;
  material: string;
  batch: string;
  step: string;
  tool: string;
  time: string;
};
export type ProcessChoice = Record<string, string[]>;
export const PROCESS_FIELDS = {
  material: ["material", "sample_type"],
  batch: ["batch_id", "wafer_id", "lot_id", "specimen_id"],
  step: ["processing_step", "measurement_step", "step_id", "segment_id"],
  tool: ["metrology_tool", "instrument", "equipment_id", "tool_id"],
  time: ["timestamp_utc", "timestamp", "acquired_at", "time_utc"],
} as const;

/** Check the already-inspected axis before requesting per-file process matrices. */
export function hasProcessMetadata(
  axis: DatasetAxisWire | undefined,
  sampleCount: number,
  boundedPreview = false,
): boolean {
  const table = axis?.sample_table;
  if (!table) return false;
  const rowsRepresented = table.sample_id?.length;
  if (boundedPreview && rowsRepresented && rowsRepresented < sampleCount) {
    // A bounded preview can miss a rare step or tool. Let the full process
    // reader decide only if the preview actually declares a process column.
    return [...PROCESS_FIELDS.step, ...PROCESS_FIELDS.tool].some((field) => field in table);
  }
  return processActivated(rowsFromProcessAxis("", axis, sampleCount));
}

export function processRows(source: string, matrix: DataMatrixResponse): ProcessRow[] {
  return rowsFromProcessAxis(source, matrix.sample_axis, matrix.total_rows);
}

function rowsFromProcessAxis(
  source: string,
  axis: DatasetAxisWire | undefined,
  sampleCount: number,
): ProcessRow[] {
  const table = axis?.sample_table;
  const ids = table?.sample_id;
  if (
    !table ||
    !Array.isArray(ids) ||
    ids.length !== sampleCount ||
    ids.some((id) => typeof id !== "string" || !id) ||
    new Set(ids).size !== ids.length
  )
    return [];
  if (
    axis?.include_mask &&
    (axis.include_mask.length !== ids.length ||
      axis.include_mask.some((v) => typeof v !== "boolean"))
  )
    return [];
  const columns = Object.values(table);
  if (columns.some((values) => !Array.isArray(values) || values.length !== ids.length)) return [];
  const names = Object.fromEntries(
    Object.entries(PROCESS_FIELDS).map(([role, aliases]) => [
      role,
      aliases.find((name) => table[name] != null),
    ]),
  );
  const text = (role: keyof typeof PROCESS_FIELDS, i: number) => {
    const key = names[role];
    const value = key ? table[key]?.[i] : null;
    return typeof value === "string" || typeof value === "number" ? String(value) : "";
  };
  return ids.flatMap((id, index) =>
    axis?.include_mask?.[index] === false
      ? []
      : [
          {
            source,
            id: id as string,
            material: text("material", index),
            batch: text("batch", index),
            step: text("step", index),
            tool: text("tool", index),
            time: text("time", index),
          },
        ],
  );
}

export function processGroupKey(row: ProcessRow): string {
  return JSON.stringify([row.material, row.batch, row.step, row.tool]);
}
export function processRowKey(row: ProcessRow): string {
  return JSON.stringify([row.material, row.batch]);
}
export function processColumnKey(row: ProcessRow): string {
  return JSON.stringify([row.step, row.tool]);
}
export function processActivated(rows: ProcessRow[]): boolean {
  return ["step", "tool"].some(
    (key) => new Set(rows.map((r) => r[key as "step" | "tool"]).filter(Boolean)).size > 1,
  );
}
export function processChoices(
  rows: ProcessRow[],
  chosen: Set<string>,
  from = "",
  to = "",
): ProcessChoice {
  const result: ProcessChoice = {};
  for (const row of rows) {
    if (!Object.prototype.hasOwnProperty.call(result, row.source)) result[row.source] = [];
    if (!chosen.has(processGroupKey(row))) continue;
    if (from || to) {
      const instant = Date.parse(row.time);
      if (
        !Number.isFinite(instant) ||
        (from && instant < Date.parse(from)) ||
        (to && instant > Date.parse(to))
      )
        continue;
    }
    result[row.source].push(row.id);
  }
  return result;
}

/** Keep native scientific views as members of their actual packaged dataset. */
export function processPreviewSources(
  previews: Record<string, DataMatrixResponse> | null,
  sources: ProcessSource[],
): DatasetPlotSource[] {
  if (!previews) return [];
  const groups = new Map<number, DatasetPlotSource>();
  for (const source of sources) {
    const dataset = previews[source.key]?.dataset_preview;
    if (!dataset) continue;
    const experimentId = source.ref.kind === "experiment_file" ? source.ref.experiment_id : 0;
    let group = groups.get(experimentId);
    if (!group) {
      group = {
        experimentId,
        name: "Process selection",
        members: [],
        selectedFileCount: 0,
        totalFileCount: 0,
      };
      groups.set(experimentId, group);
    }
    group.members.push({
      fileId: source.ref.kind === "experiment_file" ? source.ref.file_id : null,
      fileName: source.label,
      dataset,
    });
    group.selectedFileCount++;
    group.totalFileCount++;
  }
  return [...groups.values()];
}
