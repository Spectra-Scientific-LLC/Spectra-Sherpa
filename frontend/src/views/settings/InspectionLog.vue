<template>
  <details class="log" @toggle="opened">
    <summary>Communications log</summary>
    <details class="filters"><summary>Filters</summary>
    <form @submit.prevent="load(false)">
      <label>Project <select v-model="projectId" @change="clientId = ''"><option value="">All projects</option>
        <option v-for="p in directory" :key="p.id" :value="p.id">{{ p.name }} · {{ p.id }}</option></select></label>
      <label>Connection <select v-model="clientId"><option value="">All connections</option>
        <option v-for="c in clients" :key="c.client_id" :value="c.client_id">{{ connectionLabel(c) }} · {{ c.project_id }}</option></select></label>
      <label>Period <select v-model="days"><option value="">All time</option><option value="1">Last 24 hours</option>
        <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="custom">Date range</option></select></label>
      <template v-if="days === 'custom'"><label>From <input type="datetime-local" v-model="start" required /></label>
        <label>Until <input type="datetime-local" v-model="end" :min="start" required /></label></template>
      <label>Operation <InputText v-model.trim="operation" placeholder="e.g. list_node_types" /></label>
      <label>Outcome <InputText v-model.trim="outcome" placeholder="e.g. success" /></label>
      <Button label="Apply filters" type="submit" icon="pi pi-filter" class="p-button-outlined" />
    </form>
    <details><summary>Displayed fields</summary>
      <label v-for="(title, key) in fields" :key="key"><input
        v-model="columns"
        type="checkbox"
        :value="key"
        :disabled="columns.length === 1 && columns[0] === key"
      > {{ title }}</label>
    </details>
    </details>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">Loading requests…</p>
    <p v-else-if="!rows.length && !error">No recorded requests match these filters.</p>
    <div v-if="rows.length" class="results"><table><thead><tr><th v-for="key in visible" :key="key">{{ fields[key] }}</th></tr></thead>
      <tbody><template v-for="(row, index) in rows" :key="row.id"><tr v-if="session(row) && session(row) !== session(rows[index - 1])"><th :colspan="visible.length" scope="rowgroup">{{ session(row) }}</th></tr>
        <tr><td v-for="key in visible" :key="key" :data-label="fields[key]">{{ key === 'created_at' ? new Date(row.created_at).toLocaleString() : key === 'client_label' ? connectionLabel(row) : row[key] }}</td></tr></template></tbody></table></div>
    <Button v-if="more" label="Load older requests" class="p-button-outlined" :disabled="loading" @click="load(true)" />
  </details>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import api from '@/api/client';
import type { components } from '@/types/api/v1';

type Row = components['schemas']['ProjectCall'];
const props = defineProps<{
  directory: components['schemas']['ProjectConnections'][];
  connectionLabel: (client: Pick<Row, 'client_id' | 'client_label'>) => string;
  /** When this Sherpa started. A browser installation does not record it. */
  startedAt?: string | null;
}>();
const fields = { created_at: 'Time', project_name: 'Project', client_label: 'Connection', operation: 'Operation',
  outcome: 'Outcome', response_bytes: 'Response bytes', project_id: 'Project ID', client_id: 'Client ID', id: 'Request ID' };
type Column = keyof typeof fields;
const columns = ref<Column[]>(['created_at', 'project_name', 'operation', 'outcome']);
// The log covers every start of Sherpa. Say which requests came before the latest one.
function session(row?: Row): string {
  if (!row || !props.startedAt) return '';
  return Date.parse(row.created_at) >= Date.parse(props.startedAt)
    ? `This session, since ${new Date(props.startedAt).toLocaleString()}` : 'Earlier sessions';
}
const visible = computed(() => (Object.keys(fields) as Column[]).filter(k => columns.value.includes(k)));
const projectId = ref<number | ''>('');
const clientId = ref('');
const clients = computed(() => props.directory.filter(p => !projectId.value || p.id === projectId.value).flatMap(p => p.connections));
const days = ref('');
const start = ref('');
const end = ref('');
const operation = ref('');
const outcome = ref('');
const rows = ref<Row[]>([]);
const loading = ref(false);
const more = ref(false);
const error = ref('');
let applied: Record<string, string | number | undefined> = {};
let request = 0;
onUnmounted(() => { request++; });
function opened(e: Event) {
  if ((e.currentTarget as HTMLDetailsElement).open) void load(false);
}
async function load(older: boolean) {
  const seq = ++request;
  if (!older) {
    rows.value = []; more.value = false;
    if (days.value === 'custom' && (!start.value || !end.value || start.value >= end.value)) {
      loading.value = false; error.value = 'Choose an end time after the start time.'; return;
    }
    applied = { project_id: projectId.value || undefined, client_id: clientId.value || undefined,
      operation: operation.value || undefined, outcome: outcome.value || undefined,
      since: days.value === 'custom' ? new Date(start.value).toISOString() : days.value ? new Date(Date.now() - Number(days.value) * 86400000).toISOString() : undefined,
      until: days.value === 'custom' ? new Date(end.value).toISOString() : undefined };
  }
  loading.value = true; error.value = '';
  try {
    const { data } = await api.get<Row[]>('/inspection-log', { headers: { 'X-Spectra-Workbench': 'inspection' },
      params: { ...applied, limit: 51, before: older ? rows.value[rows.value.length - 1].id : undefined } });
    if (seq !== request) return;
    rows.value = [...rows.value, ...data.slice(0, 50)]; more.value = data.length > 50;
  } catch { if (seq === request) error.value = 'Could not load the communications log. Apply the filters to retry.'; }
  finally { if (seq === request) loading.value = false; }
}
</script>

<style scoped>
.log { background: var(--surface-card); border: 1px solid var(--surface-border); border-radius: 8px; padding: 1.25rem; min-width: 0; }
.log > summary { font-size: 1.17em; font-weight: 700; }
.filters { margin: .75rem 0; container-type: inline-size; }
summary { cursor: pointer; font-weight: 600; }
.filters details > label { display: inline-flex; align-items: end; flex-wrap: wrap; gap: .75rem; margin: .75rem .5rem .75rem 0; }
form, form label, select { min-width: 0; max-width: 100%; }
form { display: grid; gap: .75rem 1.5rem; margin-block: .75rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 21rem), 1fr)); align-items: center; }
form label { display: grid; grid-template-columns: max-content minmax(0, 1fr); align-items: center; gap: .75rem; }
form label > * { min-width: 0; width: 100%; }
form button { justify-self: start; }
@container (max-width: 20rem) {
  form label { grid-template-columns: 1fr; row-gap: .375rem; }
}
.results { container-type: inline-size; overflow: auto; margin-top: .75rem; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: .5rem; border-bottom: 1px solid var(--surface-border); }
thead th { background: var(--surface-ground); color: var(--text-color-secondary); font-size: .825rem; }
@container (max-width: 38rem) {
  table, tbody, tr, th { display: block; }
  thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  td { display: grid; grid-template-columns: 36% 1fr; gap: .5rem; overflow-wrap: anywhere; border: 0; padding: .35rem 0; }
  td::before { content: attr(data-label); color: var(--text-color-secondary); }
  tr { border-bottom: 1px solid var(--surface-border); }
}
</style>
