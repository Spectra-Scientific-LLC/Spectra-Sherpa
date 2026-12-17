<template>
  <section class="pca-review" aria-label="PCA plasma-label review">
    <h3>PCA plasma-label review</h3>
    <p>Review etch, passivation and Gas1-like spectra in PCA score space. Background-like frames are excluded from proposed changes and these plots.</p>
    <button type="button" :disabled="busy || !entry" @click="run">{{ busy ? 'Fitting PCA and classifying recorded frames…' : 'Run PCA label review for this day' }}</button>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="result">
      <p role="status">{{ result.counts.proposed_changes.toLocaleString() }} proposed frame-label changes · {{ result.counts.uncertain_frames.toLocaleString() }} uncertain frames retained unchanged.</p>
      <p>{{ (100 * (result.heldout_seed_agreement ?? 0)).toFixed(1) }}% seed-label agreement on {{ result.heldout_count }} spectra from held-out wafer groups. This checks consistency with gas/time labels, not independent classification accuracy.</p>
      <p>8 mean-centered PCs · {{ (100 * result.explained_variance.reduce((a, b) => a + b, 0)).toFixed(1) }}% variance retained · {{ result.plasma_anchor_count }} plasma anchor spectra. Proposals require all 7 neighbors to agree and pass distance/residual checks. No temporal smoothing.</p>
      <button type="button" @click="emit('apply')">Use PCA-suggested labels in the time plot</button>
      <p>The gas/time labels, source files and existing saved portfolios remain unchanged. The model and proposed label layer are saved locally.</p>
      <PlotlyChart :data="scatter" :layout="layout" :config="{ displayModeBar: true, displaylogo: false }" />
      <table v-if="result.changes.length" aria-label="Proposed label changes">
        <thead><tr><th>Gas/time label</th><th>Proposed spectral label</th><th>Frames</th></tr></thead>
        <tbody><tr v-for="change in result.changes" :key="`${change.original_label}:${change.proposed_label}`"><td>{{ change.original_label }}</td><td>{{ change.proposed_label }}</td><td>{{ change.count.toLocaleString() }}</td></tr></tbody>
      </table>
      <details><summary>Inspect first {{ result.candidates.length }} proposed changes</summary>
        <div class="candidates"><table aria-label="Candidate frame relabeling">
          <thead><tr><th>Recording</th><th>Acquisition</th><th>Time (UTC)</th><th>Original</th><th>Proposed</th><th>Neighbor vote</th></tr></thead>
          <tbody><tr v-for="row in result.candidates" :key="`${row.wafer}:${row.acquisition}`"><td>{{ row.wafer }}</td><td>{{ row.acquisition }}</td><td>{{ new Date(row.timestamp * 1000).toISOString() }}</td><td>{{ row.original_label }}</td><td>{{ row.proposed_label }}</td><td>{{ (row.vote_fraction * 100).toFixed(0) }}%</td></tr></tbody>
        </table></div>
      </details>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import api from '@/api/client';
import PlotlyChart from '@/components/PlotlyChart.vue';
import { useScopedRequest } from '@/composables/useScopedRequest';
import { seriesPalette } from '@/utils/colors';
import { getErrorMessage } from '@/utils/errors';
import type { StepEntry } from './composables/useProcessingStepSelection';
type Review = {
  review_id: string; date: string; counts: Record<string, number>; heldout_seed_agreement: number | null;
  heldout_count: number; plasma_anchor_count: number; explained_variance: number[];
  scores: {pc1:number; pc2:number; label:string; wafer:string; acquisition:number}[];
  changes: {original_label:string; proposed_label:string; count:number}[];
  candidates: {wafer:string; acquisition:number; timestamp:number; original_label:string; proposed_label:string; vote_fraction:number}[];
};
const props = defineProps<{ entry?: StepEntry; scopeKey: string }>();
const emit = defineEmits<{ ready: []; apply: [] }>();
const busy = ref(false), error = ref<string | null>(null), result = ref<Review | null>(null);
const requests = useScopedRequest(() => [props.scopeKey, props.entry?.experimentId, props.entry?.file.id], () => {
  result.value = null; busy.value = false; error.value = null;
});
watch(() => [props.scopeKey, props.entry?.experimentId, props.entry?.file.id], async () => {
  const e = props.entry;
  if (!e) return;
  const ticket = requests.begin();
  try {
    const response = await api.get<Review | null>(`/experiments/${e.experimentId}/files/${e.file.id}/bosch-pca-review`, {signal: ticket.signal});
    if (ticket.isCurrent() && response.data) { result.value = response.data; emit('ready'); }
  } catch (reason) { if (ticket.isCurrent()) error.value = getErrorMessage(reason, 'Saved review unavailable'); }
}, {immediate:true});
async function run() {
  const e = props.entry;
  if (!e) return;
  const ticket = requests.begin(); busy.value = true; error.value = null;
  try {
    const response = await api.post<Review>(`/experiments/${e.experimentId}/files/${e.file.id}/bosch-pca-review`, null,
      { timeout: 600000, signal: ticket.signal });
    if (ticket.isCurrent()) { result.value = response.data; emit('ready'); }
  } catch (reason) { if (ticket.isCurrent()) error.value = getErrorMessage(reason, 'PCA label review failed'); }
  finally { if (ticket.isCurrent()) busy.value = false; }
}
const scatter = computed(() => ['etch', 'passivation', 'gas1_plasma'].map((label, i) => {
  const rows = result.value?.scores.filter(row => row.label === label) ?? [];
  return { type: 'scatter', mode: 'markers', name: label, x: rows.map(row => row.pc1), y: rows.map(row => row.pc2),
    customdata: rows.map(row => `${row.wafer} acquisition ${row.acquisition}`),
    marker: { color: seriesPalette('classes')[i], size: 5 },
    hovertemplate: '%{customdata}<br>PC1: %{x}<br>PC2: %{y}<extra>%{fullData.name}</extra>' };
}));
const layout = { height: 400, xaxis: {title:{text:'PC1 score'}}, yaxis: {title:{text:'PC2 score'}},
  margin: {t:25,b:60,l:70,r:20}, showlegend: true };
</script>
<style scoped>
.pca-review { margin-top: 1.5rem; border-top: 1px solid var(--ss-border-strong); padding-top: 1rem; }
button { padding: 0.6rem; background: var(--ss-surface); color: var(--ss-text); border: 1px solid var(--ss-border-strong); border-radius: 4px; cursor: pointer; }
table { width: 100%; text-align: left; border-collapse: collapse; margin-top: 1rem; }
td, th { border-bottom: 1px solid var(--ss-border-strong); padding: 0.4rem; }
.candidates { overflow: auto; max-height: 24rem; }
</style>
