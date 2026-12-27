<template>
  <div class="workflow-toolbar" :class="{ collapsed: isCollapsed }">
    <div class="toolbar-header">
      <h3 v-if="!isCollapsed">{{ viewMode === 'add' ? 'Add Nodes' : 'Node Catalog' }}</h3>
      <button
        type="button"
        class="collapse-toggle"
        :aria-label="isNarrow ? 'Nodes' : isCollapsed ? 'Expand toolbar' : 'Collapse toolbar'"
        :aria-expanded="!isCollapsed"
        :title="isCollapsed ? 'Expand' : 'Collapse'"
        data-testid="toolbar-collapse-toggle"
        @click="toggleCollapsed"
      >
        <span v-if="isNarrow && isCollapsed">Nodes</span>
        <i class="pi" :class="collapseIcon" aria-hidden="true"></i>
      </button>
    </div>

    <div v-if="!isCollapsed" class="toolbar-mode-tabs" aria-label="Node toolbar mode">
      <button
        type="button"
        :class="{ active: viewMode === 'add' }"
        data-testid="toolbar-mode-add"
        @click="setViewMode('add')"
      >
        Add
      </button>
      <button
        type="button"
        :class="{ active: viewMode === 'catalog' }"
        data-testid="toolbar-mode-catalog"
        @click="setViewMode('catalog')"
      >
        Catalog
      </button>
    </div>

    <div v-if="!isCollapsed && viewMode === 'add'" class="toolbar-content">
      <!-- Search category - always first, auto-focused on mount -->
      <div class="section section-search" data-testid="section-search">
        <div class="search-box">
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            class="search-input"
            placeholder="Search nodes…"
            aria-label="Search nodes"
            data-testid="toolbar-search-input"
          />
          <button
            v-if="searchQuery"
            type="button"
            class="search-clear"
            aria-label="Clear search"
            data-testid="toolbar-search-clear"
            @click="searchQuery = ''"
          >
            <i class="pi pi-times"></i>
          </button>
        </div>
        <div
          v-if="searchQuery.trim()"
          class="section-nodes expanded search-results"
          data-testid="toolbar-search-results"
        >
          <template v-if="searchResults.length > 0">
            <div
              v-for="hit in searchResults"
              :key="hit.type"
              class="node-button"
              :class="hit.config.colorClass"
              :data-testid="`node-button-${hit.type}`"
              @click="addNode(hit.type)"
              @mouseenter="onNodeHover($event, hit.config)"
              @mouseleave="onNodeLeave"
            >
              <span class="node-icon">{{ hit.config.icon }}</span>
              <span class="node-label">{{ hit.config.label }}</span>
            </div>
          </template>
          <div v-else class="search-empty" data-testid="toolbar-search-empty">
            No nodes match "{{ searchQuery }}"
          </div>
        </div>
      </div>

      <!-- Categories rendered via v-for -->
      <div
        v-for="category in allCategories"
        :key="category.key"
        class="section"
        :data-testid="`section-${category.key}`"
      >
        <div
          class="section-header"
          :class="{ active: isOpen(category.key) }"
          :data-testid="`section-header-${category.key}`"
          @click="toggleSection(category.key)"
        >
          <span>{{ category.label }}</span>
          <i class="pi pi-chevron-right" :class="{ rotated: isOpen(category.key) }"></i>
        </div>
        <div
          class="section-nodes"
          :class="{ expanded: isOpen(category.key) }"
          :data-testid="`section-nodes-${category.key}`"
        >
          <div
            v-for="(config, type) in category.nodes"
            :key="type"
            class="node-button"
            :class="config.colorClass"
            :data-testid="`node-button-${type}`"
            @click="addNode(String(type))"
            @mouseenter="onNodeHover($event, config)"
            @mouseleave="onNodeLeave"
          >
            <span class="node-icon">{{ config.icon }}</span>
            <span class="node-label">{{ config.label }}</span>
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="!isCollapsed" class="toolbar-content catalog-shell">
      <NodeCatalogPanel
        :nodes="catalogNodes"
        :addable-node-types="addableNodeTypes"
        @add-node="addNode"
      />
    </div>

    <MethodHelp v-if="!isCollapsed" topic="workflow" label="Build a workflow" />

    <!--
      Floating hover tooltip. Uses position: fixed (via inline style) so it
      escapes the scrollable toolbar and can overlay the main workflow canvas.
      Expert users ignore it and search by name; new users hover to read the
      full description without truncation.
    -->
    <div
      v-if="hoveredNode"
      class="node-tooltip"
      data-testid="node-hover-tooltip"
      :style="{ left: `${hoveredNode.x}px`, top: `${hoveredNode.y}px` }"
      role="tooltip"
    >
      <div class="node-tooltip-title">{{ hoveredNode.label }}</div>
      <div v-if="hoveredNode.description" class="node-tooltip-body">
        {{ hoveredNode.description }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nodeIcon as sharedNodeIcon } from "@/utils/nodeIcons";
