<template>
  <label v-if="desktop && url" class="provider-address">
    <span>{{ label }}</span>
    <input :value="url" :aria-label="`${accessibleLabel ?? label} address`" readonly @focus="selectAddress" />
  </label>
  <a v-else-if="url" :href="url" :aria-label="accessibleLabel ? `${accessibleLabel} (opens in a new tab)` : undefined" target="_blank" rel="noopener noreferrer">{{ label }}</a>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ url?: string | null; label?: string; accessibleLabel?: string }>(), { label: "Provider page" });
const desktop = Boolean(window.spectraDesktop);
function selectAddress(event: FocusEvent) {
  (event.target as HTMLInputElement).select();
}
</script>

<style scoped>
.provider-address { display: grid; gap: .25rem; width: 100%; min-width: 0; font-size: .8125rem; }
.provider-address input { box-sizing: border-box; width: 100%; min-width: 0; padding: .4rem;
  color: var(--ss-text); background: var(--ss-surface); border: 1px solid var(--ss-border);
  border-radius: 4px; user-select: text; }
</style>
