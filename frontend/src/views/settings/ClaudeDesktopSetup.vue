<template>
  <section v-if="status || refreshFailed" class="panel" aria-labelledby="claude-desktop-title">
    <header class="panel-head">
      <h3 id="claude-desktop-title">Spectra Sherpa Local</h3>
      <Tag v-if="status && (target != null || state.severity === 'warning')" :severity="state.severity" :value="state.label" />
    </header>
    <p v-if="notice" role="status">
      {{ notice }}
      <template v-if="showReconnect && !busy && !refreshFailed && status?.state === 'not_configured' && directory.length">
        Choose what to share to reconnect Claude Desktop.
      </template>
    </p>
    <div v-if="status?.reset_revision && status.state !== 'blocked'" class="panel-foot">
      <span>Claude Desktop still lists old project connections that this Sherpa can’t use.</span>
      <Button
        label="Remove old connections" type="button" class="p-button-outlined"
        :loading="busy" :disabled="busy" @click="resetConnection" />
    </div>
    <p v-if="!status" class="muted">Sherpa could not check Claude Desktop's connection.</p>
    <template v-else-if="status.state === 'blocked'">
      <p role="status">{{ PROBLEMS[status.problem ?? 'unreadable'] }}</p>
      <p v-if="status.reset_revision" class="muted">
        Reset removes this connection from Claude Desktop. It also removes old Sherpa project entries without active access.
        {{ status.reset_revokes_access ? 'Claude will lose access to all projects shared through this connection.' : 'Other connections keep their access.' }}
      </p>
      <p v-else-if="!error" class="muted">Nothing was shared or changed.</p>
      <footer class="panel-foot">
        <Button label="Check again" icon="pi pi-refresh" class="p-button-outlined" type="button" :disabled="busy" @click="check()" />
        <Button
          v-if="status.problem === 'conflict' && status.reset_revision" label="Reset connection"
          type="button" :loading="busy" :disabled="busy" @click="resetConnection" />
      </footer>
    </template>
    <template v-else-if="!adapterInstalled">
      <p>Run this once in a terminal, then restart Spectra Sherpa.</p>
      <pre data-snippet="install"><code>{{ installCommand }}</code></pre>
    </template>
    <p v-else-if="!directory.length">Create a project first. Then you can let Claude read it.</p>
    <template v-else>
      <label>Project
        <select v-model="target" aria-label="Project for Claude" :disabled="busy">
          <option :value="null" disabled>Choose a project</option>
          <option v-for="item in directory" :key="item.id" :value="item.id">{{ item.name }}{{ directory.some(p => p.id !== item.id && p.name === item.name) ? ` · ${item.id}` : '' }}</option>
        </select>
      </label>
      <template v-if="target != null">
        <p v-if="grant && showTip" role="status">Keep Sherpa open. If you just set up Local, quit and reopen Claude Desktop.
            In a new chat, ask “Use Spectra Sherpa Local to {{ firstRequest }}.”</p>
        <p v-else-if="!grant">Let Claude read <strong>{{ projectName }}</strong>. Claude cannot run, change or delete anything.</p>
        <details :open="!grant || undefined">
          <summary>{{ grant ? 'Change access' : 'Choose what Claude can read' }}</summary>
          <fieldset :disabled="busy">
            <legend>Claude can read</legend>
            <label v-for="option in options" :key="option.value">
              <input v-model="access" type="radio" name="claude_desktop_access" :value="option.value" />
              <span><strong>{{ option.label }}</strong> {{ option.detail }}</span>
            </label>
          </fieldset>
          <fieldset v-if="access && access !== 'catalog' && attributes.length" :disabled="busy" class="attributes">
            <legend>Names Claude sees only as codes</legend>
            <p class="muted">Ticked names reach Claude as codes, such as WAF-3K7Q. You see the real names in Sherpa, with each code beside them in My Dataset.</p>
            <label v-for="item in attributes" :key="item.name">
              <input v-model="coded[item.name]" type="checkbox" :aria-label="`Send ${item.name} only as codes`" />
              <span>{{ item.name }}</span>
            </label>
          </fieldset>
          <Button
            v-if="attributeError && access && access !== 'catalog'" label="Check again"
            icon="pi pi-refresh" type="button" :disabled="busy" @click="loadAttributes(target)" />
          <p class="muted">Claude sends what it reads to Anthropic to answer you. Raw spectra and file contents never leave this computer. Sample, lot, wafer and target names leave only as codes unless you untick them.</p>
          <footer class="panel-foot">
            <label>Access ends after
              <select v-model="ttl" aria-label="Claude access ends after" :disabled="busy">
                <option :value="3600">1 hour</option>
                <option :value="86400">1 day</option>
                <option :value="604800">7 days</option>
              </select>
            </label>
            <Button
              :label="grant ? 'Agree and update access' : 'Agree and connect Claude Desktop'" icon="pi pi-link"
              type="button" :disabled="busy || !canSubmit" @click="connect" />
          </footer>
        </details>
        <p class="muted">In Claude Desktop, choose <strong>Spectra-Sherpa-Local-MCP</strong> for this computer. <strong>Spectra Sherpa Cloud</strong> uses the online service.</p>
      </template>
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="refreshFailed">
      <p role="alert">{{ status ? 'Could not refresh the connection status. It may have changed.' : 'Could not load the connection status. Check that Sherpa is running.' }}</p>
      <Button
        v-if="status?.state !== 'blocked'" label="Check again" icon="pi pi-refresh" class="p-button-outlined"
        type="button" :disabled="busy" @click="check()" />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import Button from 'primevue/button';
