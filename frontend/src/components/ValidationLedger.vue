<template>
  <section class="validation-ledger" :aria-label="heading || 'Validation ledger'">
    <header class="validation-ledger__header">
      <div>
        <h3>{{ heading || "Sample predictions" }}</h3>
        <small>{{ roleSummary }}<template v-if="singleTarget"> · {{ singleTarget }}</template></small>
      </div>
      <Button label="Download CSV" icon="pi pi-download" class="p-button-sm p-button-text" @click="download" />
    </header>
    <p v-if="calibrationOnly" class="validation-ledger__note validation-ledger__note--caution" role="note">
      Calibration fitted values.
    </p>
    <div class="validation-ledger__table-wrap">
      <table>
        <thead>
          <tr>
            <th>Sample</th><th v-if="hasTarget">Target</th><th class="num">Reference</th><th class="num">Predicted</th>
            <th v-if="hasResidual" class="num" title="Predicted minus reference">Residual (pred − ref)</th><th v-if="hasCorrect">Correct</th><th v-if="hasRole">Set</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in visibleRows" :key="row.sample + '-' + (row.target || '')">
            <td>{{ row.sample }}</td><td v-if="hasTarget">{{ row.target }}</td>
            <td class="num" :title="fullPrecisionTitle(row.reference)">{{ cell(row, row.reference) }}</td>
            <td class="num" :title="fullPrecisionTitle(row.predicted)">{{ cell(row, row.predicted) }}</td>
            <td v-if="hasResidual" class="num" :title="fullPrecisionTitle(row.residual)">{{ cell(row, row.residual, 1) }}</td>
            <td v-if="hasCorrect">{{ row.correct == null ? "Not evaluated" : row.correct ? "Yes" : "No" }}</td>
            <td v-if="hasRole" :title="row.role">{{ row.role ? evaluationRoleLabel(row.role) : "" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <small v-if="rows.length > visibleRows.length" class="validation-ledger__note">
      Showing the first {{ visibleRows.length }} rows. Download the CSV for the complete ledger at full precision.
    </small>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import Button from "primevue/button";
import { downloadText } from "@/utils/download";
import { validationLedgerCsv, type ValidationLedgerRow } from "@/utils/validationLedger";
import { columnDecimals, evaluationRoleLabel, formatMeasurement, fullPrecisionTitle } from "@/utils/scientificDisplay";

const props = defineProps<{ rows: ValidationLedgerRow[]; title?: string; heading?: string }>();
const visibleRows = computed(() => props.rows.slice(0, 200));
const targets = computed(() => [...new Set(props.rows.map((row) => row.target ?? null))]);
const singleTarget = computed(() => targets.value.length === 1 ? targets.value[0] : null);
const hasTarget = computed(() => !singleTarget.value && targets.value.some((target) => target != null));
const hasResidual = computed(() => props.rows.some((row) => row.residual != null));
const hasCorrect = computed(() => props.rows.some((row) => row.correct != null));
const roles = computed(() => [...new Set(props.rows.map((row) => row.role ?? null))]);
const hasRole = computed(() => roles.value.length > 1 && roles.value.some((role) => role != null));
const calibrationOnly = computed(() => props.rows.length > 0 && props.rows.every((row) => row.role === "calibration"));

// Reference values set the scale for each response; residuals use one extra decimal.
const decimalsByTarget = computed(() => {
  const groups = new Map<string, { reference: number[]; predicted: unknown[] }>();
  for (const row of props.rows) {
    const key = row.target ?? "";
    const values = groups.get(key) ?? { reference: [], predicted: [] };
    if (typeof row.reference === "number" && Number.isFinite(row.reference)) values.reference.push(row.reference);
    values.predicted.push(row.predicted);
    groups.set(key, values);
  }
  return new Map([...groups].map(([key, values]) => [
    key, columnDecimals(values.reference.length ? values.reference : values.predicted),
  ]));
});
const cell = (row: ValidationLedgerRow, value: unknown, extraDecimals = 0): string =>
  formatMeasurement(value, (decimalsByTarget.value.get(row.target ?? "") ?? 0) + extraDecimals);

const roleSummary = computed(() => {
  const counts = new Map<string, number>();
  for (const row of props.rows) {
    const label = row.role ? evaluationRoleLabel(row.role) : "Unlabelled";
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  const total = `${props.rows.length} sample-level prediction${props.rows.length === 1 ? "" : "s"}`;
  return counts.size && roles.value.some((role) => role != null)
    ? `${total} · ${[...counts].map(([label, count]) => `${count} ${label.toLowerCase()}`).join(", ")}`
    : total;
});

function download(): void {
  downloadText(validationLedgerCsv(props.rows), `${props.title ?? "validation-ledger"}.csv`, "text/csv;charset=utf-8");
}
</script>

<style scoped>
.validation-ledger { margin: 1rem 0; border: 1px solid var(--surface-border); border-radius: 8px; padding: 0.75rem; }
.validation-ledger__header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem 1rem; }
.validation-ledger h3 { margin: 0; }
.validation-ledger__table-wrap { max-height: 22rem; overflow: auto; margin-top: 0.5rem; }
.validation-ledger table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
.validation-ledger th, .validation-ledger td { padding: 0.35rem 0.5rem; border-bottom: 1px solid var(--surface-border); text-align: left; white-space: nowrap; }
.validation-ledger .num { text-align: right; font-variant-numeric: tabular-nums; }
.validation-ledger__note { display: block; margin-top: 0.5rem; color: var(--text-color-secondary); }
.validation-ledger__note--caution { margin: 0.5rem 0 0; padding: 0.5rem 0.75rem; border-left: 3px solid var(--ss-warning); background: var(--surface-ground); color: var(--text-color); font-size: 0.85rem; }
@media (max-width: 480px) {
  .validation-ledger th, .validation-ledger td { padding-inline: .25rem; }
  .validation-ledger th { white-space: normal; }
}
</style>
