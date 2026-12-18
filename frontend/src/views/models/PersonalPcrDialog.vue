<template>
  <Dialog
    visible modal header="Use PCR settings on my data" :draggable="false" :closable="!saving"
    :style="{ width: '29rem', maxWidth: '95vw' }" @update:visible="close">
    <form class="personal-pcr" @submit.prevent="create">
      <p>Use raw NIR absorbance on the study grid (381–1065 nm), with one row per specimen_id and Water content (%).</p>
      <label>Saved dataset
        <select v-model="selected" class="p-inputtext" required :disabled="saving || !choices.length">
          <option value="" disabled>{{ loading ? 'Loading…' : 'Select a dataset' }}</option>
          <option v-for="view in choices" :key="view.id" :value="view.id">
            {{ view.name }} · File #{{ view.selection.file_ids[0] }} · {{ view.selection.n_samples }} samples
          </option>
        </select>
      </label>
      <p v-if="!loading && !choices.length && !error">In My Dataset, save a single raw file with a continuous target, all specimens included and no grouping.</p>
      <label>New sheet name
        <input v-model.trim="name" class="p-inputtext" required maxlength="255" :disabled="saving" />
      </label>
      <div class="holdout">
        <label>Random holdout (%)
          <input v-model.number="percent" class="p-inputtext" type="number" min="1" max="99" step="any" required :disabled="saving" />
        </label>
        <label>Random seed
          <input v-model.number="seed" class="p-inputtext" type="number" min="0" max="4294967295" step="1" required :disabled="saving" />
        </label>
      </div>
      <p>Only the component count and scaling carry over. Run the new sheet to fit and validate your model.</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="actions">
        <Button type="button" label="Cancel" class="p-button-text" :disabled="saving" @click="close" />
        <Button type="submit" label="Create sheet" :disabled="!request || saving" :loading="saving" />
      </div>
    </form>
  </Dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import Button from 'primevue/button';
import Dialog from 'primevue/dialog';
import api from '@/api/client';
import type { components } from '@/types/api/v1';
import { useScopedRequest } from '@/composables/useScopedRequest';
import { getErrorMessage } from '@/utils/errors';

type Request = components['schemas']['PersonalPCRRequest'];
type Source = Pick<Request, 'project_id' | 'run_id' | 'model_node_id' | 'definition_sha256'>;
interface View {
  id: number; name: string; experiment_id: number; selection_sha256: string;
  selection: {
    schema_version: string; project_id: number; experiment_id: number; stage: string;
    file_ids: number[]; asset_id: string | null; group_column: string | null;
    n_samples: number; included_count: number; target_authority: Request['target_authority'] | null;
  };
}
const props = defineProps<{ source: Source; workflow: number }>();
const emit = defineEmits<{ close: []; created: [id: number] }>();
const choices = ref<View[]>([]);
const selected = ref<number | ''>('');
const name = ref('');
const percent = ref<number | ''>('');
const seed = ref<number | ''>('');
const loading = ref(true);
const saving = ref(false);
const error = ref('');
const scope = useScopedRequest(() => [props.source.project_id, props.source.run_id, props.workflow,
  props.source.model_node_id, props.source.definition_sha256], () => { choices.value = []; selected.value = ''; });

function close() {
  if (saving.value) return;
  scope.invalidate();
  emit('close');
}

onMounted(async () => {
  const ticket = scope.begin();
  try {
    const { data } = await api.get<{ views: View[] }>(
      `/projects/${props.source.project_id}/choices/dataset-portfolios`, { signal: ticket.signal });
    if (!ticket.isCurrent()) return;
    // Only offer receipts representable by a whole-file request. Sherpa checks
    // the original study, file digest, response and split before persistence.
    choices.value = data.views.filter(({ selection: s, experiment_id }) =>
      s?.schema_version === 'spectrasherpa-dataset-view/1' && s.project_id === props.source.project_id &&
      s.experiment_id === experiment_id && s.stage === 'raw' && s.file_ids?.length === 1 &&
      !s.asset_id && !s.group_column && s.n_samples > 0 && s.included_count === s.n_samples &&
      s.target_authority?.target_type === 'continuous');
  } catch (err) {
    if (ticket.isCurrent()) error.value = getErrorMessage(err, 'Cannot load saved datasets.');
  } finally {
    if (ticket.isCurrent()) loading.value = false;
  }
});

const request = computed<Request | null>(() => {
  const view = choices.value.find(item => item.id === selected.value);
  if (!view) return null;
  const s = view.selection;
  if (!s?.target_authority || !name.value || percent.value === '' || percent.value < 1 || percent.value > 99 ||
      seed.value === '' || !Number.isInteger(seed.value) || seed.value < 0 || seed.value > 4294967295) return null;
  return {
    ...props.source, name: name.value, experiment_id: s.experiment_id, file_id: s.file_ids[0],
    dataset_view_id: view.id, dataset_view_sha256: view.selection_sha256,
    target_authority: s.target_authority, split_method: 'random', test_size: percent.value / 100, random_seed: seed.value,
  };
});

async function create() {
  const body = request.value;
  if (!body || saving.value) return;
  const ticket = scope.begin();
  saving.value = true;
  error.value = '';
  try {
    const { data } = await api.post<{ id: number; project_id: number }>(
      `/workflows/${props.workflow}/personal-pcr`, body, { signal: ticket.signal });
    if (!ticket.isCurrent()) return;
    if (data.project_id !== body.project_id || !Number.isSafeInteger(data.id) || data.id <= 0)
      throw new Error('Could not verify the new sheet in this project.');
    emit('created', data.id);
  } catch (err) {
    if (ticket.isCurrent()) error.value = getErrorMessage(err, 'Could not create the PCR sheet.');
  } finally {
    if (ticket.isCurrent()) saving.value = false;
  }
}
</script>

<style scoped>
.personal-pcr, .personal-pcr label { display: grid; gap: 0.5rem; min-width: 0; }
.personal-pcr { gap: 1rem; }
.personal-pcr p { margin: 0; }
.personal-pcr .p-inputtext { width: 100%; min-width: 0; }
.holdout { display: grid; grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr)); gap: 0.75rem; }
.actions { display: flex; justify-content: flex-end; gap: 0.5rem; }
</style>
