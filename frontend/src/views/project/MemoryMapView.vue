<template>
  <section class="memory-map-content">
    <WorkspacePageHeader title="Memory map">
      <template #secondary>
        <Button icon="pi pi-arrow-left" label="Back to Project" class="p-button-outlined" @click="goBack" />
      </template>
    </WorkspacePageHeader>
    <div v-if="projectSnapshot" class="memory-groups project-memory" aria-label="Project evidence">
      <section class="tab-group">
        <h2>Data</h2>
        <ul v-if="projectSnapshot.experiments?.length">
          <li v-for="item in projectSnapshot.experiments" :key="item.id">
            <RouterLink :to="{ path: '/data', query: { project: projectSnapshot.id, experiment: item.id, section: 'my-dataset' } }">{{ item.name }}</RouterLink>
          </li>
        </ul>
        <p v-else>No datasets</p>
      </section>
      <section class="tab-group">
        <h2>Workflows</h2>
        <ul v-if="projectSnapshot.workflows?.length">
          <li v-for="item in projectSnapshot.workflows" :key="item.id">
            <RouterLink :to="{ path: '/workflow', query: { project_id: projectSnapshot.id, workflow_id: item.id } }">{{ item.name }}</RouterLink>
          </li>
        </ul>
        <p v-else>No workflows</p>
      </section>
      <section class="tab-group">
        <h2>Runs</h2>
        <RouterLink :to="{ path: '/runs', query: { project: projectSnapshot.id, section: 'run_history' } }">Open History</RouterLink>
      </section>
      <section class="tab-group">
        <h2>Models</h2>
        <ul v-if="projectSnapshot.models?.length">
          <li v-for="item in projectSnapshot.models" :key="item.artifact_uid">
            <RouterLink :to="{ path: '/runs', query: { project: projectSnapshot.id, section: 'models', artifact: item.artifact_uid } }">
              {{ item.display_name || item.name }}
            </RouterLink>
          </li>
        </ul>
        <p v-else>No saved models</p>
      </section>
      <section class="tab-group">
        <h2>Reports</h2>
        <RouterLink :to="{ path: '/report', query: { project: projectSnapshot.id } }">Open draft</RouterLink>
      </section>
    </div>

    <div v-if="!projectId" class="empty-state">
      <i class="pi pi-folder-open"></i>
      <h3>No active project</h3>
      <p>Open a project to see its memory map.</p>
    </div>

    <div v-else-if="loading && !graph" class="loading-state">
      <ProgressSpinner style="width: 40px; height: 40px" />
      <span>Loading memory graph...</span>
    </div>

    <div v-else-if="isLocalUnavailable" class="empty-state">
      <i class="pi pi-sitemap"></i>
      <h3>Memory Map unavailable</h3>
      <p>Memory Map is not available in this deployment. Project chat remains available.</p>
    </div>

    <div v-else-if="error" class="error-banner">
      <i class="pi pi-exclamation-triangle"></i>
      <span>{{ error }}</span>
      <Button label="Retry" :loading="loading" @click="() => reload()" />
    </div>

    <div v-else-if="graph && graph.nodes.length === 0" class="empty-state">
      <i class="pi pi-comments"></i>
      <h3>No memory yet</h3>
      <p>Start an Advisor conversation to add memory.</p>
    </div>

    <template v-else-if="graph">
      <!-- Summary chips -->
      <div class="map-summary">
        <span class="map-chip">
          <i class="pi pi-folder"></i>
          {{ graph.nodes.length }} scope{{ graph.nodes.length === 1 ? '' : 's' }}
        </span>
        <span class="map-chip">
          <i class="pi pi-comments"></i>
          {{ totalTopics }} topic{{ totalTopics === 1 ? '' : 's' }}
        </span>
        <span class="map-chip">
          <i class="pi pi-bookmark"></i>
          {{ totalFacts }} fact{{ totalFacts === 1 ? '' : 's' }}
        </span>
        <span class="map-chip">
          <i class="pi pi-link"></i>
          {{ graph.edges.length }} edge{{ graph.edges.length === 1 ? '' : 's' }}
        </span>
      </div>

      <div class="memory-groups">
      <section
        v-for="group in groupedByTab"
        :key="group.tab"
        class="tab-group"
      >
        <h2 class="tab-group-title">{{ tabLabel(group.tab) }}</h2>
        <div class="node-grid">
          <div
            v-for="node in group.nodes"
            :key="node.id"
            class="node-card"
            :class="{ 'has-stale': node.badges.stale_descendant_count > 0 }"
          >
            <div class="node-card-header">
              <span class="node-title">{{ node.title || formatSubscope(node.subscope_key) }}</span>
              <details class="node-subscope"><summary>Details</summary>{{ node.subscope_key }}</details>
            </div>
            <div class="node-badges">
              <span class="node-badge" :title="`${node.badges.topic_count} topic${node.badges.topic_count === 1 ? '' : 's'}`">
                <i class="pi pi-comments"></i> {{ node.badges.topic_count }}
              </span>
              <span class="node-badge" :title="`${node.badges.fact_count} fact${node.badges.fact_count === 1 ? '' : 's'}`">
                <i class="pi pi-bookmark"></i> {{ node.badges.fact_count }}
              </span>
              <span
                v-if="node.badges.last_compaction_at"
                class="node-badge node-badge-muted"
                :title="`Last compaction: ${formatTimestamp(node.badges.last_compaction_at)}`"
              >
                <i class="pi pi-clock"></i> <RelativeTime :value="node.badges.last_compaction_at" />
              </span>
              <span
                v-if="node.badges.stale_descendant_count > 0"
                class="node-badge node-badge-warn"
                :title="`${node.badges.stale_descendant_count} descendant scope${node.badges.stale_descendant_count === 1 ? '' : 's'} pending refresh`"
              >
                <i class="pi pi-exclamation-circle"></i> {{ node.badges.stale_descendant_count }} stale
              </span>
            </div>
            <div v-if="incomingEdgesByTarget[node.id]?.length" class="node-edges">
              <span class="edges-label">Influenced by:</span>
              <span
                v-for="edge in incomingEdgesByTarget[node.id]"
                :key="edge.id"
                class="edge-chip"
              >
                {{ nodeLabelById(edge.source_node_id) }}
                <span class="edge-weight">{{ edge.edge_type === "derived_from" ? "Source" : `w${edge.weight.toFixed(1)}` }}</span>
              </span>
            </div>
          </div>
        </div>
      </section>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import RelativeTime from "@/components/RelativeTime.vue";
