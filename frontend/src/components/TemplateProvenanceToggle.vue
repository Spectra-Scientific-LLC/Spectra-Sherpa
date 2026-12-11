<script setup lang="ts">
import { computed } from "vue";
import {
  TEMPLATE_PROVENANCE_OPTIONS,
  type TemplateProvenance,
} from "@/composables/useTemplateProvenanceFilter";

const model = defineModel<TemplateProvenance>({ required: true });
const props = defineProps<{ counts: Record<TemplateProvenance, number> }>();

const options = computed(() =>
  TEMPLATE_PROVENANCE_OPTIONS.map((option) => ({ ...option, count: props.counts[option.value] ?? 0 })),
);
</script>

<template>
  <div class="provenance-toggle" role="radiogroup" aria-label="Show generic or publication starters">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      role="radio"
      class="provenance-option"
      :class="{ active: model === option.value }"
      :aria-checked="model === option.value"
      :title="option.description"
      :data-testid="`provenance-${option.value}`"
      @click="model = option.value"
    >
      {{ option.label }}
      <span class="provenance-count">{{ option.count }}</span>
    </button>
  </div>
</template>

<style scoped>
.provenance-toggle {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  padding: 0.2rem;
  border: 1px solid var(--surface-border);
  border-radius: 8px;
  background: var(--surface-ground);
}

.provenance-option {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.35rem 0.7rem;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-color-secondary);
  font: inherit;
  font-size: 0.85rem;
  cursor: pointer;
}

.provenance-option.active {
  background: var(--surface-card);
  color: var(--text-color);
  font-weight: 600;
  box-shadow: var(--ss-shadow-panel);
}

.provenance-option:focus-visible {
  outline: 2px solid var(--primary-color);
  outline-offset: 1px;
}

.provenance-count {
  min-width: 1.4rem;
  padding: 0 0.35rem;
  border-radius: 999px;
  background: var(--surface-border);
  font-size: 0.75rem;
  text-align: center;
}
</style>
