<template>
  <section class="inspection-settings">
    <ClaudeDesktopSetup
      v-if="setupEnabled && setup" :key="String(auth.user?.id) + ':' + auth.sessionRevision" :project-id="project.currentProjectId ?? null"
      :adapter-installed="setup.adapter_installed" :command="setup.command" :options="accessOptions" :directory="directory" :headers="headers"
      @changed="refresh" @pairing="localPairing = $event" />
    <section class="panel" aria-labelledby="project-access-title">
      <header class="panel-head">
        <h3 id="project-access-title">Project access</h3>
        <Tag :severity="activeCount ? 'success' : 'info'" :value="activeCount ? `${activeCount} active` : 'None'" />
        <span class="panel-tools">
          <Button label="Refresh" icon="pi pi-refresh" class="p-button-text p-button-sm" :disabled="busy" @click="refresh()" />
        </span>
      </header>
      <p v-if="portChanged" role="alert">The previous port {{ setup?.previous_port }} was unavailable. The desktop adapter discovers the new address automatically.</p>
      <p v-if="!shownGrants.length" class="muted">{{ setupEnabled ? 'No projects shared with this connection.' : 'External access disabled.' }}</p>
      <div v-else class="table-scroll">
        <table class="grants" aria-labelledby="project-access-title">
          <thead><tr>
            <th scope="col">Project</th><th scope="col">Access</th><th scope="col">Can read</th>
            <th scope="col">Last successful request</th><th scope="col">Expires</th><th scope="col">Actions</th>
          </tr></thead>
          <tbody>
            <tr v-for="{ item, connection } in shownGrants" :key="connection.client_id">
              <th scope="row"><strong>{{ projectLabel(item) }}</strong></th>
              <td data-label="Access"><Tag :severity="severity(connection)" :value="status(connection)" /></td>
              <td data-label="Can read">{{ accessSummary(connection) }}</td>
              <td data-label="Last successful request">
                <time v-if="connection.last_success" :datetime="connection.last_success">{{ localTime(connection.last_success) }}</time>
                <span v-else class="muted">None yet</span>
              </td>
              <td data-label="Expires"><time :datetime="connection.expires_at">{{ localTime(connection.expires_at) }}</time></td>
              <td class="row-actions">
                <Button
                  v-if="setupEnabled" label="Renew" :aria-label="'Renew access for ' + projectLabel(item)"
                  class="p-button-outlined p-button-sm" :disabled="busy" @click="renew(item.id, connection.client_id)" />
                <Button
                  label="Revoke" :aria-label="'Revoke ' + projectLabel(item)"
                  class="p-button-text p-button-danger p-button-sm" :disabled="busy" @click="revoke(item.id, connection.client_id)" />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="panel-foot">
        <label v-if="setupEnabled && shownGrants.length">Renew access for
          <select v-model="renewSeconds" :disabled="busy"><option :value="3600">1 hour</option>
            <option :value="86400">1 day</option><option :value="604800">7 days</option></select>
        </label>
        <span v-if="currentPair" class="pair">
          <Button
            v-if="confirmDisconnect !== currentPair.pairing_id" :disabled="busy"
            label="Disconnect Local" class="p-button-outlined p-button-danger p-button-sm"
            @click="confirmDisconnect = currentPair.pairing_id" />
          <template v-else>
            <Button label="Disconnect from all projects" :disabled="busy" class="p-button-danger p-button-sm" @click="disconnect(currentPair)" />
            <Button label="Cancel" :disabled="busy" class="p-button-text p-button-sm" @click="confirmDisconnect = ''" />
          </template>
        </span>
      </footer>
      <details v-if="otherActive.length">
        <summary>Other unexpired connections ({{ otherActive.length }})</summary>
        <ul><li v-for="{ item, connection } in otherActive" :key="connection.client_id">
          {{ projectLabel(item) }} · {{ connectionLabel(connection) }} · {{ accessSummary(connection) }}
          · Expires {{ localTime(connection.expires_at) }}
          <Button
            label="Revoke" :aria-label="`Revoke ${projectLabel(item)} · ${connectionLabel(connection)}`"
            class="p-button-text p-button-danger p-button-sm" :disabled="busy" @click="revoke(item.id, connection.client_id)" />
        </li></ul>
      </details>
      <details v-if="setup" :open="portChanged">
        <summary>Technical details</summary>
        <p>Local address <code>{{ setup.workbench_url }}</code></p>
        <ul v-if="grants.length"><li v-for="{ item, connection } in grants" :key="connection.client_id">
          {{ item.name }} · {{ connectionLabel(connection) }}: client <code>{{ connection.client_id }}</code></li></ul>
        <p v-if="setup.started_at">After an upgrade, quit the app and open it again once.</p>
        <p v-else>Sherpa runs in a browser here, so apps use the address above.</p>
      </details>
      <p v-if="message" role="status">{{ message }}</p>
      <p v-if="setupFailed" role="alert">Could not load local connection settings. Select Refresh to try again.</p>
      <p v-if="error" role="alert">{{ error }}</p>
    </section>
    <InspectionLog :key="String(auth.user?.id) + ':' + auth.sessionRevision" :directory="directory" :connection-label="connectionLabel" :started-at="setup?.started_at" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import InspectionLog from './InspectionLog.vue';
