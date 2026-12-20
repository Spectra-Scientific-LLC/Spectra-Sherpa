<template>
  <section class="inspection-settings">
    <ClaudeDesktopSetup
      v-if="setupEnabled && setup" :project-id="project.currentProjectId ?? null"
      :adapter-installed="setup.adapter_installed" :command="setup.command" :options="accessOptions" :directory="directory" :headers="headers"
      @changed="refresh" />
    <section class="panel" aria-labelledby="connected-apps-title">
      <header class="panel-head">
        <h3 id="connected-apps-title">Connected apps</h3>
        <Tag :severity="activeCount ? 'success' : 'info'" :value="activeCount ? `${activeCount} active` : 'None'" />
        <span class="panel-tools">
          <Button label="Refresh" icon="pi pi-refresh" class="p-button-text p-button-sm" :disabled="busy" @click="refresh()" />
        </span>
      </header>
      <p v-if="portChanged" role="alert">The previous port {{ setup?.previous_port }} was unavailable. The desktop adapter discovers the new address automatically.</p>
      <p v-if="!shownGrants.length" class="muted">No app can read your projects.</p>
      <div v-else class="table-scroll"><table class="grants">
        <thead><tr><th>App and project</th><th>Can read</th><th>State</th><th>Expires</th><th>Actions</th></tr></thead>
        <tbody><tr v-for="{ item, connection } in shownGrants" :key="connection.client_id">
          <td><strong>{{ connectionLabel(connection) }}</strong><span class="muted">{{ item.name }} · Project {{ item.id }}</span></td>
          <td>{{ accessSummary(connection) }}</td>
          <td><Tag :severity="severity(connection)" :value="status(connection)" /><span class="muted">Last read {{ localTime(connection.last_success) }}</span></td>
          <td>{{ localTime(connection.expires_at) }}</td>
          <td class="row-actions"><template v-if="!connection.revoked_at">
            <Button
              v-if="setupEnabled" label="Renew" :aria-label="'Renew access for ' + actionTarget(connection)"
              class="p-button-outlined p-button-sm" :disabled="busy" @click="renew(item.id, connection.client_id)" />
            <Button
              label="Revoke" :aria-label="'Revoke ' + actionTarget(connection)"
              class="p-button-outlined p-button-danger p-button-sm" :disabled="busy" @click="revoke(item.id, connection.client_id)" />
          </template></td>
        </tr></tbody>
      </table></div>
      <footer class="panel-foot">
        <label v-if="setupEnabled && openGrants.length">Renew access for
          <select v-model="renewSeconds" :disabled="busy"><option :value="3600">1 hour</option>
            <option :value="86400">1 day</option><option :value="604800">7 days</option></select>
        </label>
        <Button
          v-if="endedCount" :label="showEnded ? 'Hide ended' : `Show ${endedCount} ended`" :aria-expanded="showEnded"
          class="p-button-text p-button-sm" @click="showEnded = !showEnded" />
        <span v-for="pair in pairings" :key="pair.pairing_id" class="pair">
          <Button
            v-if="confirmDisconnect !== pair.pairing_id" :disabled="busy"
            :aria-label="'Disconnect ' + pair.assistant + ' · ' + shortId(pair.pairing_id)"
            :label="pairings.length > 1 ? `Disconnect ${pair.assistant} · ${shortId(pair.pairing_id)}` : `Disconnect ${pair.assistant}`"
            class="p-button-outlined p-button-danger p-button-sm" @click="confirmDisconnect = pair.pairing_id" />
          <template v-else>
            <Button label="Disconnect from all projects" :disabled="busy" class="p-button-danger p-button-sm" @click="disconnect(pair)" />
            <Button label="Cancel" :disabled="busy" class="p-button-text p-button-sm" @click="confirmDisconnect = ''" />
          </template>
        </span>
      </footer>
      <details v-if="setup" :open="portChanged">
        <summary>Technical details</summary>
        <p>Local address <code>{{ setup.workbench_url }}</code></p>
        <ul v-if="shownGrants.length"><li v-for="{ connection } in shownGrants" :key="connection.client_id">
          {{ connectionLabel(connection) }}: client <code>{{ connection.client_id }}</code></li></ul>
        <p v-if="setup.started_at">After an upgrade, quit the app and open it again once.</p>
        <p v-else>Sherpa runs in a browser here, so apps use the address above.</p>
      </details>
      <p v-if="message" role="status">{{ message }}</p>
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
  { value: 'summaries', label: 'Methods and project summaries.', detail: "Also this project's dataset and workflow summaries." },
  {
    value: 'results',
    label: 'Methods, summaries and run results (recommended for analysis).',
    detail: 'Also run settings, validation metrics, diagnostics and comparisons.',
  },
];

