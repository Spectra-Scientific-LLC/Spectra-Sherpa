<!-- Show retained T² and Q together while preserving the fitted screen's scope. -->
<template>
  <figure v-if="traces.length" class="applicability-plot" aria-label="Retained applicability screen">
    <figcaption>T² versus Q · {{ sampleCount }} screened samples</figcaption>
    <PlotlyChart :data="traces" :layout="layout" />
  </figure>
</template>

<script setup lang="ts">
import { computed } from "vue";
import PlotlyChart from "@/components/PlotlyChart.vue";
import { SCIENTIFIC_COLORS } from "@/theme/plotTheme";
import type { ApplicationTrustView } from "@/utils/applicationTrust";

const props = defineProps<{ view: ApplicationTrustView; sampleIds?: string[] | null }>();
const colors = {
  within_global_screen: SCIENTIFIC_COLORS.observation,
  outside_global_screen: SCIENTIFIC_COLORS.alert,
};
const labels = { within_global_screen: "Within fitted screen", outside_global_screen: "Outside fitted screen" };
const traces = computed(() => (Object.keys(labels) as (keyof typeof labels)[]).flatMap(status => {
  const rows = props.view.rows.filter(row => row.status === status && row.t2 != null && row.q != null);
  if (!rows.length) return [];
  return [{
    type: "scatter", mode: "markers",
    x: rows.map(row => row.t2),
    y: rows.map(row => row.q),
    text: rows.map(row => props.sampleIds?.[row.sampleIndex] ?? `Source row ${row.sampleIndex + 1}`),
    marker: { color: colors[status] },
    name: labels[status],
    hovertemplate: "%{text}<br>T²: %{x:.6g}<br>Q: %{y:.6g}<extra>%{fullData.name}</extra>",
  }];
}));
const sampleCount = computed(() => traces.value.reduce((sum, trace) => sum + trace.x.length, 0));
const layout = computed(() => ({
  height: 325,
  xaxis: { title: "Hotelling T²" },
  yaxis: { title: "Q residual" },
  margin: { l: 66, r: 20, t: 16, b: 62 },
  showlegend: true,
  shapes: [
    ...(props.view.t2Limit == null ? [] : [{
      type: "line", xref: "x", yref: "paper", x0: props.view.t2Limit, x1: props.view.t2Limit,
      y0: 0, y1: 1, line: { color: SCIENTIFIC_COLORS.reference, dash: "dot" },
      label: { text: "T² limit" },
    }]),
    ...(props.view.qLimit == null ? [] : [{
      type: "line", xref: "paper", yref: "y", x0: 0, x1: 1,
      y0: props.view.qLimit, y1: props.view.qLimit, line: { color: SCIENTIFIC_COLORS.reference, dash: "dot" },
      label: { text: "Q limit" },
    }]),
  ],
}));
</script>

<style scoped>
.applicability-plot { margin: .75rem 0; min-width: 0; }
.applicability-plot figcaption { font-weight: 600; }
</style>
