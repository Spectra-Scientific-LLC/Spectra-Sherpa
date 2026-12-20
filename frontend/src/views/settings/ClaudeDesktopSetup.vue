<template>
  <section v-if="status" class="claude-setup" aria-label="Connect Claude Desktop">
    <h4>Claude Desktop</h4>
    <template v-if="status.state === 'blocked'">
      <p role="status">{{ PROBLEMS[status.problem ?? 'unreadable'] }}</p>
      <p>Nothing was shared or changed. Workbench and AI chat keep working without Claude Desktop.</p>
      <Button label="Check again" icon="pi pi-refresh" class="p-button-outlined" type="button" :disabled="busy" @click="check" />
    </template>
    <p v-else-if="!adapterInstalled">Install the adapter shown under Other ways to connect, then restart Spectra Sherpa.</p>
    <p v-else-if="!directory.length">Create a project first. Then you can let Claude read it.</p>
    <template v-else>
      <label>Project
        <select v-model="target" aria-label="Project for Claude" :disabled="busy">
          <option :value="null" disabled>Choose a project</option>
          <option v-for="item in directory" :key="item.id" :value="item.id">{{ item.name }} · Project {{ item.id }}</option>
        </select>
      </label>
      <template v-if="target != null">
      <p v-if="verifiedAt" role="status" class="ready">
        <strong>Connected.</strong> Claude last read {{ projectName }} at {{ new Date(verifiedAt).toLocaleString() }}.
      </p>
      <template v-else-if="grant">
        <p role="status"><strong>One step left.</strong> Quit Claude Desktop completely and open it again. Keep Spectra Sherpa open.</p>
        <p>Then ask Claude: “List the runs in {{ projectName }}.” This page shows Connected after Claude reads the project.</p>
      </template>
      <p v-else>Let Claude read <strong>{{ projectName }}</strong>. Claude cannot run, change or delete anything.</p>
      <details :open="!grant || undefined">
        <summary>{{ grant ? 'Change access to this project' : 'Choose what Claude can read' }}</summary>
        <fieldset :disabled="busy">
          <legend>Claude can read</legend>
          <label v-for="option in options" :key="option.value">
            <input v-model="access" type="radio" name="claude_desktop_access" :value="option.value" />
            <span><strong>{{ option.label }}</strong> {{ option.detail }}</span>
          </label>
        </fieldset>
        <label>Access ends after
          <select v-model="ttl" aria-label="Claude access ends after" :disabled="busy">
            <option :value="3600">1 hour</option>
            <option :value="86400">1 day</option>
            <option :value="604800">7 days</option>
          </select>
        </label>
        <p>
          Claude sends what it reads to Anthropic to answer you. Raw spectra and sample identities are never shared.
          Sherpa adds one entry to Claude's settings and keeps the password in this computer's protected storage.
        </p>
        <Button
          :label="grant ? 'Agree and update access' : 'Agree and connect Claude Desktop'" icon="pi pi-link"
          type="button" :disabled="busy || !access" @click="connect" />
      </details>
      <p>Use Revoke or Disconnect under MCP Connections to stop access at once.</p>
      </template>
    </template>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import Button from 'primevue/button';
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
  conflict: "Claude's settings already have an entry named spectra-sherpa that this Sherpa did not create or that was edited. Sherpa left it unchanged. In Claude Desktop, open Settings, then Developer, then Edit Config. Rename or remove that entry, then check again.",
  not_writable: "Claude's settings file could not be changed. Quit Claude Desktop, then check again.",
  unstable_location: 'Spectra Sherpa is running from a temporary location. Move it to Applications or install it, open it from there, then check again.',
  changed: "Claude's settings changed while Sherpa was adding its entry. Quit Claude Desktop, then check again.",
};

const props = defineProps<{
  projectId: number | null; adapterInstalled: boolean;
  options: { value: Access; label: string; detail: string }[]; directory: Projects; headers: Record<string, string>;
}>();
const emit = defineEmits<{ (event: 'changed'): void }>();

const status = ref<Status | null>(null);
const target = ref<number | null>(props.projectId);
const projectName = computed(() => props.directory.find(item => item.id === target.value)?.name ?? `Project ${target.value}`);
const access = ref<Access | null>(null);
const ttl = ref(86400);
const busy = ref(false);
const error = ref('');
const connectedAt = ref(0);
const now = ref(Date.now());
let generation = 0;
let timer: ReturnType<typeof setInterval> | undefined;

const grant = computed(() => status.value?.state === 'configured'
  ? props.directory.find(item => item.id === target.value)?.connections.find(c =>
    c.pairing_id === status.value?.pairing_id && !c.revoked_at && Date.parse(c.expires_at) > now.value) : undefined);
// A request made before the latest setup does not prove that this setup works.
const verifiedAt = computed(() => grant.value?.last_success && Date.parse(grant.value.last_success) >= connectedAt.value
  ? grant.value.last_success : null);

async function check() {
  const mine = ++generation;
  error.value = '';
  try {
    const { data } = await api.get<Status>('/claude-desktop', { headers: props.headers });
    if (mine === generation) status.value = data?.state ? data : null;
  } catch {
    if (mine === generation) status.value = null;
  }
}

async function connect() {
  if (busy.value || !access.value || target.value == null) return;
  const projectId = target.value;
  const mine = ++generation;
  const body: components['schemas']['ConnectClaudeDesktop'] = {
    access: access.value, ttl_seconds: ttl.value, confirm_external_provider: true,
  };
  busy.value = true; error.value = '';
  try {
    const started = Date.now();
    const { data } = await api.post<Status>(`/projects/${projectId}/claude-desktop`, body, { headers: props.headers });
    if (mine !== generation) return;
    status.value = data; connectedAt.value = started; access.value = null;
    emit('changed');
  } catch (err) {
    if (mine !== generation) return;
    const response = (err as { response?: { status: number; data?: { detail?: string } } }).response;
    const detail = response?.data?.detail;
    if (response?.status === 409 && detail && detail in PROBLEMS) status.value = { state: 'blocked', problem: detail as Problem };
    else error.value = response?.status === 503
      ? "This computer's protected password storage is unavailable. Unlock it and try again. No access was given."
      : 'Could not confirm the connection. Check MCP Connections before trying again.';
  } finally { if (mine === generation) busy.value = false; }
}

watch(() => props.projectId, value => { target.value = value; });
watch(target, () => { generation++; access.value = null; busy.value = false; connectedAt.value = 0; error.value = ''; void check(); });
onMounted(() => {
  void check();
  // Claude's first request arrives from outside this page, and Claude may rewrite its settings.
  timer = setInterval(() => {
    now.value = Date.now();
    if (grant.value && !verifiedAt.value && !busy.value && document.visibilityState === 'visible') { emit('changed'); void check(); }
  }, 5000);
});
onUnmounted(() => { generation++; clearInterval(timer); });
</script>

<style scoped>
.claude-setup { margin-bottom: 1rem; padding: 1rem 1.25rem; border: 1px solid var(--surface-border); border-radius: 10px; background: var(--surface-card); }
.claude-setup h4 { margin-top: 0; }
.claude-setup fieldset { border: 0; padding: 0; margin: .5rem 0; }
.claude-setup fieldset label { display: flex; gap: .5rem; align-items: baseline; margin: .35rem 0; }
</style>
