<template>
  <section id="retained-observation-exclusions" aria-label="Retained workflow observation exclusions" class="retained-population-summary">
    <span v-if="!summary?.sources.length" title="No verified source map for this run. Current exclusions are not substituted.">Exclusions unavailable</span>
    <div v-for="source in summary?.sources ?? []" :key="source.nodeId" class="retained-population-source">
      <strong :title="source.nodeId">{{ labels?.[source.nodeId] || source.nodeId }}</strong>
      <template v-if="source.available">
        <span title="Observations in the source">n = {{ source.sourceCount }}</span>
        <span title="Used in the retained source result. Downstream use may differ.">used {{ source.usedCount }}</span>
        <span title="Excluded from the retained source result, not the current workflow.">excluded {{ source.excludedCount }}<template v-if="source.partitionSummary"> ({{ source.partitionSummary }})</template></span>
      </template>
      <span v-else title="Sample map unavailable">
        <template v-if="hasRecordedCounts">Sample counts not recorded for {{ labels?.[source.nodeId] || source.nodeId }}.</template>
        <template v-else>Counts unavailable</template>
      </span>
      <button v-if="source.available" type="button" :aria-label="`View excluded observations from ${labels?.[source.nodeId] || source.nodeId}`" @click="$emit('inspect', source.nodeId)">View exclusions</button>
      <button v-if="source.available" type="button" :aria-label="`Download retained row map ${source.nodeId}`" title="Download the complete retained map" @click="$emit('download', source.nodeId)">JSON</button>
    </div>
    <MethodHelp v-if="summary?.sources.length" topic="workflowExclusions" label="Recorded exclusions"
      context="Counts recorded when this run executed, per Load Data source and before any branch filter. Current workflow edits are not shown." />
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import MethodHelp from '@/components/MethodHelp.vue';
import { retainedPopulationView } from '@/utils/retainedPopulationSummary';
const props = defineProps<{ value: unknown; runId: number; labels?: Record<string, string> }>();
defineEmits<{ inspect: [nodeId: string]; download: [nodeId: string] }>();
const summary = computed(() => retainedPopulationView(props.value, props.runId));
const hasRecordedCounts = computed(() => summary.value?.sources.some((source) => source.available));
</script>

<style scoped>
.retained-population-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; margin-block: 0.5rem; }
.retained-population-source { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
</style>
