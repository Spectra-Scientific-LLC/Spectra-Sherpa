<template>
  <section class="inspection-settings">
    <h3>Connect Claude</h3>
    <p>
      Let Claude Desktop or Claude Code read this project's analysis through a local, read-only connection.
      Claude cannot run, change or delete anything in Spectra Sherpa.
    </p>
    <p v-if="!project.currentProjectId">Select a project to connect it.</p>
    <template v-else>
      <ol class="steps">
        <li>
          <h4>Install the Claude adapter</h4>
          <p v-if="!setup">Checking this installation…</p>
          <p v-else-if="setup.adapter_installed" class="ready">The adapter is installed in this Spectra Sherpa environment.</p>
          <template v-else>
            <p>Install the optional adapter into the Python environment that runs Spectra Sherpa, then restart Spectra Sherpa:</p>
            <pre data-snippet="install"><code>{{ installCommand }}</code></pre>
            <button type="button" @click="copy(installCommand, 'Install command')">Copy install command</button>
          </template>
        </li>

        <li>
          <h4>Create a connection for {{ project.currentProject?.name || `project ${project.currentProjectId}` }}</h4>
          <form @submit.prevent="createConnection">
            <fieldset :disabled="busy">
              <legend>Claude can read</legend>
              <label v-for="option in accessOptions" :key="option.value">
                <input v-model="access" type="radio" name="access_level" :value="option.value" />
                <span><strong>{{ option.label }}</strong> {{ option.detail }}</span>
              </label>
              <p class="hint">Raw spectra and sample identities are never shared. Your privacy settings above still apply.</p>
            </fieldset>
            <label>Connection name <input v-model="label" maxlength="80" required :disabled="busy" /></label>
            <label>Expires after
              <select v-model="ttl" :disabled="busy">
                <option :value="3600">1 hour</option>
                <option :value="86400">1 day</option>
                <option :value="604800">7 days</option>
              </select>
            </label>
            <p class="consent">Claude sends what it reads to its AI provider, Anthropic, to answer you.</p>
            <button type="submit" :disabled="busy || !access || !label.trim()">Agree and create connection</button>
          </form>
        </li>

        <li>
          <h4>Add the connection to Claude</h4>
          <p v-if="!issued">Create a connection to get a configuration you can paste into Claude.</p>
          <div v-else class="credential" role="status">
            <dl>
              <dt>Client ID</dt>
              <dd><code>{{ issued.client_id }}</code> names this connection. It is not secret.</dd>
              <dt>Credential</dt>
              <dd>
                <input :value="issued.credential" aria-label="Credential" readonly autocomplete="off" spellcheck="false" />
                The password for this connection. It is shown only now; Claude keeps it in its own settings.
                If you lose it, revoke this connection and create a new one.
              </dd>
            </dl>
            <p>Both are already filled in below. Use the one for your Claude app:</p>
            <h5>Claude Desktop</h5>
            <p>
              Open Claude Desktop → Settings → Developer → Edit Config, and add this entry to
              <code>claude_desktop_config.json</code>. If the file already has <code>"mcpServers"</code>, add only the inner
              <code>"{{ serverName }}"</code> entry to it.
            </p>
            <pre data-snippet="desktop"><code>{{ desktopConfig }}</code></pre>
            <button type="button" @click="copy(desktopConfig, 'Claude Desktop configuration')">Copy Claude Desktop configuration</button>
            <h5>Claude Code</h5>
            <p>Run this once in a terminal. It contains the credential, so it is also kept in your shell history.</p>
            <pre data-snippet="code"><code>{{ claudeCodeCommand }}</code></pre>
            <button type="button" @click="copy(claudeCodeCommand, 'Claude Code command')">Copy Claude Code command</button>
            <button type="button" class="done" @click="issued = null">Done, hide the credential</button>
          </div>
        </li>

        <li>
          <h4>Restart Claude and ask</h4>
          <p>
            Quit and reopen Claude Desktop, or start a new Claude Code session. Spectra Sherpa must be running.
            Then ask, for example: <q>Using Spectra Sherpa, list the runs in my project and compare their validation errors.</q>
          </p>
        </li>
      </ol>

      <p v-if="message" role="status">{{ message }}</p>
      <p v-if="error" role="alert">{{ error }}</p>

      <h4>Connections</h4>
      <button type="button" :disabled="busy" @click="refresh">Refresh connections and history</button>
      <ul aria-label="Inspection connections">
        <li v-for="connection in connections" :key="connection.client_id">
          {{ connection.client_label }} — {{ accessSummary(connection) }} —
          {{ connection.revoked_at ? 'Revoked' : `Expires ${new Date(connection.expires_at).toLocaleString()}` }}
          <button v-if="!connection.revoked_at" type="button" :disabled="busy" @click="revoke(connection.client_id)">Revoke {{ connection.client_label }}</button>
        </li>
      </ul>
      <h4>Recent requests from Claude</h4>
      <p>Local history records the operation and outcome, without credentials or response contents. The latest 100 entries are shown.</p>
      <ul aria-label="Inspection call history">
        <li v-for="call in calls" :key="call.id">{{ new Date(call.created_at).toLocaleString() }} — {{ call.operation }}: {{ call.outcome }}</li>
      </ul>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import api from '@/api/client';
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
const auth = useAuthStore();
const connections = ref<ConnectionInfo[]>([]);
const calls = ref<components['schemas']['InspectionCallInfo'][]>([]);
const issued = ref<components['schemas']['CreatedInspectionClient'] | null>(null);
const setup = ref<components['schemas']['InspectionSetup'] | null>(null);
const label = ref('Claude');
const ttl = ref(86400);
const access = ref<Access | null>(null);
const busy = ref(false);
const error = ref('');
const message = ref('');
const headers = { 'X-Spectra-Workbench': 'inspection' };
const identity = () => [auth.user?.id, auth.sessionRevision, project.currentProjectId];
const scope = useScopedRequest(identity, () => {
  connections.value = []; calls.value = []; issued.value = null;
  access.value = null; label.value = 'Claude'; busy.value = false; error.value = ''; message.value = '';
}, { abortOnInvalidate: false });