import Tag from 'primevue/tag';
import api from '@/api/client';
import type { components } from '@/types/api/v1';

type Status = components['schemas']['ClaudeDesktopStatus'];
type Problem = NonNullable<Status['problem']>;
type Access = components['schemas']['ConnectClaudeDesktop']['access'];
type Projects = components['schemas']['ProjectConnections'][];

const PROBLEMS: Record<Problem, string> = {
  not_installed: 'Claude Desktop was not found for this user. Install it and open it once, then check again.',
  unreadable: "Claude's settings file could not be read. Check its permissions, then check again.",
  invalid: "Claude's settings file has an error. Sherpa left it unchanged. Correct the file, then check again.",
  conflict: "Claude Desktop has a different setup for Spectra Sherpa on this computer.",
  not_writable: "Claude's settings file could not be changed. Quit Claude Desktop, then check again.",
  unstable_location: 'Spectra Sherpa is running from a temporary location. Move it to Applications or install it, open it from there, then check again.',
  changed: "Claude Desktop settings changed while Sherpa was working. Sherpa kept the newer settings.",
};

const props = defineProps<{
  projectId: number | null; adapterInstalled: boolean; command: string;
  options: { value: Access; label: string; detail: string }[]; directory: Projects; headers: Record<string, string>;
}>();
const emit = defineEmits<{ (event: 'changed'): void; (event: 'pairing', id: string | null): void }>();

const status = ref<Status | null>(null);
watch(status, value => emit('pairing', value?.state === 'configured' ? value.pairing_id ?? null : null));
const target = ref<number | null>(props.projectId);
const projectName = computed(() => props.directory.find(item => item.id === target.value)?.name ?? `Project ${target.value}`);
const access = ref<Access | null>(null);
const ttl = ref(86400);
type Attribute = { name: string; grouped?: boolean; default: 'open' | 'coded'; current?: 'open' | 'coded' | null };
const attributes = ref<Attribute[]>([]);
const coded = ref<Record<string, boolean>>({});
const attributesReady = ref(false);
const attributeError = ref(false);
let attributeRequest = 0;
let reviewedGrant = 'none';
// Reconfirm visible open exceptions only. Unseen exceptions must expire.
const changes = computed(() => Object.fromEntries(attributes.value.flatMap(item => {
  const kind = coded.value[item.name] ? 'coded' : 'open';
  const changed = kind !== (item.current ?? item.default);
  // Keep the reviewed choice even if the grouping changes before submit.
  return changed || item.grouped || (kind === 'open' && item.default === 'coded') ? [[item.name, kind] as const] : [];
})));
const canSubmit = computed(() => access.value === 'catalog' ||
  (!!access.value && attributesReady.value && Object.keys(changes.value).length <= 256));
