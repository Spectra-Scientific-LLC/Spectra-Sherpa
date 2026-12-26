<script setup lang="ts">
import { doiUrl, publicationLabels, type TemplatePublication } from "@/composables/useTemplateProvenanceFilter";


defineProps<{ publication: TemplatePublication }>();
</script>

<template>
  <div class="publication-summary" :class="publication.status" data-testid="publication-summary">
    <p class="publication-citation">
      <span class="publication-badge">
        Reference preview · {{ publicationLabels[publication.status] }}
      </span>
      {{ publication.citation }} ·
      <a :href="doiUrl(publication.doi)" target="_blank" rel="noopener noreferrer">doi:{{ publication.doi }}</a>
    </p>
    <p class="publication-result">{{ publication.result }}</p>
    <table v-if="publication.comparisons.length" class="publication-comparisons">
      <thead>
        <tr>
          <th scope="col">Metric</th>
          <th scope="col">Paper</th>
          <th scope="col">Sherpa reference</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in publication.comparisons" :key="row.metric">
          <th scope="row">{{ row.metric }}</th>
          <td>{{ row.paper }}</td>
          <td>{{ row.sherpa }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="publication.reason" class="publication-reason">
      <strong>{{ publication.status === "partly_reproduced" ? "Why partial:" : "Comparison notes:" }}</strong> {{ publication.reason }}
    </p>
    <details class="publication-protocol">
      <summary>Published protocol</summary>
      <p>{{ publication.protocol }}</p>
    </details>
  </div>
</template>

<style scoped>
.publication-summary {
  display: grid;
  gap: 0.4rem;
  margin-top: 0.35rem;
  font-size: 0.82rem;
}

.publication-citation,
.publication-result,
.publication-reason {
  margin: 0;
}

.publication-badge {
  display: inline-block;
  margin-right: 0.35rem;
  padding: 0.05rem 0.45rem;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 600;
}

.reproduced .publication-badge {
  background: var(--ss-success-surface);
  color: var(--ss-success-strong);
}

.not_reproduced .publication-badge {
  background: var(--surface-ground);
  color: var(--text-color-secondary);
}

.publication-comparisons {
  border-collapse: collapse;
  font-variant-numeric: tabular-nums;
}

.publication-comparisons th,
.publication-comparisons td {
  padding: 0.15rem 0.6rem 0.15rem 0;
  text-align: left;
  vertical-align: top;
}

.publication-comparisons td,
.publication-comparisons thead th {
  overflow-wrap: normal;
}

.publication-comparisons thead th {
  color: var(--text-color-secondary);
  font-weight: 600;
}

.publication-comparisons tbody th {
  font-weight: 500;
}

.publication-protocol summary {
  cursor: pointer;
  color: var(--text-color-secondary);
}

.publication-protocol p {
  margin: 0.25rem 0 0;
}
</style>