import { formatTimestamp } from "@/utils/format";
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import Button from "primevue/button";
import ProgressSpinner from "primevue/progressspinner";

import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import { useAppConfig } from "@/composables/useAppConfig";
import {
  getAdvisorMemoryAdapter,
  type MemoryMapData,
  type MemoryMapNode,
} from "@/lib/advisorMemoryAdapter";
import { useProjectStore } from "@/stores/project";
import { getErrorMessage } from "@/utils/errors";

const router = useRouter();
const projectStore = useProjectStore();
const { appMode } = useAppConfig();

const isServerBacked = computed(() => appMode.value !== "local");
const projectId = computed(() => projectStore.currentProjectId);
const projectSnapshot = computed(() => {
  const project = projectStore.currentProject;
  return project?.id === projectId.value ? project : null;
});

const graph = ref<MemoryMapData | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);
const isLocalUnavailable = ref(false);

// Tab display labels.  Order mirrors TAB_INHERITANCE_ORDER on the server.
// Server-side key `experiments` is preserved (backend contract); the
// user-visible label maps to the current "Runs" tab.
const TAB_DISPLAY: Record<string, string> = {
  project: "Project",
  data: "Data",
  experiments: "Runs (legacy)",
  models: "Runs",
  optimization: "Optimize",
  workflow: "Workflow",
  deploy: "Deploy",
  report: "Report",
};
const TAB_ORDER = ["project", "data", "workflow", "models", "experiments", "optimization", "deploy", "report"];

const groupedByTab = computed(() => {
  if (!graph.value) return [];
  const buckets = new Map<string, MemoryMapNode[]>();
  for (const node of graph.value.nodes) {
    const bucket = buckets.get(node.tab_key) ?? [];
    bucket.push(node);
    buckets.set(node.tab_key, bucket);
  }
  const order = [...TAB_ORDER, ...[...buckets.keys()].filter(tab => !TAB_ORDER.includes(tab)).sort()];
  return order.filter((tab) => buckets.has(tab)).map((tab) => ({
    tab,
    nodes: buckets.get(tab)!.sort((a, b) => a.subscope_key.localeCompare(b.subscope_key)),
  }));
});

const totalTopics = computed(() =>
  (graph.value?.nodes ?? []).reduce((sum, n) => sum + n.badges.topic_count, 0),
);
const totalFacts = computed(() =>
  (graph.value?.nodes ?? []).reduce((sum, n) => sum + n.badges.fact_count, 0),
);

const incomingEdgesByTarget = computed(() => {
  const map: Record<number, MemoryMapData["edges"]> = {};
  for (const edge of graph.value?.edges ?? []) {
    const list = map[edge.target_node_id] ?? [];
    list.push(edge);
    map[edge.target_node_id] = list;
  }
  // Sort within each bucket by weight descending so the most relevant
  // ancestor surfaces first.
  for (const list of Object.values(map)) list.sort((a, b) => b.weight - a.weight);
  return map;
});

function nodeLabelById(nodeId: number): string {
  const node = graph.value?.nodes.find((n) => n.id === nodeId);
  if (!node) return `#${nodeId}`;
  const tab = TAB_DISPLAY[node.tab_key] ?? node.tab_key;
  return `${tab} · ${node.title || formatSubscope(node.subscope_key)}`;
}

function tabLabel(tab: string): string {
  return TAB_DISPLAY[tab] ?? tab;
}