import MethodHelp from "@/components/MethodHelp.vue";
import { ref, computed, onMounted, nextTick, watch } from 'vue';
import { useViewport } from "@/composables/useViewport";
import { useWorkflowStore } from '@/stores/workflow';
import {
  NODE_CATEGORY_LABELS,
  NODE_CATEGORY_ORDER,
  libraryCategory,
  nodeCategoryLabel,
} from '@/utils/nodeCatalogTaxonomy';
import { getNodeVisualColorClass } from '@/utils/nodeVisuals';
import type { NodeTypeMetadata } from '@/types';
import NodeCatalogPanel from './NodeCatalogPanel.vue';

interface NodeConfig {
  label: string;
  icon: string;
  colorClass: string;
  description: string;
}

interface CategoryGroup {
  key: string;
  label: string;
  nodes: Record<string, NodeConfig>;
}

interface SearchHit {
  type: string;
  config: NodeConfig;
  score: number;
}

const emit = defineEmits<{
  (e: 'add-node', nodeType: string): void;
  (e: 'toggle-collapsed', collapsed: boolean): void;
  (e: 'view-mode', mode: 'add' | 'catalog'): void;
}>();

const workflowStore = useWorkflowStore();

const COLLAPSED_STORAGE_KEY = 'workflow-toolbar-collapsed';

// Multi-open categories: a Set of category keys that are currently expanded.
const openSections = ref<Set<string>>(new Set());

// Live search query - filters nodes across all categories as the user types.
const searchQuery = ref<string>('');

const { isNarrow } = useViewport();
const desktopCollapsed = ref(false);
const narrowCollapsed = ref(true);
const isCollapsed = computed(() => isNarrow.value ? narrowCollapsed.value : desktopCollapsed.value);
const collapseIcon = computed(() => isNarrow.value
  ? (isCollapsed.value ? 'pi-chevron-down' : 'pi-chevron-up')
  : (isCollapsed.value ? 'pi-chevron-right' : 'pi-chevron-left'));
watch(isCollapsed, (collapsed) => emit('toggle-collapsed', collapsed));

const searchInputRef = ref<HTMLInputElement | null>(null);
const viewMode = ref<'add' | 'catalog'>('add');

// Floating hover tooltip state: the currently hovered node and the screen
// coordinates at which to render the tooltip. Cleared on mouseleave.
interface HoverTooltipState {
  label: string;
  description: string;
  x: number;
  y: number;
}
const hoveredNode = ref<HoverTooltipState | null>(null);

// Horizontal gap (px) between the hovered button and the tooltip.
const TOOLTIP_GAP_PX = 12;
// Max tooltip width (must match the CSS rule below) — used for edge-clamping.
const TOOLTIP_MAX_WIDTH_PX = 320;

// Restore persisted collapsed state before mount so the initial render matches.
try {
  const stored = typeof localStorage !== 'undefined' ? localStorage.getItem(COLLAPSED_STORAGE_KEY) : null;
  if (stored === '1') {
    desktopCollapsed.value = true;
  }
} catch {
  // localStorage may be unavailable (private mode, tests) — fall back to expanded.
}

onMounted(async () => {
  if (workflowStore.nodeLibrary.size === 0) {
    await workflowStore.fetchNodeLibrary();
  }
  // Auto-focus the search input when the toolbar mounts expanded.
  if (!isCollapsed.value) {
    await nextTick();
    searchInputRef.value?.focus();
  }
  // Broadcast the initial state so the parent layout can size the grid column.
  emit('toggle-collapsed', isCollapsed.value);
});

