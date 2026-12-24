<template>
  <section class="display-preferences" aria-label="Display defaults">
    <h3>Display defaults <MethodHelp topic="displayExports" label="Display and export scope" /></h3>
    <div class="preference-grid">
      <label>Maximum rows in plots and tables
        <select v-model.number="prefs.maxRows" aria-label="Maximum display rows">
          <option v-for="count in [100, 300, 500, 1000, 3000]" :key="count" :value="count">{{ count }}</option>
        </select>
      </label>
      <label class="long-choice">Numbers
        <select v-model="prefs.precision" aria-label="Display precision">
          <option value="full">Full precision</option>
          <option value="3">3 significant digits</option>
          <option value="6">6 significant digits</option>
          <option value="9">9 significant digits</option>
        </select>
      </label>
      <label class="long-choice">Palette
        <select v-model="prefs.palette" aria-label="Plot palette">
          <option value="default">Default</option>
          <option value="colorblind">Colorblind-friendly</option>
          <option value="high-contrast">High contrast</option>
        </select>
      </label>
      <label>Lines
        <select v-model.number="prefs.lineScale" aria-label="Line weight">
          <option :value="0.75">Fine</option>
          <option :value="1">Standard</option>
          <option :value="1.5">Bold</option>
        </select>
      </label>
      <label>Points
        <select v-model.number="prefs.markerScale" aria-label="Point size">
          <option :value="0.75">Small</option>
          <option :value="1">Standard</option>
          <option :value="1.5">Large</option>
        </select>
      </label>
      <label>Tables
        <select v-model="prefs.tableDensity" aria-label="Table density">
          <option value="comfortable">Comfortable</option>
          <option value="compact">Compact</option>
        </select>
      </label>
    </div>
  </section>
</template>

<script setup lang="ts">
import MethodHelp from "@/components/MethodHelp.vue";
import { useDisplayPreferences } from "@/composables/useDisplayPreferences";
const prefs = useDisplayPreferences();
</script>

<style scoped>
.display-preferences { container-type: inline-size; padding: 1.25rem; border: 1px solid var(--surface-border, var(--ss-border)); border-radius: .75rem; background: var(--surface-card, var(--ss-surface)); }
.display-preferences h3 { margin: 0 0 .75rem; }
.display-preferences p { margin: 0 0 1rem; color: var(--text-color-secondary, var(--ss-text-muted)); }
.preference-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 21rem), 1fr)); gap: .75rem 1.5rem; }
.preference-grid label { display: flex; align-items: center; min-width: 0; gap: .75rem; font-weight: 600; }
.preference-grid select { flex: 1; min-width: 0; min-height: 2.25rem; padding: .35rem; border: 1px solid var(--surface-border, var(--ss-border-strong)); border-radius: .35rem; background: var(--surface-card, var(--ss-surface)); color: var(--text-color, var(--ss-action-text)); }
.preference-grid label:first-child { text-align: end; }
.preference-grid label:first-child select { min-width: 4.75rem; }
@container (max-width: 15rem) {
  .preference-grid .long-choice { flex-direction: column; align-items: stretch; gap: .375rem; }
}
</style>
