<template>
  <section v-if="traces.length" aria-label="Application predictions">
    <dl class="application-headline">
      <div><dt>Predictions</dt><dd>{{ view.rows.length }}</dd></div>
      <div><dt>Outside T² or Q limit</dt><dd>{{ screened ? flagged.length : 'Unavailable' }}</dd></div>
    </dl>
    <div class="application-figures">
      <figure>
        <figcaption>Predictions by sample</figcaption>
        <PlotlyChart :data="traces" :layout="layout" />
      </figure>
      <ApplicabilityPlot v-if="screened" :view="view" :sample-ids="sampleIds" />
      <p v-else role="note">The saved run has no fitted T² and Q screen for these samples.</p>
    </div>
    <section v-if="screened && flagged.length">
      <h3>Flagged samples</h3>
      <ul>
        <li v-for="row in flagged.slice(0, 6)" :key="row.sampleIndex">
          {{ sampleIds?.[row.sampleIndex] ?? `Source row ${row.sampleIndex + 1}` }}
          · T² {{ scientificScalar(row.t2) }} · Q {{ scientificScalar(row.q) }}
        </li>
      </ul>
      <p v-if="flagged.length > 6">Showing six flagged samples. The complete results are in the table below.</p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import ApplicabilityPlot from "@/components/ApplicabilityPlot.vue";
import PlotlyChart from "@/components/PlotlyChart.vue";
import { scientificScalar } from "@/utils/scientificDisplay";
import { SCIENTIFIC_COLORS } from "@/theme/plotTheme";
import type { ApplicationTrustView } from "@/utils/applicationTrust";

const props = defineProps<{ view: ApplicationTrustView; heading: string; sampleIds?: string[] }>();
const statuses = {
  within_global_screen: { label: "Within fitted screen", color: SCIENTIFIC_COLORS.observation },
  outside_global_screen: { label: "Outside fitted screen", color: SCIENTIFIC_COLORS.alert },
  unavailable: { label: "Screen unavailable", color: SCIENTIFIC_COLORS.observation },
} as const;
const screened = computed(() => props.view.rows.length > 0 && props.view.rows.every(
  row => row.status !== "unavailable" && row.t2 != null && row.q != null,
));
const flagged = computed(() => props.view.rows.filter(row => row.status === "outside_global_screen"));
const traces = computed(() => {
  const rows = props.view.rows.map(row => ({
    ...row,
    value: Array.isArray(row.prediction) && row.prediction.length === 1 ? row.prediction[0] : row.prediction,
  }));
  if (rows.some(row => typeof row.value !== "number" || !Number.isFinite(row.value))) return [];
  return (Object.keys(statuses) as Array<keyof typeof statuses>).flatMap(status => {
    const matches = rows.filter(row => row.status === status);
    if (!matches.length) return [];
    return [{
      type: "scatter", mode: "markers", name: statuses[status].label,
      marker: { color: statuses[status].color },
      x: matches.map(row => row.sampleIndex + 1),
      y: matches.map(row => row.value),
      text: matches.map(row => props.sampleIds?.[row.sampleIndex] ?? `Source row ${row.sampleIndex + 1}`),
      hovertemplate: "%{text}<br>Prediction: %{y:.6g}<extra>%{fullData.name}</extra>",
    }];
  });
});
const layout = computed(() => ({
  height: 325,
  xaxis: { title: "Source row" },
  yaxis: { title: props.heading },
  margin: { l: 78, r: 20, t: 16, b: 62 },
}));
</script>

<style scoped>
.application-headline, .application-figures { display: grid; gap: .75rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr)); }
.application-headline div { padding: .65rem; border: 1px solid var(--surface-border); border-radius: .5rem; }
.application-headline dd { margin: .25rem 0 0; font-size: 1.25rem; font-weight: 600; }
.application-figures figure { margin: 0; min-width: 0; }
.application-figures figcaption { font-weight: 600; }
</style>
