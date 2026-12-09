<template>
  <section
    v-if="active || loading || error"
    class="process-selection"
    aria-label="Process group selection"
  >
    <details v-if="active" open>
      <summary>
        Process selection <span>{{ selectedCount }} / {{ rows.length }} spectra</span>
      </summary>
      <div class="process-filters">
        <label v-for="field in fields" :key="field.key"
          >{{ field.label }}
          <select
            v-model="filters[field.key]"
            :aria-label="`Filter ${field.label.toLowerCase()}`"
            :disabled="disabled"
          >
            <option value="">All</option>
            <option v-for="value in values(field.key)" :key="value" :value="value">
              {{ value || "Not recorded" }}
            </option>
          </select>
        </label>
        <label
          >From (UTC)<input
            v-model="from"
            type="datetime-local"
            aria-label="Process time from UTC"
            :disabled="disabled"
        /></label>
        <label
          >To (UTC)<input
            v-model="to"
            type="datetime-local"
            aria-label="Process time to UTC"
            :disabled="disabled"
        /></label>
      </div>
      <div class="process-actions">
        <button type="button" :disabled="disabled" @click="chooseAll">Select all</button>
        <button type="button" :disabled="disabled" @click="chosen = new Set()">Clear</button>
        <small
          >Click a group to select its spectra. Hover for source, tool and recorded time.</small
        >
      </div>
      <div class="process-matrix">
        <table>
          <thead>
            <tr>
              <th>Material / batch</th>
              <th v-for="column in columns" :key="column.key">
                {{ column.step || "Step not recorded"
                }}<small>{{ column.tool || "Tool not recorded" }}</small>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="batch in batches" :key="batch.key">
              <th>
                {{ batch.material || "Material not recorded"
                }}<small>{{ batch.batch || "Batch not recorded" }}</small>
              </th>
              <td v-for="column in columns" :key="column.key">
                <button
                  v-if="cell(batch.key, column.key).length"
                  type="button"
                  :aria-label="cellLabel(batch.key, column.key)"
                  :title="cellTitle(batch.key, column.key)"
                  :aria-pressed="cellSelected(batch.key, column.key)"
                  :disabled="disabled"
                  :class="{ chosen: cellSelected(batch.key, column.key) }"
                  @click="toggle(batch.key, column.key)"
                >
                  {{ cellCount(batch.key, column.key) }} spectra</button
                ><span v-else class="missing">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="batches.length >= 100" class="process-note">
        Showing up to 100 batches. Select all includes groups outside this window; use filters to
        narrow the matrix.
      </p>
      <p v-if="from || to" class="process-note">
        Time bounds use recorded UTC timestamps; observations without a parseable time are omitted.
      </p>
      <p v-if="sampledPreview" class="process-note" role="status">
        Large-source preview is sampled. The selection contains {{ selectedCount }} spectra.
      </p>
      <p v-if="selectedCount === 0" role="status">No spectra selected.</p>
      <slot :choices="choices" />
    </details>
    <p v-if="loading" role="status">Loading process groups…</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useDataStore } from "@/stores/data";
import type { DataMatrixResponse } from "@/stores/data";
import {
  processActivated,
  processChoices,
  processColumnKey,
  processGroupKey,
  processRowKey,
  processRows,
} from "@/utils/processSelection";
import type { ProcessChoice, ProcessRow, ProcessSource } from "@/utils/processSelection";

const props = defineProps<{
  sources: ProcessSource[];
  allowedSampleIds?: string[] | null;
  scopeKey: string;
  disabled?: boolean;
}>();
const emit = defineEmits<{
  selection: [value: ProcessChoice | null];
  preview: [value: Record<string, DataMatrixResponse> | null];
}>();
const store = useDataStore();
const rows = ref<ProcessRow[]>([]),
  loading = ref(false),
  error = ref("");
const sampledPreview = ref(false);
const chosen = ref(new Set<string>()),
  from = ref(""),
  to = ref("");
