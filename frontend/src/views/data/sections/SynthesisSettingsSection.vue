<template>
  <div class="synthesis-grid synthesis-grid--source">
    <div class="field">
      <label for="synth-source">Component source</label>
      <Dropdown
        inputId="synth-source"
        aria-label="Component source"
        :modelValue="settings.source"
        @update:modelValue="edit('source', $event)"
        :options="sourceOptions"
        optionLabel="label"
        optionValue="id"
        @change="$emit('source-change')"
      />
    </div>
    <div class="field">
      <label for="synth-resolution">Resolution</label>
      <Dropdown
        inputId="synth-resolution"
        :modelValue="settings.resolution_cm1"
        @update:modelValue="edit('resolution_cm1', $event)"
        :options="resolutionOptions"
        optionLabel="label"
        optionValue="value"
        @change="$emit('grid-change')"
      />
    </div>
    <div class="field" v-if="settings.source === 'nist_quant_ir'">
      <label for="synth-apodization">Apodization</label>
      <Dropdown
        inputId="synth-apodization"
        :modelValue="settings.apodization"
        @update:modelValue="edit('apodization', $event)"
        :options="apodizationOptions"
        optionLabel="label"
        optionValue="value"
        @change="$emit('grid-change')"
      />
    </div>
    <div class="field" v-if="settings.source === 'hitran'">
      <label for="synth-wmin">Min cm^-1</label>
      <InputNumber
        inputId="synth-wmin"
        :modelValue="settings.wavenumber_min"
        @update:modelValue="edit('wavenumber_min', $event)"
        :min="1"
        :useGrouping="false"
        @input="$emit('grid-change')"
      />
    </div>
    <div class="field" v-if="settings.source === 'hitran'">
      <label for="synth-wmax">Max cm^-1</label>
      <InputNumber
        inputId="synth-wmax"
        :modelValue="settings.wavenumber_max"
        @update:modelValue="edit('wavenumber_max', $event)"
        :min="2"
        :useGrouping="false"
        @input="$emit('grid-change')"
      />
    </div>
    <div class="field" v-if="settings.source === 'hitran'">
      <label for="synth-temperature">Temperature (K)</label>
      <InputNumber
        inputId="synth-temperature"
        :modelValue="settings.temperature_k"
        @update:modelValue="edit('temperature_k', $event)"
        :min="50"
        :max="5000"
        :maxFractionDigits="2"
        :useGrouping="false"
        @input="$emit('grid-change')"
      />
    </div>
    <div class="field" v-if="settings.source === 'hitran'">
      <label for="synth-pressure">Pressure (atm)</label>
      <InputNumber
        inputId="synth-pressure"
        :modelValue="settings.pressure_atm"
        @update:modelValue="edit('pressure_atm', $event)"
        :min="0.000001"
        :maxFractionDigits="6"
        :useGrouping="false"
        @input="$emit('grid-change')"
      />
    </div>
  </div>
  <div class="synthesis-grid synthesis-grid--generation">
    <div class="field">
      <label for="synth-samples">Samples</label>
      <InputNumber
        inputId="synth-samples"
        :modelValue="settings.n_samples"
        @update:modelValue="edit('n_samples', $event)"
        :min="2"
        :max="1000"
        :useGrouping="false"
        @input="$emit('preview-change')"
      />
    </div>
    <div class="field">
      <label for="synth-pathlength">Path length (cm)</label>
      <InputNumber
        inputId="synth-pathlength"
        :modelValue="settings.pathlength_cm"
        @update:modelValue="edit('pathlength_cm', $event)"
        :min="0.001"
        :maxFractionDigits="4"
        :useGrouping="false"
        @input="$emit('preview-change')"
      />
    </div>
    <div class="field">
      <label for="synth-noise">Noise sigma (AU)</label>
      <InputNumber
        inputId="synth-noise"
        :modelValue="settings.noise_sigma_au"
        @update:modelValue="edit('noise_sigma_au', $event)"
        :min="0"
        :maxFractionDigits="6"
        :useGrouping="false"
        @input="$emit('preview-change')"
      />
    </div>
    <div v-if="!isHitranLineByLine" class="field field--wide">
      <label for="synth-snaptol">Wavenumber snap tolerance (cm⁻¹)</label>
      <InputNumber
        inputId="synth-snaptol"
        :modelValue="settings.snap_tolerance_cm1"
        @update:modelValue="edit('snap_tolerance_cm1', $event)"
        :min="0"
        :max="5"
        :maxFractionDigits="4"
        :useGrouping="false"
        @input="$emit('preview-change')"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import Dropdown from "primevue/dropdown";
import InputNumber from "primevue/inputnumber";
import type { SynthesisSettings } from "@/stores/synthesis";

// Emits edits to the parent's draft only. Acquisition, preview cancellation and
// persistence remain in their existing owners; this section performs no I/O.
const props = defineProps<{
  settings: SynthesisSettings;
  sourceOptions: Array<{ id: string; label: string }>;
}>();
const emit = defineEmits<{
  "update:settings": [settings: SynthesisSettings];
  "source-change": [];
  "grid-change": [];
  "preview-change": [];
}>();
function edit<K extends keyof SynthesisSettings>(key: K, value: SynthesisSettings[K]): void {
  emit("update:settings", { ...props.settings, [key]: value });
}
const isHitranLineByLine = computed(() => props.settings.source === "hitran");
const resolutionOptions = [
  { label: "1 cm^-1", value: 1 },
  { label: "2 cm^-1", value: 2 },
  { label: "0.5 cm^-1", value: 0.5 },
  { label: "0.25 cm^-1", value: 0.25 },
  { label: "0.125 cm^-1", value: 0.125 },
];
const apodizationOptions = [
  { label: "Blackman-Harris", value: "Blackman-Harris" },
  { label: "Triangular", value: "Triangular" },
];
</script>

<style scoped>
.synthesis-grid { container-type: inline-size; display: grid; gap: .75rem 1.5rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); }
.field { display: grid; grid-template-columns: minmax(0, max-content) minmax(7rem, 1fr); align-items: center; gap: .75rem; min-width: 0; }
.synthesis-grid--generation { margin-top: .75rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); }
.field label { color: var(--text-color-secondary); font-size: 0.78rem; font-weight: 600; text-transform: uppercase; }
.field :deep(.p-dropdown), .field :deep(.p-inputnumber), .field :deep(.p-inputnumber-input) { width: 100%; min-width: 0; }
.synthesis-grid--generation label { text-align: end; }
@container synthesis (min-width: 66rem) {
  .synthesis-grid--source { grid-template-columns: 1.25fr 1fr 1fr; }
}
@container (max-width: 20rem) {
  .synthesis-grid--source .field, .field--wide { grid-template-columns: 1fr; gap: .375rem; }
  .field--wide label { text-align: start; }
  .synthesis-grid--generation .field:not(.field--wide) { grid-template-columns: minmax(0, max-content) minmax(5rem, 1fr); }
}
/* Keep the selected source and apodization readable in the narrow panel. */
.synthesis-grid--source :deep(.p-dropdown-label) { white-space: normal; overflow-wrap: anywhere; }
</style>