function formatSubscope(key: string): string {
  if (key.startsWith("sheet:")) return `Sheet ${key.slice(6)}`;
  if (key.startsWith("trial:")) return "Trial";
  return key.charAt(0).toUpperCase() + key.slice(1);
}

let requestSequence = 0;
async function reload(projectIdOverride: number | null = null): Promise<void> {
  const id = projectIdOverride ?? projectId.value;
  const request = ++requestSequence;
  graph.value = null;
  if (id === null) { loading.value = false; return; }
  loading.value = true;
  error.value = null;
  isLocalUnavailable.value = false;
  try {
    const adapter = getAdvisorMemoryAdapter(isServerBacked.value);
    const data = await adapter.getMemoryMap(id);
    if (request !== requestSequence || id !== projectId.value) return;
    graph.value = data;
    if (data === null) {
      // Local mode — Memory Map is unavailable.  This is an expected
      // deployment boundary, not a failed request.
      isLocalUnavailable.value = true;
    }
  } catch (err) {
    if (request !== requestSequence || id !== projectId.value) return;
    error.value = getErrorMessage(err, "Failed to load memory map");
  } finally {
    if (request === requestSequence) loading.value = false;
  }
}

function goBack(): void {
  router.push("/project");
}

let initialized = false;
let disposed = false;
watch(projectId, () => { if (initialized) void reload(); }, { flush: "sync" });
onBeforeUnmount(() => { disposed = true; ++requestSequence; });
onMounted(() => {
  void (async () => {
    const project = await projectStore.ensureProjectForBrowserTab();
    if (disposed) return;
    initialized = true;
    await reload(projectStore.currentProjectId ?? project?.id ?? null);
  })();
});
</script>

<style scoped>
.memory-map-content {
  padding: 24px;
  max-width: 1400px;
  margin: 0 auto;
}


.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.empty-state,
.loading-state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: flex-start;
  padding: 64px 16px;
  text-align: left;
  color: var(--text-color-secondary, var(--ss-text-muted));
}

.empty-state i,
.loading-state i {
  font-size: 2.5rem;
  margin-bottom: 12px;
  color: var(--text-color-secondary, var(--ss-text-muted));
}

.empty-state h3 {
  margin: 0 0 8px;
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: var(--red-50, var(--ss-danger-surface));
  border: 1px solid var(--red-200, var(--ss-danger-surface));
  color: var(--red-900, var(--ss-danger));
  border-radius: 6px;
  margin-bottom: 16px;
}

.map-summary {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 24px;
}

.map-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: var(--surface-100, var(--ss-surface-subtle));
  border: 1px solid var(--surface-200, var(--ss-border));
  border-radius: 16px;
  font-size: 0.85rem;
  color: var(--text-color, var(--ss-text-strong));
}

.tab-group {
  min-width: 0;
  padding: 1rem;
  background: var(--surface-card);
  border: 1px solid var(--surface-border);
  border-radius: .65rem;
}

.memory-groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 21rem), 1fr)); gap: 1rem; }
.project-memory { margin-block: 1rem; }
.project-memory h2 { margin: 0 0 .65rem; font-size: 1rem; }
.project-memory ul { margin: 0; padding-left: 1rem; }
.project-memory a { overflow-wrap: anywhere; }

.tab-group-title {
  margin: 0 0 12px;
  font-size: 1.1rem;
  font-weight: 600;
  color: var(--primary-color, var(--ss-action));
  border-left: 3px solid var(--primary-color, var(--ss-action));
  padding-left: 10px;
}

.node-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}

.node-card {
  padding: 14px;
  background: var(--surface-0, var(--ss-surface));
  border: 1px solid var(--surface-border, var(--ss-border));
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.node-card.has-stale {
  border-color: var(--orange-300, var(--ss-warning-border));
}

.node-card-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}

.node-title {
  font-weight: 600;
  color: var(--text-color, var(--ss-text-strong));
}

.node-subscope {
  font-family: var(--font-family-mono, ui-monospace, monospace);
  font-size: 0.75rem;
  color: var(--text-color-secondary, var(--ss-text-muted));
}

.node-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.node-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  background: var(--surface-100, var(--ss-surface-subtle));
  border-radius: 10px;
  font-size: 0.75rem;
  color: var(--text-color, var(--ss-action-text));
}

.node-badge-muted {
  color: var(--text-color-secondary, var(--ss-text-muted));
}

.node-badge-warn {
  background: var(--orange-100, var(--ss-warning-surface));
  color: var(--orange-900, var(--ss-warning));
}

.node-edges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px dashed var(--surface-200, var(--ss-border));
  font-size: 0.78rem;
  color: var(--text-color-secondary, var(--ss-text-muted));
}

.edges-label {
  font-weight: 500;
}

.edge-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 8px;
  background: var(--blue-50, var(--ss-action-tint));
  border: 1px solid var(--blue-200, var(--ss-action-tint));
  border-radius: 10px;
  color: var(--blue-900, var(--ss-action));
}

.edge-weight {
  font-size: 0.7rem;
  color: var(--blue-700, var(--ss-action));
  opacity: 0.75;
}
</style>