import ClaudeDesktopSetup from './ClaudeDesktopSetup.vue';
import api from '@/api/client';
import Button from 'primevue/button';
import Tag from 'primevue/tag';
import { useProjectStore } from '@/stores/project';
import { useAuthStore } from '@/stores/auth';
import { useScopedRequest } from '@/composables/useScopedRequest';
import type { components } from '@/types/api/v1';

type Access = 'catalog' | 'summaries' | 'results';
type ConnectionInfo = components['schemas']['InspectionClientInfo'];

const accessOptions: { value: Access; label: string; detail: string }[] = [
  { value: 'catalog', label: 'Analysis methods only.', detail: 'The catalog of processing and modelling nodes; nothing from this project.' },
  { value: 'summaries', label: 'Project and designs.', detail: "Also this project's dataset summaries, worksheets, steps and settings." },
  {
    value: 'results',
    label: 'Project, designs and results (recommended for analysis).',
    detail: 'Also saved runs, models, validation metrics, diagnostics and comparisons.',
  },
];

const project = useProjectStore();
const props = withDefaults(defineProps<{ setupEnabled?: boolean }>(), { setupEnabled: true });
type Pairing = components['schemas']['PairingInfo'];
const pairings = ref<Pairing[]>([]);
const confirmDisconnect = ref('');
const localPairing = ref<string | null>(null);
const currentPair = computed(() => pairings.value.find(p => p.pairing_id === localPairing.value));

const auth = useAuthStore();
const directory = ref<components['schemas']['ProjectConnections'][]>([]);
// Keep the same pairing recognizable across projects. A short ID is only a display hint.
const identities = computed(() => {
  const grants = directory.value.flatMap(item => item.connections);
  const ids = new Set([...pairings.value.map(p => p.pairing_id), ...grants.map(c => c.pairing_id ?? c.client_id)]);
  const prefixes = new Map<string, number>();
  for (const id of ids) {
    const prefix = id.slice(0, 8);
    prefixes.set(prefix, (prefixes.get(prefix) ?? 0) + 1);
  }
  const abbreviated = (id: string) => (prefixes.get(id.slice(0, 8)) ?? 0) > 1 ? id : id.slice(0, 8);
  const labels = new Map<string, string>();
  const counts = new Map<string, number>();
  for (const c of grants) counts.set(c.client_label, (counts.get(c.client_label) ?? 0) + 1);
  for (const c of grants) {
    const id = c.pairing_id ?? c.client_id;
    labels.set(c.client_id, c.pairing_id || (counts.get(c.client_label) ?? 0) > 1
      ? `${c.client_label} · ${abbreviated(id)}` : c.client_label);
  }
  return { labels, abbreviated };
});
const shortId = (id: string) => identities.value.abbreviated(id);
function connectionLabel(c: Pick<ConnectionInfo, 'client_id' | 'client_label'>) {
  return identities.value.labels.get(c.client_id) ?? `${c.client_label} · ${shortId(c.client_id)}`;
}
const portChanged = computed(() => !!setup.value?.previous_port && String(setup.value.previous_port) !== new URL(setup.value.workbench_url).port);
const localTime = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
type Grant = components['schemas']['ProjectConnection'];
type Project = components['schemas']['ProjectConnections'];
const now = ref(Date.now());
function projectLabel(item: Project) {
  return directory.value.some(p => p.name === item.name && p.id !== item.id) ? `${item.name} · ${item.id}` : item.name;
}
function status(c: Grant) {
  if (Date.parse(c.expires_at) <= now.value) return 'Expired';
  return 'Granted';
}
const severity = (c: Grant) => status(c) === 'Granted' ? 'success' : 'warning';
const grants = computed(() => directory.value.flatMap(item => item.connections.map(connection => ({ item, connection }))));
const isLocal = (c: Grant) => props.setupEnabled && !!localPairing.value && c.pairing_id === localPairing.value;
const shownGrants = computed(() => grants.value.filter(({ connection: c }) => isLocal(c) && !c.revoked_at));
const otherActive = computed(() => grants.value.filter(({ connection: c }) =>
  !isLocal(c) && !c.revoked_at && Date.parse(c.expires_at) > now.value));