// Icon mappings by canonical node_type
const NODE_ICONS: Record<string, string> = {
  // Data
  'data.file_load': '📂',
  'data.load_group': '🗂️',
  'data.nist_library': '📚',
  'data.filter_samples': '🔎',
  'data.train_test_split': '✂️',
  'data.attach_target': '🎯',
  // Synthesis
  'data.synthetic_curve': '📈',
  'synthesis.species': '🧬',
  'synthesis.blend': '🔀',
  'synthesis.merge': '📚',
  // Preprocessing
  'preprocess.smooth': '〰️',
  'preprocess.derivative': '∂',
  'preprocess.normalize': '⚖️',
  'preprocess.scale': '📏',
  'baseline.penalized_ls': '📉',
  'baseline.rubberband': '📉',
  'preprocess.cosmic_ray': '✨',
  'preprocess.clip_range': '✂️',
  'preprocess.clip_floor': '⬆️',
  'preprocess.wavenumber_align': '⚙️',
  'preprocess.osc': '⊥',
  'preprocess.emsc': '📐',
  'transfer.pds': '🔄',
  'transfer.sst': '🔀',
  'transfer.sws': '📐',
  'transfer.ds': '🔁',
  'transfer.apply_fitted': '🧰',
  'time_series.moving_window': '🕒',
  'time_series.trend_removal': '📉',
  // Exploratory
  'model.pca': '🔀',
  'model.pca_transform': '⚙️',
  'model.mcr_als': '🧩',
  'model.simplisma': '🔎',
  'model.efa': '🔬',
  'model.nmf': '📊',
  'model.ica': '⚡',
  'analysis.peak_finding': '⛰️',
  // Regression
  'model.fitted_pls': '📈',
  'model.apply_fitted_pls': '🎯',
  'model.pcr': '🧮',
  'model.svr': '🧲',
  'model.linear_regression': '📉',
  'model.load_apply': '📦',
  'analysis.compare_library': '📚',
  // Clustering
  'model.kmeans': '🧭',
  'model.dbscan': '🫧',
  'model.hca': '🌳',
  // Validation
  'diagnostics.cross_validation': '🔄',
  'diagnostics.outliers': '🚨',
  'stats.summary': '📊',
  // Classification
  'classification.plsda': '🎯',
  'classification.knn': '👥',
  'classification.simca': '🎲',
  'classification.apply_knn': '🔮',
  'classification.apply_plsda': '🔮',
  'classification.apply_simca': '🔮',
  // Output
  'output.plot': '📈',
  'output.contour': '🗺️',
  'output.data_table': '📋',
  'output.export': '💾',
  // Selection & Design
  'selection.variable_select': '🔬',
  'selection.ipls': '📊',
  'selection.cars': '🏎️',
  'selection.spa': '📐',
  'selection.mcuve': '🧹',
  'selection.stability': '🔒',
  'selection.nested_cv': '🔄',
  'selection.audit': '📋',
  'selection.compare': '⚖️',
  // Deploy
  'deploy.input': '📥',
  'deploy.output': '📤',
};

/**
 * Normalize whitespace on a node description and return the full text.
 * The floating tooltip is the only consumer now, so long, detailed
 * descriptions render completely — users move their cursor down the
 * category list to read each one in turn.
 */
const summarizePurpose = (description: string): string => {
  return description.replace(/\s+/g, ' ').trim();
};

// Convert backend metadata to NodeConfig
const metadataToConfig = (metadata: NodeTypeMetadata): NodeConfig => {
  return {
    label: metadata.label,
    icon: NODE_ICONS[metadata.node_type] || sharedNodeIcon(metadata.node_type, metadata.category),
    colorClass: getNodeVisualColorClass(metadata.node_type, metadata),
    description: summarizePurpose(metadata.description),
  };
};

// Built-in category keys handled by the canonical template sections
const BUILTIN_CATEGORIES = new Set(NODE_CATEGORY_ORDER);

const HIDDEN_PALETTE_NODE_TYPES = new Set([
  'data.file_load',
  'data.load_group',
  'data.nist_library',
]);

const catalogNodes = computed<NodeTypeMetadata[]>(() =>
  [...workflowStore.nodeLibrary.values()].map((metadata) => ({ ...metadata, category: libraryCategory(metadata) })),
);
const addableNodeTypes = computed<string[]>(() =>
  catalogNodes.value
    .map((metadata) => metadata.node_type)
    .filter((nodeType) => !HIDDEN_PALETTE_NODE_TYPES.has(nodeType)),
);