const project = useProjectStore();
const props = withDefaults(defineProps<{ setupEnabled?: boolean }>(), { setupEnabled: true });
type Pairing = components['schemas']['PairingInfo'];
const pairings = ref<Pairing[]>([]);
const confirmDisconnect = ref('');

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
function actionTarget(c: components['schemas']['ProjectConnection']) {
  return `${connectionLabel(c)} · Project ${c.project_id}`;
}
const portChanged = computed(() => !!setup.value?.previous_port && String(setup.value.previous_port) !== new URL(setup.value.workbench_url).port);
const localTime = (value: string | null) => value ? new Date(value).toLocaleString() : 'never';
function status(c: components['schemas']['ProjectConnection']) {
  if (c.revoked_at) return 'Revoked';
  if (Date.parse(c.expires_at) <= Date.now()) return 'Expired';
  if (!props.setupEnabled) return 'External access disabled';
  if (!setup.value?.adapter_installed) return 'Adapter unavailable';
  // A browser Workbench records no start time, so it cannot tell sessions apart.
  if (c.last_success && !setup.value.started_at) return 'Verified';
  return c.last_success && setup.value.started_at && Date.parse(c.last_success) >= Date.parse(setup.value.started_at) ? 'Verified this session' : 'Awaiting verification';
}
type Grant = components['schemas']['ProjectConnection'];
const severity = (c: Grant) => ({ Verified: 'success', 'Verified this session': 'success', 'Awaiting verification': 'info',
  Revoked: 'info', Expired: 'warning' } as Record<string, string>)[status(c)] ?? 'warning';
const showEnded = ref(false);
const grants = computed(() => directory.value.flatMap(item => item.connections.map(connection => ({ item, connection }))));
const isActive = (c: Grant) => !c.revoked_at && Date.parse(c.expires_at) > Date.now();
const openGrants = computed(() => grants.value.filter(({ connection }) => !connection.revoked_at));
const activeCount = computed(() => grants.value.filter(({ connection }) => isActive(connection)).length);
// Expired access can still be renewed, so only revoked rows are put away.
const endedCount = computed(() => grants.value.length - openGrants.value.length);
const shownGrants = computed(() => showEnded.value ? grants.value : openGrants.value);
const setup = ref<components['schemas']['InspectionSetup'] | null>(null);
const renewSeconds = ref(86400);
const busy = ref(false);
const error = ref('');
const message = ref('');
const headers = { 'X-Spectra-Workbench': 'inspection' };
const identity = () => [auth.user?.id, auth.sessionRevision, project.currentProjectId, props.setupEnabled];
const scope = useScopedRequest(identity, () => {
  directory.value = []; pairings.value = []; confirmDisconnect.value = '';
  busy.value = false; error.value = ''; message.value = '';
}, { abortOnInvalidate: false });

function accessSummary(connection: ConnectionInfo): string {
  if (connection.retained_results && connection.project_summaries) return 'Methods, summaries and run results';
  if (connection.retained_results) return 'Methods and run results';
  return connection.project_summaries ? 'Methods and project summaries' : 'Analysis methods only';
}

async function loadSetup() {
  try {
    const { data } = await api.get<components['schemas']['InspectionSetup']>('/inspection-setup', { headers });
    setup.value = data;
  } catch {
    error.value = 'Could not read this installation\'s connection settings.';
  }
}

async function refresh() {
  const ticket = scope.capture();
  try {
    const { data } = await api.get<components['schemas']['ProjectConnections'][]>('/inspection-projects', { headers });
    if (ticket.isCurrent()) directory.value = data;
    const result = await api.get<Pairing[]>('/inspection-pairings', { headers });
    if (ticket.isCurrent()) pairings.value = result.data;
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not load connections.';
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
    if (ticket.isCurrent()) error.value = 'Could not confirm disconnection. Check Connected apps.';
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
      message.value = `${connectionLabel(data)} access renewed until ${localTime(data.expires_at)}.`;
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
void loadSetup();
watch(identity, () => { void refresh(); }, { immediate: true });
</script>

<style scoped>
.inspection-settings { display: grid; gap: 1rem; }
.panel { background: var(--surface-card); border: 1px solid var(--surface-border); border-radius: 8px; padding: 1.25rem; min-width: 0; }
.panel-head { display: flex; align-items: center; gap: .75rem; margin-bottom: .75rem; }
.panel-head h3 { margin: 0; }
.panel-tools { margin-left: auto; }
.panel-foot { display: flex; align-items: center; flex-wrap: wrap; gap: .75rem; margin-top: 1rem; }
.panel-foot label { white-space: nowrap; }
.panel-foot .pair { margin-left: auto; }
.panel > details { margin-top: 1rem; }
.muted { color: var(--text-color-secondary); font-size: .875rem; }
.table-scroll { overflow-x: auto; }
.grants { border-collapse: collapse; width: 100%; }
.grants th, .grants td { text-align: left; vertical-align: top; padding: .6rem .75rem .6rem 0; border-bottom: 1px solid var(--surface-border); }
.grants td > .muted { display: block; margin-top: .25rem; }
.row-actions { white-space: nowrap; }
.row-actions button + button { margin-left: .5rem; }
summary { cursor: pointer; font-weight: 600; }
.pair { display: inline-flex; align-items: center; flex-wrap: wrap; gap: .5rem; }
select, input { min-width: 0; max-width: 100%; }
label { display: flex; gap: 0.5rem; align-items: center; }
li { margin: 0.25rem 0; }
@media (max-width: 640px) {
  label:has(select) { flex-direction: column; align-items: stretch; }
  button { max-width: 100%; }
}
</style>
