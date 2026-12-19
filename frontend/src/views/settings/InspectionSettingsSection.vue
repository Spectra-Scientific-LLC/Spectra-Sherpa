<template>
  <section class="inspection-settings">
    <ClaudeDesktopSetup
      v-if="setupEnabled && setup" :project-id="project.currentProjectId ?? null"
      :adapter-installed="setup.adapter_installed" :options="accessOptions" :directory="directory" :headers="headers"
      @changed="refresh" />
    <details v-if="setupEnabled">
    <summary>Other ways to connect</summary>
    <fieldset class="client-picker" :disabled="busy">
      <legend>Choose your app</legend>
      <label v-for="option in clients" :key="option">
        <input type="radio" name="inspection-client" :value="option" v-model="client" /> {{ option }}
      </label>
    </fieldset>
    <label>Connection
      <select v-model="pairChoice" aria-label="Connection method" :disabled="busy">
        <option value="">Single-project setup</option>
        <option value="new">Pair a new {{ client }} with protected storage</option>
        <option v-for="pair in clientPairs" :key="pair.pairing_id" :value="pair.pairing_id">
          {{ pair.assistant }} · {{ shortId(pair.pairing_id) }}
        </option>
      </select>
    </label>
    <p v-if="!pairChoice && !project.currentProjectId">Select a project to connect it.</p>
    <template v-else>
      <p v-if="!pairChoice && client === 'ChatGPT'">Using an installed project plugin? Keep Sherpa running, restart ChatGPT Desktop, start a new local chat, then click <strong>+ → Sherpa Project {{ project.currentProjectId }}</strong>. Ask about your workflow and open Communications Log below.</p>
      <ol class="steps">
        <li>
          <h4>Check the local adapter</h4>
          <p v-if="!setup">Checking this installation…</p>
          <p v-else-if="setup.command.startsWith('/Volumes/') && setup.command.includes('.app/Contents/')">
            Open Spectra Sherpa from Applications before connecting. This connection would require the volume to stay mounted.
          </p>
          <p v-else-if="setup.adapter_installed" class="ready">The adapter is installed in this Spectra Sherpa environment.</p>
          <template v-else>
            <p>Install the optional adapter into the Python environment that runs Spectra Sherpa, then restart Spectra Sherpa:</p>
            <pre data-snippet="install"><code>{{ installCommand }}</code></pre>
            <Button label="Copy install command" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(installCommand, 'Install command')" />
          </template>
        </li>

        <li>
          <h4>Connect {{ client }}</h4>
          <form @submit.prevent="createConnection">
            <label v-if="pairChoice">Grant access to
              <select v-model="target" aria-label="Grant project" :disabled="busy">
                <option :value="null" disabled>Choose a project</option>
                <option v-for="item in directory" :key="item.id" :value="item.id">{{ item.name }} · Project {{ item.id }}</option>
              </select>
            </label>
            <strong v-else>{{ project.currentProject?.name || `Project ${project.currentProjectId}` }}</strong>
            <p v-if="alreadyGranted" role="status">This assistant already has a grant here. Renew or revoke it in MCP Connections.</p>
            <fieldset :disabled="busy || alreadyGranted">
              <legend>{{ client }} can read</legend>
              <label v-for="option in accessOptions" :key="option.value">
                <input v-model="access" type="radio" name="access_level" :value="option.value" />
                <span><strong>{{ option.label }}</strong> {{ option.detail }}</span>
              </label>
              <p class="hint">Raw spectra and sample identities are never shared. Your privacy settings above still apply.</p>
            </fieldset>
            <label v-if="!pairChoice">Connection name <InputText v-model="label" maxlength="80" required :disabled="busy" /></label>
            <label>Expires after
              <select v-model="ttl" :disabled="busy">
                <option :value="3600">1 hour</option>
                <option :value="86400">1 day</option>
                <option :value="604800">7 days</option>
              </select>
            </label>
            <p class="consent">{{ client }} sends what it reads to {{ client === 'Claude' ? 'Anthropic' : 'OpenAI' }} to answer you.</p>
            <template v-if="pairChoice">
              <p v-if="access && access !== 'catalog'">Access covers all current and future workflow sheets in this project until expiry or revocation.</p>
              <Button