// Dynamically group nodes by category from backend
const nodesByCategory = computed(() => {
  const groups: Record<string, Record<string, NodeConfig>> = {};

  for (const category of BUILTIN_CATEGORIES) {
    groups[category] = {};
  }

  workflowStore.nodeLibrary.forEach((metadata) => {
    if (HIDDEN_PALETTE_NODE_TYPES.has(metadata.node_type)) {
      return;
    }
    const category = libraryCategory(metadata);
    if (!groups[category]) {
      groups[category] = {};
    }
    groups[category][metadata.node_type] = metadataToConfig(metadata);
  });

  return groups;
});

// Extra categories from backend that aren't covered by the built-in list.
const extraCategories = computed<CategoryGroup[]>(() => {
  const extras: CategoryGroup[] = [];
  for (const [category, nodes] of Object.entries(nodesByCategory.value)) {
    if (!BUILTIN_CATEGORIES.has(category) && Object.keys(nodes).length > 0) {
      const label = nodeCategoryLabel(category);
      extras.push({ key: category, label, nodes });
    }
  }
  return extras;
});

// Full ordered list of categories shown in the toolbar (built-in first, extras last).
const allCategories = computed<CategoryGroup[]>(() => {
  const builtin: CategoryGroup[] = NODE_CATEGORY_ORDER.map((key) => ({
    key,
    label: NODE_CATEGORY_LABELS[key],
    nodes: nodesByCategory.value[key] || {},
  }));
  return [...builtin, ...extraCategories.value];
});

/**
 * Case-insensitive fuzzy search across node labels and node_type identifiers.
 * Returns a ranked list of at most 20 hits. Ranking preference:
 *   1) label starts with query     (score 0)
 *   2) label contains query        (score 10)
 *   3) node_type contains query    (score 20)
 * Ties broken by label length, then alphabetically.
 */
const searchResults = computed<SearchHit[]>(() => {
  const q = searchQuery.value.trim().toLowerCase();
  if (!q) return [];

  const hits: SearchHit[] = [];
  const seen = new Set<string>();

  for (const category of allCategories.value) {
    for (const [type, config] of Object.entries(category.nodes)) {
      if (seen.has(type)) continue;
      const label = config.label.toLowerCase();
      const typeLower = type.toLowerCase();

      let score: number | null = null;
      if (label.startsWith(q)) {
        score = 0;
      } else if (label.includes(q)) {
        score = 10;
      } else if (typeLower.includes(q)) {
        score = 20;
      }

      if (score !== null) {
        seen.add(type);
        hits.push({ type, config, score: score + config.label.length });
      }
    }
  }

  hits.sort((a, b) => a.score - b.score || a.config.label.localeCompare(b.config.label));
  return hits.slice(0, 20);
});

const isOpen = (key: string): boolean => openSections.value.has(key);

const toggleSection = (section: string) => {
  // Use a fresh Set so reactivity triggers (Vue doesn't deep-track Set mutations).
  const next = new Set(openSections.value);
  if (next.has(section)) {
    next.delete(section);
  } else {
    next.add(section);
  }
  openSections.value = next;
};

const addNode = (nodeType: string) => {
  emit('add-node', nodeType);
  // Clear search after a successful add so the panel returns to category view.
  searchQuery.value = '';
  // Dismiss any floating tooltip that was showing for this button.
  hoveredNode.value = null;
};

const setViewMode = async (mode: 'add' | 'catalog') => {
  viewMode.value = mode;
  hoveredNode.value = null;
  emit('view-mode', mode);
  if (mode === 'add') {
    await nextTick();
    searchInputRef.value?.focus();
  }
};

/**
 * Show the floating tooltip anchored to the right edge of the hovered button.
 * If the button's right edge plus tooltip width overflows the viewport, the
 * tooltip flips to the left side of the button instead.
 */
const onNodeHover = (event: MouseEvent, config: NodeConfig) => {
  const target = event.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  const viewportWidth = typeof window !== 'undefined' ? window.innerWidth : 1024;

  let x = rect.right + TOOLTIP_GAP_PX;
  if (x + TOOLTIP_MAX_WIDTH_PX > viewportWidth) {
    // Not enough room on the right — anchor to the left of the button.
    x = Math.max(8, rect.left - TOOLTIP_MAX_WIDTH_PX - TOOLTIP_GAP_PX);
  }

  hoveredNode.value = {
    label: config.label,
    description: config.description,
    x,
    y: rect.top,
  };
};

const onNodeLeave = () => {
  hoveredNode.value = null;
};

