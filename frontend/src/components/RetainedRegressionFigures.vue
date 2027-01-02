<!-- Read saved prediction rows for the run summary without recalculating evidence. -->
<template>
  <section v-for="target in targets" :key="target.name" class="retained-figures" :aria-label="`${target.name} retained predictions`">
    <h3>{{ target.name }} · {{ roleLabel }} · {{ target.rows.length }} samples</h3>
    <dl v-if="target.heldOutReference" class="reference-tiles">
      <div><dt>Test RMSE ÷ RMSECV</dt><dd>{{ target.heldOutReference.ratio.toFixed(2) }}×</dd></div>
      <div><dt>Outside ±2 × RMSECV</dt><dd>{{ target.heldOutReference.outside }} / {{ target.rows.length }}</dd></div>
    </dl>
    <p v-if="target.meanBaseline" class="held-out-baseline">
      Held-out mean-reference baseline RMSE: {{ target.meanBaseline.rmse.toPrecision(4) }} {{ target.unit }}.
      <strong v-if="target.meanBaseline.atOrBelowBaseline">The model did not improve on the constant held-out mean.</strong>
    </p>
    <div class="figure-grid">
      <figure aria-label="Predicted versus reference">
        <figcaption>Predicted versus reference</figcaption>
        <PlotlyChart :data="target.plot.data" :layout="{ ...target.plot.layout, title: undefined, margin: { l: 72, r: 24, t: 38, b: 116 }, height: 390 }" />
      </figure>
      <figure v-if="target.curvePlot" aria-label="Error versus latent variables">
        <figcaption>Error versus latent variables</figcaption>
        <PlotlyChart :data="target.curvePlot.data" :layout="{ ...target.curvePlot.layout, height: 350 }" />
      </figure>
      <figure v-else aria-label="Residuals by sample">
        <figcaption>Residuals by sample</figcaption>
        <PlotlyChart :data="target.residuals" :layout="target.residualLayout" />
      </figure>
    </div>
    <div class="figure-grid figure-grid--supporting">
      <slot name="method" />
      <ValidationLedger
        :rows="target.largest"
        :title="`${target.name}-largest-residuals`"
        :heading="role === 'cross_validation' ? 'Largest CV residuals' : 'Largest residuals'"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import PlotlyChart from "@/components/PlotlyChart.vue";
import ValidationLedger from "@/components/ValidationLedger.vue";
import { buildRegressionComparisonPlot, type ScientificPlot } from "@/utils/scientificPlots";
import { SCIENTIFIC_COLORS } from "@/theme/plotTheme";
import { evaluationRoleLabel, scientificResponseUnit } from "@/utils/scientificDisplay";
import type { ComponentSelectionSummary, RegressionStatistics, SummaryRole } from "@/utils/modelSummary";
import { extractValidationLedgerRows } from "@/utils/validationLedger";

const props = defineProps<{
  value: unknown;
  role: SummaryRole;
  statistics: RegressionStatistics[];
  componentCurve?: ComponentSelectionSummary | null;
  calibrationCv?: unknown;
  curvePlots?: Array<{ target: string; plot: ScientificPlot }>;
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
      predicted: row.predicted, residual: row.predicted - row.reference, role: props.role });
    groups.set(row.target, rows);
  }
  return [...groups].map(([name, rows]) => {
    const statistics = props.statistics.find(item => item.role === props.role && item.target === name);
    const unit = scientificResponseUnit(statistics);
    const referenceRows = extractValidationLedgerRows(props.calibrationCv)
      .filter(row => row.role === "cross_validation" && row.target === name);
    const plot = buildRegressionComparisonPlot({ data: [...rows, ...referenceRows], metadata: { target_units: unit } });
    const sorted = [...rows].sort((a, b) => a.reference - b.reference);
    const curve = props.componentCurve;
    const rmsecv = curve?.responses.find(response => response.name === name
      && (props.role === "cross_validation" || (unit ?? null) === response.unit))
      ?.rows.find(row => row.components === curve.selectedComponents)?.rmsecv;
    const band = typeof rmsecv === "number" && rmsecv > 0 && Number.isFinite(2 * rmsecv) ? 2 * rmsecv : null;
    // The retained ledger may be a preview. Only compare the complete evaluation population.
    const mean = rows.reduce((sum, row) => sum + row.reference / rows.length, 0);
    const baseline = Math.sqrt(rows.reduce((sum, row) => sum + (row.reference - mean) ** 2 / rows.length, 0));
    const meanBaseline = props.role === "held_out_test" && statistics?.n === rows.length &&
      rows.length > 1 && statistics.rmse != null && Number.isFinite(baseline)
      ? { rmse: baseline, atOrBelowBaseline: statistics.rmse >= baseline } : null;
    return {
      name, rows, plot, meanBaseline, unit,
      curvePlot: props.curvePlots?.find(item => item.target === name)?.plot,
      heldOutReference: props.role === "held_out_test" && band != null && statistics?.rmse != null
        ? { ratio: statistics.rmse / (band / 2), outside: rows.filter(row => Math.abs(row.residual) > band).length }
        : null,
      largest: [...rows].sort((a, b) => Math.abs(b.residual) - Math.abs(a.residual)).slice(0, 4),
      residuals: [{
        type: "scatter", mode: "markers", x: sorted.map((_, index) => index + 1),
        y: sorted.map(row => row.residual), text: sorted.map(row => row.sample),
        marker: { color: SCIENTIFIC_COLORS.observation },
        hovertemplate: "%{text}<br>Residual: %{y:.6g}<extra></extra>",
      }],
      residualLayout: {
        height: 350, xaxis: { title: "Samples, ordered by reference" },
        yaxis: { title: unit ? `Predicted − reference (${unit})` : "Predicted − reference", zeroline: true },
        margin: { l: 70, r: 24, t: 38, b: 62 },
        shapes: band == null ? [] : [{
          type: "rect", xref: "paper", yref: "y", x0: 0, x1: 1, y0: -band, y1: band,
          line: { color: SCIENTIFIC_COLORS.reference, dash: "dot" }, layer: "below",
        }],
        annotations: band == null ? [] : [{
          text: "±2 × RMSECV · descriptive reference", showarrow: false,
          xref: "paper", yref: "paper", x: 0.5, y: 1, yanchor: "bottom", yshift: 6,
        }],
      },
    };
  });
});
</script>

<style scoped>
.retained-figures { margin-block: 1rem; }
.figure-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr)); gap: .75rem; }
.figure-grid > :deep(figure) { margin: 0; min-width: 0; }
.reference-tiles { display: flex; gap: .75rem; flex-wrap: wrap; }
.reference-tiles div { padding: .5rem .75rem; border: 1px solid var(--surface-border); border-radius: .5rem; }
.reference-tiles dd { margin: .25rem 0 0; font-weight: 600; }
.figure-grid--supporting { margin-top: .75rem; align-items: start; }
.figure-grid figcaption { font-weight: 600; }
</style>