const activeCount = computed(() => shownGrants.value.filter(({ connection }) => status(connection) === 'Granted').length);
const setup = ref<components['schemas']['InspectionSetup'] | null>(null);
const renewSeconds = ref(86400);
const busy = ref(false);
const error = ref('');
const message = ref('');
const headers = { 'X-Spectra-Workbench': 'inspection' };
watch(() => props.setupEnabled, enabled => { if (!enabled) localPairing.value = null; });
const identity = () => [auth.user?.id, auth.sessionRevision, project.currentProjectId, props.setupEnabled];
const scope = useScopedRequest(identity, () => {
  directory.value = []; pairings.value = []; confirmDisconnect.value = '';
  busy.value = false; error.value = ''; message.value = '';
}, { abortOnInvalidate: false });

function accessSummary(connection: ConnectionInfo): string {
  if (connection.retained_results && connection.project_summaries) return 'Project, designs and results';
  if (connection.retained_results) return 'Methods and run results';
  return connection.project_summaries ? 'Project and designs' : 'Analysis methods only';
}

const setupFailed = ref(false);
let loadingSetup = false;
async function loadSetup() {
  if (loadingSetup || setup.value) return;
  loadingSetup = true;
  try {
    const { data } = await api.get<components['schemas']['InspectionSetup']>('/inspection-setup', { headers });
    setup.value = data;
    setupFailed.value = !data;
  } catch {
    setupFailed.value = true;
  } finally {
    loadingSetup = false;
  }
}