const toggleCollapsed = async () => {
  if (isNarrow.value) {
    narrowCollapsed.value = !narrowCollapsed.value;
  } else {
    desktopCollapsed.value = !desktopCollapsed.value;
    try {
      localStorage.setItem(COLLAPSED_STORAGE_KEY, desktopCollapsed.value ? '1' : '0');
    } catch {
      // Keep the in-memory preference if localStorage is unavailable.
    }
  }
  if (!isCollapsed.value) {
    await nextTick();
    searchInputRef.value?.focus();
  }
};

defineExpose({ summarizePurpose });
</script>

<style scoped>
.workflow-toolbar {
  background: var(--ss-panel);
  border-radius: 8px;
  border: 1px solid var(--ss-panel-border);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: background 0.2s ease;
}

.workflow-toolbar.collapsed {
  /* When collapsed, the toolbar shrinks to just the chevron column. */
  align-items: center;
}

.toolbar-header {
  padding: 16px;
  border-bottom: 1px solid var(--ss-panel-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  box-sizing: border-box;
}

.workflow-toolbar.collapsed .toolbar-header {
  padding: 12px 6px;
  border-bottom: none;
  justify-content: center;
}

.toolbar-header h3 {
  margin: 0;
  font-size: 0.85rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--ss-panel-muted);
}

.collapse-toggle {
  background: transparent;
  border: 1px solid var(--ss-panel-border);
  border-radius: 4px;
  color: var(--ss-panel-muted);
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.15s ease;
  padding: 0;
}

.collapse-toggle:hover {
  background: color-mix(in srgb, var(--ss-surface) 6%, transparent);
  color: var(--ss-panel-secondary);
  border-color: var(--ss-panel-border);
}

.collapse-toggle i {
  font-size: 0.7rem;
}

.toolbar-content {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.toolbar-mode-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 8px 12px 0;
}

.toolbar-mode-tabs button {
  border: 1px solid var(--ss-panel-border);
  border-radius: 5px;
  padding: 6px;
  background: transparent;
  color: var(--ss-panel-muted);
  cursor: pointer;
  font: inherit;
  font-size: 0.74rem;
}

.toolbar-mode-tabs button.active {
  border-color: var(--ss-action);
  background: color-mix(in srgb, var(--ss-action) 16%, transparent);
  color: var(--ss-action);
}

.catalog-shell {
  min-height: 0;
}

/* Section wrapper */
.section {
  border-radius: 8px;
  overflow: hidden;
}

/* Section headers - now interactive */
.section-header {
  flex-direction: row;
  flex-wrap: nowrap;
  gap: 8px;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--ss-panel-secondary);
  padding: 12px 12px;
  cursor: pointer;
  transition: all 0.2s ease;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: color-mix(in srgb, var(--ss-surface) 3%, transparent);
  border-radius: 6px;
}

.section-header:hover {
  background: color-mix(in srgb, var(--ss-surface) 6%, transparent);
  color: var(--ss-panel-muted);
}

.section-header.active {
  color: var(--ss-panel-secondary);
  background: color-mix(in srgb, var(--ss-action) 10%, transparent);
}

.section-header.static {
  cursor: default;
  color: var(--ss-panel-muted);
}

.section-header.static:hover {
  background: color-mix(in srgb, var(--ss-surface) 3%, transparent);
  color: var(--ss-panel-muted);
}

.section-header > span {
  min-width: 0;
  flex: 1;
}

.section-header i {
  flex: 0 0 auto;
  margin-left: auto;
  font-size: 0.65rem;
  transition: transform 0.2s ease;
}

.section-header i.rotated {
  transform: rotate(90deg);
}

/* Search box */
.search-box {
  position: relative;
  display: flex;
  align-items: center;
  margin: 6px 4px 4px 4px;
}

.search-input {
  width: 100%;
  padding: 8px 28px 8px 10px;
  border-radius: 6px;
  border: 1px solid var(--ss-panel-border);
  background: color-mix(in srgb, var(--ss-panel-inset) 60%, transparent);
  color: var(--ss-panel-secondary);
  font-size: 0.85rem;
  font-family: inherit;
  transition: border-color 0.15s ease, background 0.15s ease;
  box-sizing: border-box;
}

.search-input::placeholder {
  color: var(--ss-panel-muted);
}

.search-input:focus {
  outline: none;
  border-color: var(--ss-action);
  background: color-mix(in srgb, var(--ss-panel-inset) 90%, transparent);
}

.search-clear {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  background: transparent;
  border: none;
  color: var(--ss-panel-muted);
  cursor: pointer;
  padding: 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 3px;
}

