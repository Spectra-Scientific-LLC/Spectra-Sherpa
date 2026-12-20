<template>
  <section v-if="models.length > 1" class="run-models" aria-label="Models fitted in this run">
    <h3>Models in this run</h3>
    <div class="run-models__scroll">
      <table>
        <thead>
          <tr><th>Model</th><th>Method</th><th>Preparation</th><th>Held-out RMSE</th><th>Held-out samples</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.id">
            <th scope="row" :title="`Step ${row.step} · ${row.id}`">{{ row.name }}</th>
            <td>{{ row.method }}</td>
            <td>{{ row.preparation }}</td>
            <td>{{ row.rmse }}</td>
            <td>{{ row.samples }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="total > models.length">Only the first {{ models.length }} of {{ total }} models are listed. Every model stays under Open model.</p>
    <p>Compare these errors only between models scored on the same held-out samples.</p>
    <p v-if="detailed">The title and the scores below describe <strong>{{ detailed }}</strong> only.</p>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { RegressionStatistics } from '@/utils/modelSummary';
import { runModelRows, type RunModel } from '@/utils/runModels';

const props = defineProps<{ models: RunModel[]; /** Models the run produced, listed or not. */ total: number; /** Null while the saved scores are still loading. */
  regression: RegressionStatistics[] | null; stepLabels: Record<string, string>;
  /** Training step that the rest of the page describes. */
  detailedStep?: string | null }>();
const rows = computed(() => runModelRows(props.models, props.regression, props.stepLabels));
const detailed = computed(() => rows.value.find(row => row.step === props.detailedStep)?.name);
</script>

<style scoped>
.run-models { margin-bottom: 1rem; padding: 1rem 1.5rem; border-radius: 10px; background: var(--surface-card); }
.run-models h3 { margin-top: 0; }
.run-models__scroll { overflow-x: auto; }
.run-models table { border-collapse: collapse; width: 100%; }
.run-models thead th { white-space: nowrap; }
.run-models th, .run-models td { padding: 0.35rem 0.75rem 0.35rem 0; text-align: left; vertical-align: top; }
</style>