function shellQuote(value: string): string {
  return /^[\w@%+=:,./-]+$/.test(value) ? value : `"${value.replace(/(["\\$`])/g, '\\$1')}"`;
}

const installCommand = computed(() => `${shellQuote(setup.value?.command ?? 'python')} -m pip install "spectra-sherpa[mcp]"`);
const serverName = computed(() => `spectra-sherpa-project-${issued.value?.project_id ?? project.currentProjectId}`);
const adapterArgs = computed(() => {
  if (!issued.value || !setup.value) return [];
  return [...setup.value.args, '--workbench-url', setup.value.workbench_url, '--project-id', String(issued.value.project_id), '--client-id', issued.value.client_id];
});
const desktopConfig = computed(() => {
  if (!issued.value || !setup.value) return '';
  const entry = { command: setup.value.command, args: adapterArgs.value, env: { [setup.value.credential_env]: issued.value.credential } };
  return JSON.stringify({ mcpServers: { [serverName.value]: entry } }, null, 2);
});
const claudeCodeCommand = computed(() => {
  if (!issued.value || !setup.value) return '';
  return [
    'claude mcp add --transport stdio --scope user',
    `--env ${setup.value.credential_env}=${issued.value.credential}`,
    serverName.value, '--', shellQuote(setup.value.command), ...adapterArgs.value.map(shellQuote),
  ].join(' ');
});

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
  if (project.currentProjectId === null) return;
  const ticket = scope.begin();
  const projectId = project.currentProjectId;
  busy.value = true; error.value = '';
  try {
    const [clients, history] = await Promise.all([
      api.get<ConnectionInfo[]>(`/projects/${projectId}/inspection-clients`, { headers }),
      api.get<components['schemas']['InspectionCallInfo'][]>(`/projects/${projectId}/inspection-calls`, { headers }),
    ]);
    if (ticket.isCurrent()) { connections.value = clients.data; calls.value = history.data; }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not load connections.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function createConnection() {
  if (busy.value || !access.value || project.currentProjectId === null) return;
  const ticket = scope.begin();
  const projectId = project.currentProjectId;
  busy.value = true; issued.value = null; error.value = ''; message.value = '';
  const body: components['schemas']['CreateInspectionClient'] = {
    client_label: label.value.trim(), ttl_seconds: ttl.value, confirm_external_provider: true,
    project_summaries: access.value !== 'catalog', retained_results: access.value === 'results',
  };
  try {
    const { data } = await api.post<components['schemas']['CreatedInspectionClient']>(`/projects/${projectId}/inspection-clients`, body, { headers });
    if (ticket.isCurrent()) {
      issued.value = data; access.value = null;
      const { credential: _credential, ...info } = data;
      connections.value.unshift(info);
    }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not create a connection. Refresh the list before retrying; revoke any connection you did not receive a credential for.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function revoke(clientId: string) {
  if (busy.value || project.currentProjectId === null) return;
  const ticket = scope.begin();
  const projectId = project.currentProjectId;
  busy.value = true; error.value = '';
  try {
    await api.delete(`/projects/${projectId}/inspection-clients/${clientId}`, { headers });
    if (ticket.isCurrent()) {
      if (issued.value?.client_id === clientId) issued.value = null;
      await refresh();
    }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not revoke this connection.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function copy(text: string, what: string) {
  const ticket = scope.capture();
  try {
    await navigator.clipboard.writeText(text);
    if (ticket.isCurrent()) message.value = issued.value && text.includes(issued.value.credential) ? `${what} copied. It contains the credential; keep it private.` : `${what} copied.`;
  } catch { if (ticket.isCurrent()) error.value = 'Could not copy. Select the text and copy it manually.'; }
}

void loadSetup();
watch(identity, () => { void refresh(); }, { immediate: true });
</script>

<style scoped>
.inspection-settings { margin-top: 2rem; }
.steps { display: grid; gap: 1.25rem; padding-left: 1.25rem; }
.steps h4 { margin: 0 0 0.5rem; }
form, .credential { display: grid; gap: 0.75rem; margin: 0.5rem 0; }
fieldset { display: grid; gap: 0.5rem; border: 1px solid var(--surface-border); border-radius: 6px; padding: 0.75rem; }
fieldset label { align-items: flex-start; }
label { display: flex; gap: 0.5rem; align-items: center; }
.hint, .consent { margin: 0; font-size: 0.9em; }
.ready { color: var(--ss-success-strong); }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.5rem 1rem; margin: 0; }
dt { font-weight: 600; }
dd { margin: 0; }
dd input { width: 100%; margin-bottom: 0.25rem; }
pre { margin: 0; padding: 0.75rem; overflow-x: auto; background: var(--surface-ground); border-radius: 6px; white-space: pre; }
button { width: fit-content; }
li { margin: 0.25rem 0; }
</style>