const filters = reactive({ material: "", batch: "", step: "", tool: "" });
const fields = [
  { key: "material", label: "Material" },
  { key: "batch", label: "Batch" },
  { key: "step", label: "Step" },
  { key: "tool", label: "Tool" },
] as const;
const active = computed(() => processActivated(rows.value));
const visible = computed(() =>
  rows.value.filter((row) => fields.every(({ key }) => !filters[key] || row[key] === filters[key])),
);
const choices = computed(() =>
  processChoices(visible.value, chosen.value, utc(from.value), utc(to.value)),
);
const selectedCount = computed(() =>
  Object.values(choices.value).reduce((n, ids) => n + ids.length, 0),
);
const batches = computed(() =>
  [
    ...new Map(
      visible.value.map((row) => [
        processRowKey(row),
        { key: processRowKey(row), material: row.material, batch: row.batch },
      ]),
    ).values(),
  ].slice(0, 100),
);
const columns = computed(() =>
  [
    ...new Map(
      visible.value.map((row) => [
        processColumnKey(row),
        { key: processColumnKey(row), step: row.step, tool: row.tool },
      ]),
    ).values(),
  ].slice(0, 40),
);
function utc(value: string) {
  return value ? `${value}Z` : "";
}
function values(key: keyof typeof filters) {
  return [...new Set(rows.value.map((row) => row[key]))].filter(Boolean).sort();
}
const cells = computed(() => {
  const result = new Map<string, ProcessRow[]>();
  for (const row of visible.value) {
    const key = JSON.stringify([processRowKey(row), processColumnKey(row)]);
    if (!result.has(key)) result.set(key, []);
    result.get(key)!.push(row);
  }
  return result;
});
function cell(batch: string, column: string) {
  return cells.value.get(JSON.stringify([batch, column])) ?? [];
}
function cellSelected(batch: string, column: string) {
  return cell(batch, column).every((row) => chosen.value.has(processGroupKey(row)));
}
function cellCount(batch: string, column: string) {
  return cell(batch, column).length;
}
function cellLabel(batch: string, column: string) {
  const row = cell(batch, column)[0];
  return `${row?.material || "Material not recorded"} · ${row?.batch || "Batch not recorded"} · step ${row?.step || "not recorded"} · ${row?.tool || "Tool not recorded"}`;
}
function cellTitle(batch: string, column: string) {
  const group = cell(batch, column),
    times = group
      .map((r) => r.time)
      .filter(Boolean)
      .sort();
  const names = [
    ...new Set(group.map((r) => props.sources.find((s) => s.key === r.source)?.label ?? r.source)),
  ];
  return `${cellLabel(batch, column)}\n${group.length} spectra\n${times[0] || "Time not recorded"}${times.length ? ` – ${times[times.length - 1]}` : ""}\n${names.join("\n")}`;
}
function toggle(batch: string, column: string) {
  const selected = cellSelected(batch, column),
    next = new Set(chosen.value);
  for (const row of cell(batch, column)) {
    if (selected) next.delete(processGroupKey(row));
    else next.add(processGroupKey(row));
  }
  chosen.value = next;
}
function chooseAll() {
  chosen.value = new Set(rows.value.map(processGroupKey));
  for (const { key } of fields) filters[key] = "";
  from.value = "";
  to.value = "";
}
let generation = 0,
  previewGeneration = 0;
watch(
  () => JSON.stringify([props.scopeKey, props.sources, props.allowedSampleIds]),
  async () => {
    const ticket = ++generation;
    previewGeneration++;
    rows.value = [];
    error.value = "";
    loading.value = props.sources.length > 0;
    emit("selection", null);
    emit("preview", null);
    try {
      const loaded = await Promise.all(
        props.sources.map(async (source) => ({
          source,
          matrix: await store.fetchDataMatrix(source.ref),
        })),
      );
      if (ticket !== generation) return;
      const admitted = loaded.map(({ source, matrix }) => processRows(source.key, matrix));
      // Never offer a partial catalogue as complete source membership.
      if (admitted.some((value, i) => !value.length && loaded[i].matrix.total_rows > 0)) return;
      const allowed = props.allowedSampleIds == null ? null : new Set(props.allowedSampleIds);
      rows.value = admitted.flat().filter((row) => allowed === null || allowed.has(row.id));
      chooseAll();
    } catch {
      if (ticket === generation)
        error.value =
          "Process groups could not be loaded. Existing source previews remain available.";
    } finally {
      if (ticket === generation) loading.value = false;
    }
  },
  { immediate: true },
);
watch(
  () => JSON.stringify([active.value, choices.value]),
  async () => {
    const ticket = ++previewGeneration,
      sourceTicket = generation;
    if (!active.value) {
      emit("selection", null);
      emit("preview", null);
      return;
    }
    const selection: ProcessChoice = Object.fromEntries(
      props.sources.map((source) => [source.key, choices.value[source.key] ?? []]),
    );
    emit("selection", selection);
    emit("preview", null);
    sampledPreview.value = false;
    try {
      const snapshots = await Promise.all(
        props.sources
          .filter((source) => selection[source.key]?.length)
          .map(
            async (source) =>
              [
                source.key,
                await store.fetchDataMatrix({ ...source.ref, sample_ids: selection[source.key] }),
              ] as const,
          ),
      );
      if (ticket === previewGeneration && sourceTicket === generation) {
        sampledPreview.value = snapshots.some(
          ([, matrix]) => matrix.dataset_preview?.metadata?.data_truncated === true,
        );
        emit("preview", Object.fromEntries(snapshots));
      }
    } catch {
      if (ticket === previewGeneration)
        error.value =
          "The selected process preview is unavailable. Change the selection or reload the source.";
    }
  },
  { immediate: true },
);
</script>
<style scoped>
.process-selection {
  margin: 1rem 0;
  padding: 1rem;
  border: 1px solid var(--ss-border-strong);
  border-radius: 8px;
  background: var(--ss-surface);
}
summary {
  cursor: pointer;
  font-weight: 600;
}
summary span {
  margin-left: 1rem;
  color: var(--ss-text-muted);
  font-weight: normal;
}
.process-filters,
.process-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin-top: 0.8rem;
  align-items: end;
}
.process-filters label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.8rem;
}
select,
input,
button {
  color: var(--ss-text);
  background: var(--ss-surface);
  border: 1px solid var(--ss-border-strong);
  border-radius: 4px;
  padding: 0.35rem;
}
button {
  cursor: pointer;
}
button.chosen {
  background: var(--ss-control-primary);
  color: var(--ss-control-primary-text);
}
.process-matrix {
  overflow: auto;
  max-height: 340px;
  margin-top: 0.8rem;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}
th,
td {
  padding: 0.4rem;
  text-align: left;
  border-bottom: 1px solid var(--ss-border);
}
th small {
  display: block;
  font-weight: normal;
  color: var(--ss-text-muted);
}
.process-note,
.process-actions small,
.missing {
  color: var(--ss-text-muted);
  font-size: 0.8rem;
}
</style>