:label="pairChoice === 'new' ? 'Agree and pair ' + client : 'Agree and grant project access'"
                icon="pi pi-link" type="submit" :disabled="busy || !access || !target || alreadyGranted || !setup?.adapter_installed" />
            </template>
            <Button v-else :label="directInstall ? 'Agree and install ChatGPT plugin for Project ' + project.currentProjectId : 'Agree and create connection'" icon="pi pi-link" type="submit" :disabled="busy || !access || !label.trim()" />
          </form>
        </li>

        <li v-if="!pairChoice && (!directInstall || issued)">
          <h4>Add the connection to {{ client }}</h4>
          <p v-if="!issued && client === 'Claude'">Create a connection above to generate your configuration.</p>
          <div v-if="issued && directInstall">
            <Button :label="`Retry plugin installation for Project ${project.currentProjectId}`" icon="pi pi-refresh" class="p-button-outlined" type="button" :disabled="busy" @click="retryInstall" />
          </div>
          <div v-else-if="issued" class="credential" role="status">
            <dl>
              <dt>Client ID</dt>
              <dd><code>{{ issued.client_id }}</code> names this connection. It is not secret.</dd>
              <dt>Credential</dt>
              <dd>
                <input :value="issued.credential" aria-label="Credential" readonly autocomplete="off" spellcheck="false" />
                This password is shown only now. Keep the configuration private.
                If you lose it, revoke this connection and create a new one.
              </dd>
            </dl>
            <template v-if="client === 'Claude'">
            <h5>Claude Desktop</h5>
            <p>
              Open Settings → Desktop app → Extensions → Manage → Local MCP servers → Edit config.
              In the folder that opens, open <code>claude_desktop_config.json</code> in a text editor.
              For an empty or new file, paste the full configuration below and save it with the .json extension.
            </p>
            <pre data-snippet="desktop"><code>{{ desktopConfig }}</code></pre>
            <Button label="Copy Claude Desktop configuration" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(desktopConfig, 'Claude Desktop configuration')" />
            <details>
              <summary>Where to paste in an existing file</summary>
              <p>If your file has an <code>"mcpServers"</code> object, copy the Sherpa entry and paste it inside that object, alongside your other server. Separate entries with a comma. If this project already has an entry, replace just that entry.</p>
              <Button label="Copy Sherpa entry only" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(serverEntry, 'Sherpa entry')" />
              <p>This example shows the placement. Keep your actual preferences and existing servers.</p>
              <pre data-snippet="merge"><code>{{ mergeExample }}</code></pre>
              <p>If your file has preferences but no <code>"mcpServers"</code>, add the block below inside the outer braces. Place a comma between it and the preceding setting.</p>
              <Button label="Copy mcpServers block" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(serversProperty, 'mcpServers property')" />
            </details>
            <details><summary>Claude Code</summary>
            <p>Run this once in a terminal. It contains the credential, so it is also kept in your shell history.</p>
            <pre data-snippet="code"><code>{{ claudeCodeCommand }}</code></pre>
            <Button label="Copy Claude Code command" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(claudeCodeCommand, 'Claude Code command')" />
            </details>
            </template>
            <template v-else>
              <p>Save this private configuration on this computer. Keep the file in place while the project plugin uses it.</p>
              <Button label="Save project configuration" icon="pi pi-save" class="p-button-outlined" type="button" @click="downloadText(desktopConfig, serverName + '.json', 'application/json')" />
            </template>
            <Button label="Done, hide the credential" icon="pi pi-check" class="done p-button-text" type="button" @click="issued = null" />
          </div>
          <template v-if="!pairChoice && client === 'ChatGPT' && !directInstall">
            <h5>First-time plugin setup on Windows</h5>
            <p>Create a separate connection to revoke ChatGPT independently. A shared JSON file gives both apps the same access, expiry and log label.</p>
            <p>Use the Windows Sherpa desktop installer, ChatGPT Desktop, Node.js and the Codex CLI with plugin commands. Copy the setup block into ordinary PowerShell. When prompted, enter the full path to your saved project configuration or Claude configuration. This installs a local plugin for this project.</p>
            <Button label="Copy Windows plugin setup" icon="pi pi-copy" class="p-button-outlined" type="button" @click="copy(pluginSetup, 'Local plugin setup')" />
            <details><summary>View PowerShell setup</summary><pre data-snippet="plugin"><code>{{ pluginSetup }}</code></pre></details>
          </template>
        </li>

        <li v-if="!pairChoice">
          <h4>Restart {{ client }} and ask</h4>
          <p v-if="client === 'Claude'">
            Quit and reopen Claude Desktop, or start a new Claude Code session. Spectra Sherpa must be running.
          </p>
          <p v-else>Keep Sherpa open. Fully quit and reopen ChatGPT Desktop. Start a new local chat, click <strong>+</strong>, then select <strong>Sherpa Project {{ project.currentProjectId }}</strong>.</p>
          <p>Try “Which regression methods does Sherpa have?” With run access, try “List my saved runs and describe the workflow used for the latest run.” Open Communications Log and click Apply filters to verify the request.</p>
        </li>
      </ol>

    </template>
    </details>
    <details open @toggle="onPanelToggle">
      <summary>MCP Connections</summary>
      <p v-if="setup">All projects use the same local address <code>{{ setup.workbench_url }}</code>.</p>
      <p v-if="portChanged" role="alert">The previous port {{ setup?.previous_port }} was unavailable. The desktop adapter discovers the new address automatically.</p>
      <label v-if="setupEnabled && directory.some(p => p.connections.some(c => !c.revoked_at))">Renew access for
        <select v-model="renewSeconds" :disabled="busy"><option :value="3600">1 hour from now</option>
          <option :value="86400">1 day from now</option><option :value="604800">7 days from now</option></select>
      </label>
      <div v-for="pair in pairings" :key="pair.pairing_id" class="pair">
        <strong>{{ pair.assistant }} · {{ shortId(pair.pairing_id) }}</strong>
        <Button
          v-if="confirmDisconnect !== pair.pairing_id" :disabled="busy"
          :aria-label="'Disconnect ' + pair.assistant + ' · ' + shortId(pair.pairing_id)"
          label="Disconnect" class="p-button-outlined p-button-sm"
          @click="confirmDisconnect = pair.pairing_id" />
        <template v-else>
          <Button label="Disconnect from all projects" :disabled="busy" class="p-button-danger p-button-sm" @click="disconnect(pair)" />
          <Button label="Cancel" :disabled="busy" class="p-button-text p-button-sm" @click="confirmDisconnect = ''" />
        </template>
          <details v-if="setup && setupEnabled">
            <summary>Protected adapter setup</summary>
            <pre data-snippet="protected"><code>{{ protectedConfig(pair.pairing_id) }}</code></pre>
            <Button label="Copy adapter configuration" class="p-button-outlined p-button-sm" @click="copy(protectedConfig(pair.pairing_id), 'Adapter configuration')" />
          </details>
      </div>
      <article v-for="item in directory" :key="item.id">
        <h4>{{ item.name }} · Project {{ item.id }}</h4>
        <p v-if="!item.connections.length">No MCP connections.</p>
        <ul v-else><li v-for="connection in item.connections" :key="connection.client_id">
          <strong>{{ connectionLabel(connection) }}</strong> · {{ status(connection) }} · {{ accessSummary(connection) }}<br>
          Client <code>{{ connection.client_id }}</code> · Expires {{ localTime(connection.expires_at) }}
          · Last successful request {{ localTime(connection.last_success) }}
          <div v-if="!connection.revoked_at" class="grant-actions">
            <Button
              v-if="setupEnabled"
              label="Renew access"
              :aria-label="'Renew access for ' + actionTarget(connection)"
              icon="pi pi-clock"
              class="p-button-outlined p-button-sm"
              :disabled="busy"
              @click="renew(item.id, connection.client_id)"
            />
            <Button
              :label="'Revoke ' + connection.client_label"
              :aria-label="'Revoke ' + actionTarget(connection)"
              icon="pi pi-ban"
              class="p-button-outlined p-button-danger p-button-sm"
              :disabled="busy"
              @click="revoke(item.id, connection.client_id)"
            />
          </div>
        </li></ul>
      </article>
      <details v-if="setup" :open="portChanged">
        <summary>Repair a Claude or ChatGPT connection</summary>
        <p v-if="setup.started_at">Keep Sherpa Desktop running. Claude and ChatGPT use the installed adapter to find
          Sherpa on each request. For an expired connection, choose a duration and click Renew access above.
          After upgrading the adapter, fully quit and reopen the client once. In ChatGPT, open a local chat and select the project with +.</p>
        <p v-else>Use the displayed Workbench address for this browser-based installation. Renew access above when a connection expires.</p>
        <p>Ask the client about this project, then open Communications Log to verify a successful request.</p>
      </details>
    </details>
    <InspectionLog :key="String(auth.user?.id) + ':' + auth.sessionRevision" :directory="directory" :connection-label="connectionLabel" />
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import InspectionLog from './InspectionLog.vue';
import ClaudeDesktopSetup from './ClaudeDesktopSetup.vue';
import api from '@/api/client';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import windowsPluginSetup from './installChatGptPlugin.ps1?raw';
import { downloadText } from '@/utils/download';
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
const clients = ['Claude', 'ChatGPT'] as const;
const client = ref<typeof clients[number]>('Claude');
type Pairing = components['schemas']['PairingInfo'];
const pairings = ref<Pairing[]>([]);
const pairChoice = ref('');
const confirmDisconnect = ref('');
const target = ref<number | null>(project.currentProjectId ?? null);