const busy = ref(false);
const notice = ref('');
const showReconnect = ref(false);
const refreshFailed = ref(false);
const error = ref('');
const connectedAt = ref(0);
const now = ref(Date.now());
let generation = 0;
let timer: ReturnType<typeof setInterval> | undefined;

const grant = computed(() => status.value?.state === 'configured' && status.value.pairing_id
  ? props.directory.find(item => item.id === target.value)?.connections.find(c =>
    c.pairing_id === status.value?.pairing_id && !c.revoked_at && Date.parse(c.expires_at) > now.value) : undefined);
// A request made before the latest setup does not prove that this setup works.
const showTip = computed(() => !grant.value?.last_success || Date.parse(grant.value.last_success) < connectedAt.value);
const firstRequest = computed(() => grant.value?.project_summaries ? 'list my projects' : 'list available analysis methods');

const installCommand = computed(() =>
  `${/^[\w@%+=:,./-]+$/.test(props.command) ? props.command : `"${props.command.replace(/(["\\$`])/g, '\\$1')}"`} -m pip install "spectra-sherpa[mcp]"`);
const state = computed(() => {
  if (status.value?.state === 'blocked') return { label: 'Needs attention', severity: 'warning' };
  if (!props.adapterInstalled) return { label: 'Adapter missing', severity: 'warning' };
  return grant.value ? { label: 'Access granted', severity: 'success' } : { label: 'No access', severity: 'info' };
});

async function resetConnection() {
  const current = status.value;
  const cleanupOnly = current?.state !== 'blocked';
  const revision = current?.reset_revision;
  if (busy.value || !revision) return;
  const mine = ++generation;
  busy.value = true;
  error.value = notice.value = '';
  try {
    const body: components['schemas']['ResetClaudeDesktop'] = { revision };
    const { data } = await api.post<components['schemas']['DisconnectResult']>(
      '/claude-desktop/reset', body, { headers: props.headers },
    );
    if (mine !== generation) return;
    showReconnect.value = !cleanupOnly;
    if (cleanupOnly) {
      status.value = { ...current, reset_revision: null };
      notice.value = 'Old connections removed. Quit and reopen Claude Desktop.';
    } else {
      status.value = { state: 'not_configured' };
      access.value = null;
      connectedAt.value = 0;
      notice.value = data.credential_removed
        ? 'Connection reset.'
        : 'Connection reset. Sherpa could not remove the inactive connection’s saved key.';
      void loadAttributes(target.value);
    }
    emit('changed');
  } catch (err) {
    if (mine !== generation) return;
    const problem = (err as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    error.value = problem && Object.prototype.hasOwnProperty.call(PROBLEMS, problem)
      ? PROBLEMS[problem as Problem] : 'Could not verify the reset. Check again before retrying.';
    emit('changed');
  } finally {
    if (mine === generation) {
      await check(true);
      busy.value = false;
    }
  }
}

async function check(keepFeedback = false) {
  const mine = ++generation;
  if (!keepFeedback) error.value = notice.value = '';
  try {
    const { data } = await api.get<Status>('/claude-desktop', { headers: props.headers });
    if (mine !== generation) return;
    status.value = data?.state ? data : null;
    refreshFailed.value = false;
  } catch {
    // Nothing is known about Claude's settings. Keep the last status and say so.
    if (mine === generation) refreshFailed.value = true;
  }
}

async function connect() {
  if (!canSubmit.value || busy.value || !access.value || target.value == null) return;
  const projectId = target.value;
  const mine = ++generation;
  const body: components['schemas']['ConnectClaudeDesktop'] = {
    access: access.value, ttl_seconds: ttl.value, confirm_external_provider: true,
    ...(access.value !== 'catalog' && Object.keys(changes.value).length ? { attributes: changes.value } : {}),
  };
  busy.value = true; error.value = notice.value = '';
  try {
    const started = Date.now();
    const { data } = await api.post<Status>(`/projects/${projectId}/claude-desktop`, body, {
      headers: access.value === 'catalog' ? props.headers : { ...props.headers, 'X-Spectra-Grant': reviewedGrant },
    });
    if (mine !== generation) return;
    status.value = data; connectedAt.value = started; access.value = null;
    emit('changed');
    void loadAttributes(projectId);
  } catch (err) {
    if (mine !== generation) return;
    const response = (err as { response?: { status: number; data?: { detail?: string } } }).response;
    const detail = response?.data?.detail;
    if (response?.status === 409 && detail === 'conflict') {
      status.value = { state: 'blocked', problem: 'conflict' };
      await check();
      busy.value = false;
    } else if (response?.status === 409 && detail && detail in PROBLEMS) status.value = { state: 'blocked', problem: detail as Problem };
    else if (response?.status === 409) {
      access.value = null;
      emit('changed');
      void loadAttributes(projectId);
    } else error.value = response?.status === 503
      ? "This computer's protected password storage is unavailable. Unlock it and try again. No access was given."
      : 'Could not confirm the connection. Check Project access before trying again.';
  } finally { if (mine === generation) busy.value = false; }
}

async function loadAttributes(projectId: number | null) {
  const mine = ++attributeRequest;
  attributesReady.value = false; attributeError.value = false;
  attributes.value = []; coded.value = {};
  if (projectId == null) return;
  try {
    const { data, headers } = await api.get<{ attributes: Attribute[] }>(`/projects/${projectId}/inspection-attributes`, { headers: props.headers });
    if (mine !== attributeRequest || target.value !== projectId) return;
    const grantId = headers?.['x-spectra-grant'];
    if (!Array.isArray(data?.attributes) || typeof grantId !== 'string' || !grantId) {
      attributeError.value = true;
      return;
    }
    reviewedGrant = grantId;
    attributes.value = data.attributes;
    coded.value = Object.fromEntries(attributes.value.map(item => [item.name, (item.current ?? item.default) === 'coded']));
    attributesReady.value = true;
  } catch {
    if (mine === attributeRequest) attributeError.value = true;
  }
}

watch(() => grant.value?.client_id, (id, previous) => {
  if (previous === undefined && !attributesReady.value) return;
  if ((id ?? 'none') === reviewedGrant && attributesReady.value) return;
  access.value = null;
  void loadAttributes(target.value);
}, { flush: 'sync' });
watch(() => props.projectId, value => { target.value = value; });
watch(target, value => { generation++; access.value = null; busy.value = false; connectedAt.value = 0; error.value = ''; void check(); void loadAttributes(value); }, { flush: 'sync' });
onMounted(() => {
  void check();
  void loadAttributes(target.value);
  // Claude's first request arrives from outside this page, and Claude may rewrite its settings.
  timer = setInterval(() => {
    now.value = Date.now();
    if (grant.value && showTip.value && !busy.value && document.visibilityState === 'visible') { emit('changed'); void check(true); }
  }, 5000);
});
onUnmounted(() => { generation++; clearInterval(timer); });
</script>

<style scoped>
.panel { display: grid; grid-template-columns: minmax(0, 1fr); row-gap: .75rem; margin: 0; background: var(--surface-card); border: 1px solid var(--surface-border); border-radius: 8px; padding: 1.25rem; min-width: 0; }
.panel-head { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; }
.panel-head h3 { margin: 0; }
.panel-foot { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .75rem; margin-top: 1rem; }
.panel label { display: flex; gap: .5rem .75rem; align-items: center; }
.panel select { min-width: 0; max-width: 100%; }
.panel fieldset { display: grid; gap: .5rem; border: 0; padding: 0; margin: .75rem 0; }
.panel fieldset label { align-items: baseline; }
.panel > * { margin-block: 0; }
.panel > label + details { margin-top: .25rem; }
.panel summary { cursor: pointer; font-weight: 600; }
.panel ol { padding-left: 1.25rem; }
.panel pre { margin: 0; padding: .75rem; overflow-x: auto; background: var(--surface-ground); border-radius: 6px; }
.muted { color: var(--text-color-secondary); font-size: .875rem; }
.attributes { grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr)); }
.attributes legend, .attributes p { grid-column: 1 / -1; }
</style>
