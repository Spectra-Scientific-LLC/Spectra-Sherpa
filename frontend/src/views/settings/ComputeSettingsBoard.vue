<template>
  <WorkspaceState v-if="!status && !error" kind="loading" message="Reading local compute settings…" />
  <section v-else class="compute-board" aria-label="Local compute settings">
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="status">
      <section aria-labelledby="compute-now">
        <h2 id="compute-now">Now</h2>
        <dl>
          <div><dt>Workers busy</dt><dd>{{ busyLabel }}</dd></div>
          <div><dt>Queue</dt><dd>{{ status.queued_jobs ?? '—' }}</dd></div>
          <div><dt>Logical CPUs</dt><dd>{{ status.logical_cpus }}</dd></div>
          <div v-if="status.physical_memory_mib != null"><dt>System memory</dt><dd>{{ memoryLabel(status.physical_memory_mib) }}</dd></div>
          <div><dt>Worker memory</dt><dd>{{ memoryLabel(status.worker_memory_mib) }}</dd></div>
        </dl>
      </section>
      <section aria-labelledby="compute-limits">
        <h2 id="compute-limits">Limits</h2>
        <form @submit.prevent="save">
          <label for="compute-worker-count">Workers <output for="compute-worker-count">{{ workers }}</output></label>
          <input
id="compute-worker-count" v-model.number="workers" type="range" min="1"
            :max="sliderMaximum" :disabled="!status.editable || saving">
          <p v-if="!status.editable">The worker count is set by DAG_WORKER_POOL_SIZE.</p>
          <template v-if="status.physical_memory_mib != null && status.physical_memory_mib >= status.min_worker_memory_mib">
            <label class="compute-toggle"><input v-model="useMemoryThreshold" type="checkbox" :disabled="saving"> Memory threshold per worker</label>
            <template v-if="useMemoryThreshold">
              <label for="worker-memory">Threshold <output for="worker-memory">{{ memoryLabel(memory) }}</output></label>
              <input
id="worker-memory" v-model.number="memory" type="range" :min="status.min_worker_memory_mib"
                :max="status.physical_memory_mib" step="1" :disabled="saving">
              <p>Stops a worker when measured memory use exceeds the threshold.</p>
            </template>
          </template>
          <p v-else>Worker memory monitoring is unavailable in this installation.</p>
          <label class="compute-toggle"><input v-model="parallel" type="checkbox" :disabled="saving"> Parallel PLS component cross-validation</label>
          <p v-if="status.restart_required" role="status">Restart Spectra Sherpa to apply the saved limits.</p>
          <Button label="Save" type="submit" :loading="saving" :disabled="!modified || invalid" />
        </form>
      </section>
    </template>
    <Button v-else label="Retry" type="button" text @click="refresh" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import Button from "primevue/button";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import api from "@/api/client";
import type { components } from "@/types/api/v1";

type ComputeStatus = components["schemas"]["ComputeStatus"];
const status = ref<ComputeStatus | null>(null);
const workers = ref(1);
const memory = ref(4096);
const useMemoryThreshold = ref(false);
const parallel = ref(false);
const saving = ref(false);
const error = ref("");
const controller = new AbortController();
const busyLabel = computed(() => status.value?.busy_workers == null || !status.value.active
  ? "—" : `${status.value.busy_workers} of ${status.value.active.workers}`);
const sliderMaximum = computed(() => Math.max(status.value?.max_configurable_workers ?? 1, status.value?.configured.workers ?? 1));
const nextMemory = computed(() => useMemoryThreshold.value ? memory.value : null);
const modified = computed(() => Boolean(status.value && (status.value.configured.workers !== workers.value
  || status.value.configured.memory_mib !== nextMemory.value || status.value.configured.parallel_pls_cv !== parallel.value)));
const invalid = computed(() => Boolean(status.value?.editable && workers.value > status.value.max_configurable_workers));

function memoryLabel(value: number | null): string {
  if (value == null) return "—";
  return value < 1024 ? `${value} MiB` : `${(value / 1024).toFixed(1)} GiB`;
}

function restoreSettings(data: ComputeStatus) {
  status.value = data;
  workers.value = data.configured.workers;
  memory.value = data.configured.memory_mib ?? Math.min(4096, data.physical_memory_mib ?? 4096);
  useMemoryThreshold.value = data.configured.memory_mib != null;
  parallel.value = data.configured.parallel_pls_cv;
}

async function refresh() {
  error.value = "";
  try {
    const { data } = await api.get<ComputeStatus>("/config/compute", { signal: controller.signal });
    restoreSettings(data);
  } catch {
    if (!controller.signal.aborted) error.value = "Local compute settings could not be loaded.";
  }
}

async function save() {
  if (saving.value || !modified.value || invalid.value) return;
  saving.value = true;
  error.value = "";
  try {
    const { data } = await api.put<ComputeStatus>("/config/compute", {
      workers: workers.value, memory_mib: nextMemory.value, parallel_pls_cv: parallel.value,
    }, { signal: controller.signal });
    restoreSettings(data);
  } catch {
    if (!controller.signal.aborted) error.value = "The compute limits could not be saved.";
  } finally {
    saving.value = false;
  }
}

onMounted(refresh);
onUnmounted(() => controller.abort());
</script>

<style scoped>
.compute-board { display: grid; gap: 1rem; max-width: 54rem; }
.compute-board section { border: 1px solid var(--surface-border); background: var(--surface-card); border-radius: .5rem; padding: 1rem; }
.compute-board h2 { margin: 0 0 1rem; font-size: 1rem; }
.compute-board dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(7rem, 1fr)); gap: 1rem; margin: 0; }
.compute-board dt { color: var(--text-color-secondary); }
.compute-board dd { margin: .15rem 0 0; font-size: 1.2rem; font-variant-numeric: tabular-nums; }
.compute-board form { display: grid; gap: .75rem; justify-items: start; }
.compute-board output { margin-inline-start: .5rem; font-weight: 600; }
.compute-board input[type="range"] { width: min(100%, 20rem); accent-color: var(--primary-color); }
.compute-toggle { display: flex; align-items: center; gap: .5rem; }
.compute-board p { margin: 0; }
</style>