const clientPairs = computed(() => pairings.value.filter(pair => pair.assistant === client.value));
const alreadyGranted = computed(() => !!pairChoice.value && !!directory.value.find(item => item.id === target.value)
  ?.connections.some(c => c.pairing_id === pairChoice.value && !c.revoked_at));
const directInstall = computed(() => client.value === 'ChatGPT' && !!window.spectraDesktop?.installChatGptProject);
const pluginSetup = computed(() => windowsPluginSetup.replace('__PROJECT_ID__', String(project.currentProjectId)));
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
const issued = ref<components['schemas']['CreatedInspectionClient'] | null>(null);
const setup = ref<components['schemas']['InspectionSetup'] | null>(null);
const label = ref('Claude');
const ttl = ref(86400);
const renewSeconds = ref(86400);
const access = ref<Access | null>(null);
const busy = ref(false);
const error = ref('');
const message = ref('');
const headers = { 'X-Spectra-Workbench': 'inspection' };
const identity = () => [auth.user?.id, auth.sessionRevision, project.currentProjectId, props.setupEnabled];
const scope = useScopedRequest(identity, () => {
  directory.value = []; issued.value = null; pairings.value = [];
  pairChoice.value = ''; confirmDisconnect.value = ''; target.value = project.currentProjectId ?? null;
  access.value = null; label.value = client.value; busy.value = false; error.value = ''; message.value = '';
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
const serverEntry = computed(() => {
  if (!desktopConfig.value) return '';
  return JSON.stringify(JSON.parse(desktopConfig.value).mcpServers, null, 2).slice(2, -2).trimStart();
});
const serversProperty = computed(() => desktopConfig.value.slice(2, -2).trimStart());
const mergeExample = computed(() => JSON.stringify({
  preferences: { theme: 'system' },
  mcpServers: {
    'existing-server': { command: 'your-existing-command' },
    [serverName.value]: { command: 'your Sherpa executable', args: ['your generated arguments'], env: { SPECTRA_INSPECTION_CREDENTIAL: 'your generated credential' } },
  },
}, null, 2));
function protectedConfig(id: string) {
  if (!setup.value) return '';
  const args = [...setup.value.args, '--pairing-id', id];
  return JSON.stringify({ mcpServers: { [`sherpa-${shortId(id)}`]: { command: setup.value.command, args } } }, null, 2);
}
watch([pairChoice, target], () => { issued.value = null; access.value = null; message.value = ''; error.value = ''; });
watch(client, () => {
  pairChoice.value = '';
  issued.value = null; access.value = null; label.value = client.value; message.value = ''; error.value = '';
});
function onPanelToggle(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open && !busy.value) void refresh();
}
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
    if (pairChoice.value === pair.pairing_id) pairChoice.value = '';
    confirmDisconnect.value = '';
    await refresh();
    if (ticket.isCurrent()) message.value = (data.credential_removed ? 'Disconnected from all projects.' :
      'Access revoked for all projects. Sherpa could not confirm removal of the inactive credential from protected storage.')
      + (data.settings_removed === false ? ' Claude Desktop still lists Sherpa in its settings. That entry no longer gives access.' : '');
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not confirm disconnection. Check MCP Connections.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function grantProject() {
  if (busy.value || !target.value || !access.value || alreadyGranted.value || !setup.value?.adapter_installed) return;
  const ticket = scope.begin();
  const projectId = target.value;
  const body: components['schemas']['PairProject'] = {
    assistant: client.value, pairing_id: pairChoice.value === 'new' ? null : pairChoice.value,
    access: access.value, ttl_seconds: ttl.value, confirm_external_provider: true,
  };
  busy.value = true; error.value = ''; message.value = '';
  try {
    const { data } = await api.post<Pairing>(`/projects/${projectId}/inspection-pairings`, body, { headers });
    if (!ticket.isCurrent()) return;
    pairChoice.value = data.pairing_id; access.value = null;
    await refresh();
    if (ticket.isCurrent()) message.value = `${data.assistant} · ${shortId(data.pairing_id)} granted Project ${projectId}. Open MCP Connections for adapter setup.`;
  } catch (err) {
    if (ticket.isCurrent()) error.value = (err as { response?: { status: number } })?.response?.status === 503 ?
      'Protected storage is unavailable. Check the OS credential store and installed MCP adapter.' :
      'Could not confirm access. Check MCP Connections before retrying.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function createConnection() {
  if (pairChoice.value) return grantProject();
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
      void refresh();
      if (directInstall.value) await installIssued(data);
    }
  } catch {
    if (ticket.isCurrent()) error.value = 'Could not create a connection. Refresh the list before retrying; revoke any connection you did not receive a credential for.';
  } finally { if (ticket.isCurrent()) busy.value = false; }
}

