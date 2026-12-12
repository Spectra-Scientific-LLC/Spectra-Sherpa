<template>
  <span class="mcp-readiness" role="status" :title="detail" :aria-label="'External MCP: ' + detail">
    <slot :color="color" />
    External MCP · {{ detail }}
  </span>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue';
import api from '@/api/client';
import type { components } from '@/types/api/v1';

type Schemas = components['schemas'];
const props = defineProps<{ projectId: number | null; sessionRevision: number; online: boolean }>();
const detail = ref('Checking');
const color = ref('gray');
function show(state: string, text: string) { color.value = state; detail.value = text; }

watch(() => [props.projectId, props.sessionRevision, props.online], (_, __, cleanup) => {
  const project = props.projectId;
  if (!props.online) { show('red', 'Sherpa is offline'); return; }
  if (!project) { show('gray', 'Select a project'); return; }
  const controller = new AbortController();
  const options = { signal: controller.signal, headers: { 'X-Spectra-Workbench': 'inspection' } };
  let sequence = 0;
  async function refresh() {
    const revision = ++sequence;
    try {
      const { data: prefs } = await api.get<Schemas['UserEgressDefaults'] | null>('/egress/defaults', options);
      if (controller.signal.aborted || revision !== sequence) return;
      if (prefs && (!prefs.allow_llm_chat || !prefs.allow_external_mcp)) { show('gray', 'Access off'); return; }
      const [setup, grants, history] = await Promise.all([
        api.get<Schemas['InspectionSetup']>('/inspection-setup', options),
        api.get<Schemas['InspectionClientInfo'][]>(`/projects/${project}/inspection-clients`, options),
        api.get<Schemas['InspectionCallInfo'][]>(`/projects/${project}/inspection-calls`, options),
      ]);
      if (controller.signal.aborted || revision !== sequence) return;
      if (!setup.data.adapter_installed) { show('yellow', 'Adapter required'); return; }
      const active = grants.data.filter(g => !g.revoked_at && Date.parse(g.expires_at) > Date.now());
      if (!active.length) { show('yellow', 'Set up a project connection'); return; }
      const last = history.data.find(call => active.some(g => g.client_id === call.client_id));
      if (!last || (setup.data.started_at && Date.parse(last.created_at) < Date.parse(setup.data.started_at))) { show('blue', 'Ready for first request'); return; }
      const time = new Date(last.created_at).toLocaleString();
      show(last.outcome === 'success' ? 'green' : 'yellow', `Last request: ${last.outcome} · ${time}`);
    } catch {
      if (!controller.signal.aborted && revision === sequence) show('gray', 'Status unavailable');
    }
  }
  show('gray', 'Checking');
  void refresh();
  const timer = window.setInterval(refresh, 15000);
  window.addEventListener('egress-defaults-changed', refresh);
  cleanup(() => {
    controller.abort();
    window.clearInterval(timer);
    window.removeEventListener('egress-defaults-changed', refresh);
  });
}, { immediate: true });
</script>

<style scoped>
.mcp-readiness { display: flex; align-items: center; gap: .5rem; font-size: .85rem; }
</style>
