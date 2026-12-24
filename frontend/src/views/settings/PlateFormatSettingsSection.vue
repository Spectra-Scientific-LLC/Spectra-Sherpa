<template>
  <section class="plate-preferences" aria-labelledby="plate-preferences-title">
    <div>
      <span class="eyebrow">Multi-well experiments</span>
      <h3 id="plate-preferences-title">Default plate format</h3>
    </div>
    <div class="field">
      <label for="default-plate-format">Plate format</label>
      <Dropdown
        id="default-plate-format"
        v-model="defaultPlateFormatId"
        :options="formatOptions"
        option-label="label"
        option-value="value"
        :loading="loading"
        :disabled="loading || saving"
        @change="save"
      />
    </div>
    <small v-if="message" :class="{ error: failed }" role="status">{{ message }}</small>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import Dropdown from "primevue/dropdown";
import api from "@/api/client";
import { plateFormats } from "@/utils/plateFormats";
import { getErrorMessage } from "@/utils/errors";

const defaultPlateFormatId = ref("plate-96");
const loading = ref(true);
const saving = ref(false);
const message = ref("");
const failed = ref(false);
const formatOptions = plateFormats.map((format) => ({ label: format.label, value: format.id }));

async function load(): Promise<void> {
  loading.value = true;
  try {
    const { data } = await api.get<{ default_plate_format_id: string }>("/acquisition-preferences");
    defaultPlateFormatId.value = data.default_plate_format_id;
  } catch (error: unknown) {
    failed.value = true;
    message.value = getErrorMessage(error, "Unable to load the default plate format.");
  } finally {
    loading.value = false;
  }
}

async function save(): Promise<void> {
  saving.value = true;
  failed.value = false;
  message.value = "";
  try {
    await api.put("/acquisition-preferences", {
      default_plate_format_id: defaultPlateFormatId.value,
    });
    message.value = "Default plate format saved.";
  } catch (error: unknown) {
    failed.value = true;
    message.value = getErrorMessage(error, "Unable to save the default plate format.");
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.plate-preferences {
  container-type: inline-size;
  align-items: center;
  border: 1px solid var(--surface-border);
  border-radius: 8px;
  background: var(--surface-card);
  display: grid;
  gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr));
  padding: 1.25rem;
}
.plate-preferences h3 {
  font-size: 1.125rem;
  font-weight: 500;
  margin: 0.2rem 0;
}
.plate-preferences p,
.plate-preferences small {
  color: var(--text-color-secondary);
  margin: 0;
}
.field {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  align-items: center;
  gap: .75rem;
}
.eyebrow {
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.error {
  color: var(--ss-danger) !important;
}
@container (max-width: 17rem) {
  .field { grid-template-columns: 1fr; gap: .375rem; }
}
</style>