async function installIssued(data: components['schemas']['CreatedInspectionClient']) {
  const ticket = scope.capture();
  try {
    await window.spectraDesktop!.installChatGptProject!(data.project_id, data.client_id, data.credential);
    if (ticket.isCurrent()) {
      issued.value = null;
      message.value = `Installed Sherpa Project ${data.project_id}. Restart ChatGPT Desktop, start a new local chat and select it with +.`;
    }
  } catch (err) {
    if (ticket.isCurrent()) error.value = err instanceof Error ? err.message : 'Could not install the project plugin. Check that ChatGPT Desktop is installed and retry.';
  }
}

async function retryInstall() {
  if (busy.value || !issued.value) return;
  const ticket = scope.capture();
  busy.value = true; error.value = '';
  try { await installIssued(issued.value); }
  finally { if (ticket.isCurrent()) busy.value = false; }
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

let timer: ReturnType<typeof setInterval>;
onMounted(() => { timer = setInterval(() => { if (!document.hidden && !busy.value) void refresh(); }, 15000); });
onUnmounted(() => clearInterval(timer));
void loadSetup();
watch(identity, () => { void refresh(); }, { immediate: true });
</script>

<style scoped>
.inspection-settings { display: grid; gap: 1rem; }
.inspection-settings > details { background: var(--surface-card); border: 1px solid var(--surface-border); border-radius: 8px; padding: 1rem; min-width: 0; }
summary { cursor: pointer; font-weight: 600; }
.grant-actions { display: flex; flex-wrap: wrap; gap: .5rem; margin-block: .5rem 1rem; }
.pair details { min-width: 0; max-width: 100%; }
.pair { overflow-wrap: anywhere; display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; margin-block: .75rem; }
select, input { min-width: 0; max-width: 100%; }
article, .steps li, form { min-width: 0; overflow-wrap: anywhere; }
.client-picker { display: flex; flex-wrap: wrap; margin-top: 1rem; }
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
@media (max-width: 640px) {
  label:has(select) { flex-direction: column; align-items: stretch; }
  .steps { padding-left: 1rem; }
  fieldset { min-width: 0; }
  button { max-width: 100%; }
}
</style>