.search-clear:hover {
  color: var(--ss-panel-secondary);
  background: color-mix(in srgb, var(--ss-surface) 8%, transparent);
}

.search-clear i {
  font-size: 0.65rem;
}

.search-results {
  margin-top: 4px;
}

.search-empty {
  padding: 10px 12px;
  font-size: 0.78rem;
  color: var(--ss-panel-muted);
  font-style: italic;
}

/* Section nodes container - collapsible */
.section-nodes {
  max-height: 0;
  overflow: hidden;
  transition: max-height 0.3s ease-out, padding 0.3s ease-out;
  padding: 0 4px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.section-nodes.expanded {
  max-height: 60vh;
  overflow-y: auto;
  padding: 8px 4px;
}

.node-button {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
  font-weight: 500;
  font-size: 0.9rem;
  color: var(--ss-on-action);
}

.node-button:hover {
  opacity: 0.85;
  transform: translateX(4px);
}

/*
 * Floating hover tooltip. Uses position: fixed so it escapes the scrollable
 * toolbar and overlays the workflow canvas to the right. Coordinates are
 * supplied inline from onNodeHover(); this rule owns the look-and-feel only.
 */
.node-tooltip {
  position: fixed;
  z-index: 1000;
  max-width: 320px;
  padding: 10px 12px;
  background: var(--ss-panel-inset);
  color: var(--ss-panel-secondary);
  border: 1px solid var(--ss-panel-border);
  border-radius: 6px;
  box-shadow: 0 8px 24px color-mix(in srgb, var(--ss-shadow-color) 45%, transparent);
  font-size: 0.78rem;
  line-height: 1.4;
  pointer-events: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.node-tooltip-title {
  font-weight: 600;
  font-size: 0.82rem;
  color: var(--ss-panel-text);
}

.node-tooltip-body {
  font-weight: 400;
  color: var(--ss-panel-secondary);
  white-space: normal;
  word-wrap: break-word;
}

.node-icon {
  font-size: 1.2rem;
}

.node-label {
  flex: 1;
}


/* Node type colors */
.node-data {
  background: linear-gradient(135deg, var(--ss-action), var(--ss-action));
}

.node-synthesis {
  background: linear-gradient(135deg, var(--ss-info), var(--ss-info));
}

.node-preprocess {
  background: linear-gradient(135deg, var(--ss-success), var(--ss-success));
}

.node-selection {
  background: linear-gradient(135deg, var(--ss-success), var(--ss-success));
}

.node-exploratory {
  background: linear-gradient(135deg, var(--ss-accent), var(--ss-accent));
}

.node-regression {
  background: linear-gradient(135deg, var(--ss-accent), var(--ss-accent));
}

.node-classify {
  background: linear-gradient(135deg, var(--ss-warning), var(--ss-warning));
}

.node-clustering {
  background: linear-gradient(135deg, var(--ss-annotation), var(--ss-annotation));
}

.node-validation {
  background: linear-gradient(135deg, var(--ss-warning), var(--ss-warning));
}

.node-visualize {
  background: linear-gradient(135deg, var(--ss-warning), var(--ss-warning));
}

.node-export {
  background: linear-gradient(135deg, var(--ss-border-strong), var(--ss-panel-border));
}

.node-plugin {
  background: linear-gradient(135deg, var(--ss-annotation), var(--ss-annotation));
}

.toolbar-help {
  padding: 16px;
  background: color-mix(in srgb, var(--ss-surface) 3%, transparent);
  border-top: 1px solid var(--ss-panel-border);
}

.toolbar-help h4 {
  margin: 0 0 12px 0;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--ss-panel-muted);
  display: flex;
  align-items: center;
  gap: 6px;
}

.toolbar-help h4::before {
  content: '💡';
}

.toolbar-help ol {
  margin: 0;
  padding-left: 18px;
  font-size: 0.8rem;
  color: var(--ss-panel-muted);
  line-height: 1.6;
}

.toolbar-help li {
  margin-bottom: 4px;
}

@media (max-width: 768px) {
  .workflow-toolbar.collapsed .toolbar-header {
    justify-content: start;
    padding: 0.25rem 0.5rem;
  }

  .workflow-toolbar.collapsed .collapse-toggle {
    width: auto;
    min-height: 2rem;
    padding-inline: 0.5rem;
    gap: 0.5rem;
  }

  .toolbar-content {
    max-height: min(37vh, 20rem);
  }
}
</style>
