<!-- Read saved prediction rows for the run summary without recalculating evidence. -->
<template>
  <section v-for="target in targets" :key="target.name" class="retained-figures" :aria-label="`${target.name} retained predictions`">
    <h3>{{ target.name }} · {{ roleLabel }} · {{ target.rows.length }} samples</h3>
    <div class="figure-grid">
      <figure aria-label="Predicted versus reference">
        <PlotlyChart :data="target.plot.data" :layout="target.plot.layout" />
      </figure>
      <figure aria-label="Residuals by sample">
        <figcaption>Residuals by sample</figcaption>
        <PlotlyChart :data="target.residuals" :layout="target.residualLayout" />
      </figure>
    </div>
    <ValidationLedger
      :rows="target.largest"
      :title="`${target.name}-largest-residuals`"
      heading="Largest residuals"
    />
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import PlotlyChart from "@/components/PlotlyChart.vue";
import ValidationLedger from "@/components/ValidationLedger.vue";
import { buildRegressionComparisonPlot } from "@/utils/scientificPlots";
import { SCIENTIFIC_COLORS } from "@/theme/plotTheme";
import { evaluationRoleLabel, scientificResponseUnit } from "@/utils/scientificDisplay";
import type { ComponentSelectionSummary, RegressionStatistics, SummaryRole } from "@/utils/modelSummary";
import { extractValidationLedgerRows } from "@/utils/validationLedger";

const props = defineProps<{
  value: unknown;
  role: SummaryRole;
  statistics: RegressionStatistics[];
  componentCurve?: ComponentSelectionSummary | null;
}>();
const roleLabel = computed(() => evaluationRoleLabel(props.role));
const targets = computed(() => {
  const groups = new Map<string, Array<{
    sample: string; target: string; reference: number; predicted: number; residual: number; role: SummaryRole;
  }>>();
  for (const row of extractValidationLedgerRows(props.value)) {
    if (row.role !== props.role || !row.target || typeof row.reference !== "number"
      || typeof row.predicted !== "number" || typeof row.residual !== "number") continue;
    const rows = groups.get(row.target) ?? [];
    rows.push({ sample: row.sample, target: row.target, reference: row.reference,
      predicted: row.predicted, residual: row.residual, role: props.role });
    groups.set(row.target, rows);
  }
  return [...groups].map(([name, rows]) => {
    const unit = scientificResponseUnit(props.statistics.find(item => item.role === props.role && item.target === name));
    const plot = buildRegressionComparisonPlot({ data: rows, metadata: { target_units: unit } });
    const sorted = [...rows].sort((a, b) => a.reference - b.reference);
    const curve = props.componentCurve;
    const rmsecv = unit && curve?.responses.find(response => response.name === name && response.unit === unit)
      ?.rows.find(row => row.components === curve.selectedComponents)?.rmsecv;
    const band = typeof rmsecv === "number" && rmsecv > 0 && Number.isFinite(2 * rmsecv) ? 2 * rmsecv : null;
    return {
      name, rows, plot,
      largest: [...rows].sort((a, b) => Math.abs(b.residual) - Math.abs(a.residual)).slice(0, 4),
      residuals: [{
        type: "scatter", mode: "markers", x: sorted.map((_, index) => index + 1),
        y: sorted.map(row => row.residual), text: sorted.map(row => row.sample),
        marker: { color: SCIENTIFIC_COLORS.observation },
        hovertemplate: "%{text}<br>Residual: %{y:.6g}<extra></extra>",
      }],
      residualLayout: {
        height: 350, xaxis: { title: "Samples, ordered by reference" },
        yaxis: { title: unit ? `Reference − predicted (${unit})` : "Reference − predicted", zeroline: true },
        margin: { l: 70, r: 24, t: 22, b: 62 },
        shapes: band == null ? [] : [{
          type: "rect", xref: "paper", yref: "y", x0: 0, x1: 1, y0: -band, y1: band,
          line: { color: SCIENTIFIC_COLORS.reference, dash: "dot" }, layer: "below",
          label: { text: "±2 × RMSECV · descriptive reference" },
        }],
      },
    };
  });
});
</script>

<style scoped>
.retained-figures { margin-block: 1rem; }
.figure-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr)); gap: .75rem; }
.figure-grid figure { margin: 0; min-width: 0; }
.figure-grid figcaption { font-weight: 600; }
</style>