const loadError = 'Could not load connections.';
let refreshId = 0;
async function refresh() {
  void loadSetup();
  const id = ++refreshId;
  now.value = Date.now();
  const ticket = scope.capture();
  try {
    const { data } = await api.get<components['schemas']['ProjectConnections'][]>('/inspection-projects', { headers });
    if (!ticket.isCurrent() || id !== refreshId) return;
    directory.value = data;
    const result = await api.get<Pairing[]>('/inspection-pairings', { headers });
    if (!ticket.isCurrent() || id !== refreshId) return;
    pairings.value = result.data;
    if (error.value === loadError) error.value = '';
  } catch {
    if (ticket.isCurrent() && id === refreshId) error.value = loadError;
  }
}
async function disconnect(pair: Pairing) {
  if (busy.value || confirmDisconnect.value !== pair.pairing_id) return;
  const ticket = scope.begin();
  busy.value = true; message.value = ''; error.value = '';
  try {
    const { data } = await api.delete<components['schemas']['DisconnectResult']>(`/inspection-pairings/${pair.pairing_id}`, { headers });
    if (!ticket.isCurrent()) return;
    confirmDisconnect.value = '';
    await refresh();
    if (ticket.isCurrent()) message.value = (data.credential_removed ? 'Disconnected from all projects.' :
      'Access revoked for all projects. Sherpa could not confirm removal of the inactive credential from protected storage.')
      + (data.settings_removed === false ? ' Claude Desktop still lists Sherpa in its settings. That entry no longer gives access.' : '');
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not confirm disconnection. Check Project access.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function renew(projectId: number, clientId: string) {
  if (busy.value) return;
  const ticket = scope.begin();
  busy.value = true; error.value = ''; message.value = '';
  try {
    const { data } = await api.post<ConnectionInfo>(`/projects/${projectId}/inspection-clients/${clientId}/renew`,
      { ttl_seconds: renewSeconds.value }, { headers });
    if (ticket.isCurrent()) {
      message.value = `${directory.value.find(p => p.id === projectId)?.name ?? `Project ${projectId}`} access renewed until ${localTime(data.expires_at)}.`;
      await refresh();
    }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not renew access. Check that external MCP is enabled and the connection is active or expired.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function revoke(projectId: number, clientId: string) {
  if (busy.value) return;
  const ticket = scope.begin();
  busy.value = true; error.value = '';
  try {
    await api.delete(`/projects/${projectId}/inspection-clients/${clientId}`, { headers });
    if (ticket.isCurrent()) {
      await refresh();
    }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not revoke this connection.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

let timer: ReturnType<typeof setInterval>;
onMounted(() => { timer = setInterval(() => { if (!document.hidden && !busy.value) void refresh(); }, 15000); });
onUnmounted(() => clearInterval(timer));
watch(identity, () => { void refresh(); }, { immediate: true });
</script>

<style scoped>
.inspection-settings { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1rem; }
.inspection-settings > * { margin-block: 0; }
.panel { background: var(--surface-card); border: 1px solid var(--surface-border); border-radius: 8px; padding: 1.25rem; min-width: 0; }
.panel-head { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; margin-bottom: .75rem; }
.panel-head h3 { margin: 0; }
.panel-tools { margin-left: auto; }
.panel-foot { display: flex; align-items: center; flex-wrap: wrap; gap: .75rem; margin-top: 1rem; }
.panel-foot label { white-space: nowrap; }
.panel-foot .pair { margin-left: auto; }
.panel > details { margin-top: 1rem; }
.muted { color: var(--text-color-secondary); font-size: .875rem; }
.table-scroll { overflow-x: auto; container-type: inline-size; }
.grants { border-collapse: collapse; width: 100%; font-size: .9rem; }
.grants th, .grants td { text-align: left; padding: .65rem .5rem; border-bottom: 1px solid var(--surface-border); }
.grants thead th { background: var(--surface-ground); color: var(--text-color-secondary); font-size: .825rem; }
.grants tbody th { font-weight: 400; overflow-wrap: anywhere; min-width: 7rem; }
.grants tbody tr:hover { background: var(--surface-hover); }
.grants .muted { display: block; }
.grants time { font-variant-numeric: tabular-nums; }
.row-actions { white-space: nowrap; }
.row-actions button + button { margin-left: .25rem; }
@container (max-width: 52rem) {
  .grants, .grants tbody, .grants tr { display: block; }
  .grants thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .grants tr { padding: .5rem 0; border-top: 1px solid var(--surface-border); }
  .grants td, .grants tbody th { display: block; border: 0; padding: .35rem 0; }
  .grants td[data-label] { display: grid; grid-template-columns: 43% 1fr; gap: .5rem; justify-items: start; }
  .grants td[data-label]::before { content: attr(data-label); color: var(--text-color-secondary); }
}
summary { cursor: pointer; font-weight: 600; }
.pair { display: inline-flex; align-items: center; flex-wrap: wrap; gap: .5rem; }
select, input { min-width: 0; max-width: 100%; }
label { display: flex; gap: 0.5rem; align-items: center; }
li { margin: 0.25rem 0; overflow-wrap: anywhere; }
@media (max-width: 640px) {
  label:has(select) { flex-direction: column; align-items: stretch; }
  button { max-width: 100%; }
}
</style>
