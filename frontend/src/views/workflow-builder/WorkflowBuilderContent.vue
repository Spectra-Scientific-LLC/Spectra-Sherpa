<template>
  <ProjectUnavailable v-if="projectSelectionUnavailable" retryable @retry="initializeWorkbook(true)" />
  <section v-else class="workflow-builder-content">
    <WorkspacePageHeader
:title="activeSheetName === 'No sheet open' ? 'Workflow' : activeSheetName"
      :role="isManagedCandidateAuthority ? 'Campaign candidate' : undefined" :identity="workflowIdentity" :actions="actionMenuItems">
      <template #primary>
        <Button
          :label="runPending ? 'Running…' : 'Run'"
          :aria-busy="runPending"
          icon="pi pi-play"
          data-action="run_workflow"
          class="p-button-sm"
          :loading="runPending"
          :disabled="runDisabled"
          @click="onRunClick"
          :title="runButtonTitle"
        />
      </template>
        <template #after>
          <Button
            v-if="inspectableRun" label="Inspect" data-action="inspect_run"
            class="p-button-sm p-button-outlined" @click="router.push(inspectableRun)"
          />
          <ContextualActions :context="savedWorkflowActionContext" :show-error="false" />
          <span v-if="pendingRecoveryDraft" role="status">
            Saved workflow shown — browser draft available.
          </span>
          <span v-else-if="hasChanges && autosaveStatus === 'idle'" role="status" aria-label="Unsaved changes" title="Unsaved changes"><i class="pi pi-circle-fill" aria-hidden="true" /></span>
          <span v-if="autosaveStatus === 'saving'" class="autosave-indicator">
            <i class="pi pi-spin pi-spinner"></i> Saving
          </span>
          <span v-else-if="autosaveStatus === 'saved'" class="autosave-indicator">
            <i class="pi pi-check"></i> Saved
          </span>
          <span
            v-else-if="autosaveStatus === 'error'"
            class="autosave-indicator autosave-indicator-error"
            :title="autosaveErrorMessage"
          >
            <i class="pi pi-exclamation-triangle"></i> Save failed
          </span>

          <Button
            icon="pi pi-cog"
            class="p-button-outlined p-button-sm toolbar-settings-btn"
            title="Settings"
            aria-label="Settings"
            @click="toggleSettingsPanel"
          />
          <OverlayPanel ref="settingsPanelRef">
            <div class="settings-panel-content">
              <label
                v-if="!hasExpensiveAutoExecuteNodes"
                class="toolbar-state-control"
                title="Auto-execute on connect/param change for descriptive workflows"
              >
                <Checkbox
                  v-model="autoExecute"
                  binary
                  input-id="workflow-auto-update"
                  :disabled="isManagedCandidateAuthority"
                  @change="onAutoExecuteChange"
                />
                <span>Auto update</span>
              </label>
              <small v-else class="toolbar-settings-note">
                Modeling and selection workflows require an explicit Run.
              </small>
              <label
                v-if="!workflowRunAction"
                class="toolbar-state-control"
                title="Run all scientist-facing analysis sheets in the workbook sequentially"
              >
                <Checkbox v-model="runAllSheets" binary input-id="workflow-run-all" />
                <span>Run all analysis sheets</span>
              </label>
              <label
                v-if="runAllSheets && !workflowRunAction"
                class="toolbar-state-control"
                title="Continue running remaining sheets if one sheet fails"
              >
                <Checkbox
                  v-model="continueWorkbookOnError"
                  binary
                  input-id="workflow-run-all-continue"
                />
                <span>Continue on error</span>
              </label>
            </div>
          </OverlayPanel>
        </template>
    </WorkspacePageHeader>
    <section v-if="workflowStore.workflowExcludedCount" role="status" class="workflow-meta-badge">
      {{ workflowStore.workflowExcludedCount }} excluded from the next run
    </section>
    <p v-if="savedRunIsStale" role="status" class="workflow-run-notice workflow-run-notice--changed">
      Inputs or steps changed since the last run. Run again to update results.
    </p>
    <p v-else-if="workflowStore.restoredDefinitionUnverified" role="status" class="workflow-run-notice">
      Saved results could not be matched to this workflow. Open the saved run to review its evidence.
    </p>
    <PromotionFitContext v-if="route.query.promotion_artifact && workflowStore.workflowId" :artifact-uid="String(route.query.promotion_artifact)" :workflow-id="workflowStore.workflowId" :source-run-id="Number(route.query.promotion_source_run) || null" />

    <p v-if="workflowContextLoading && !runPending" role="status" aria-label="Loading workflow">Loading workflow…</p>
    <div v-if="workbookLoadError" role="alert" class="workflow-selection-unavailable">
      <span>{{ workbookLoadError }}</span>
      <Button label="Reload workbook" class="p-button-sm" @click="initializeWorkbook(false)" />
    </div>
    <section
      v-if="!workflowContextLoading && pendingDataSelection && !dataSelectionReceipt"
      id="workflow-selection-unavailable"
      class="workflow-data-selection pending invalid"
      aria-label="My Dataset selection unavailable"
      role="alert"
    >
      <i class="pi pi-exclamation-triangle" aria-hidden="true" />
      <div>
        <strong>The incoming data selection is unavailable</strong>
        <span>
          Its saved location is missing, expired, or belongs to another browser tab. Return to
          My Dataset and choose Next: Workflow again.
        </span>
      </div>
      <Button
        label="Return to My Dataset"
        icon="pi pi-arrow-left"
        class="p-button-sm p-button-outlined"
        @click="router.push('/data?tab=my-dataset')"
      />
    </section>

    <section
      v-else-if="dataSelectionReceipt"
      class="workflow-data-selection"
      :class="{ pending: pendingDataSelection }"
      aria-label="My Dataset selection"
    >
      <i :class="pendingDataSelection ? 'pi pi-clock' : 'pi pi-check-circle'" aria-hidden="true" />
      <div>
        <strong v-if="pendingDataSelection">{{ linkedDataLabel }}</strong>
        <span
          >{{ dataSelectionFileCount }} file{{
            dataSelectionFileCount === 1 ? "" : "s"
          }}
          selected</span
        >
        <span>
          From {{ dataSelectionReceipt.datasets.length }} dataset{{
            dataSelectionReceipt.datasets.length === 1 ? "" : "s"
          }}. Choose Analysis Starter to create a workflow using this selection{{
            dataSelectionReceipt.group
              ? `, with ${dataSelectionReceipt.group} requested for grouping`
              : ""
          }}.
        </span>
      </div>
      <Button
        label="Analysis Starter"
        data-action="open_analysis_starters"
        :disabled="workflowContextLoading"
        :data-guidance-ready="!workflowContextLoading && !templatePickerVisible ? 'open_analysis_starters' : undefined"
        icon="pi pi-sparkles"
        class="p-button-sm p-button-outlined"
        @click="openTemplatePicker"
      />
    </section>

    <VersionHistoryDialog
      v-model:visible="versionHistoryVisible"
      :workflow-id="workflowStore.workflowId"
      @sheet-opened="resetDialogOpenedSheetUi"
    />

    <TemplatePickerDialog
      v-model:visible="templatePickerVisible"
      :data-selection="dataSelectionReceipt"
      :preferred-template-slug="preferredAnalysisStarterSlug"
      @sheet-opened="onTemplateSheetOpened"
    />

    <Dialog v-model:visible="workflowReviewVisible" header="Review Workflow" modal :style="{ width: 'min(42rem, 92vw)' }">
      <p><strong>{{ activeSheetName }}</strong></p>
      <h3>Bound inputs</h3>
      <p>{{ portfolioName }} — {{ portfolioSummary }}</p>
      <ul v-if="activeWorkflowDataSourceNames.length">
        <li v-for="name in activeWorkflowDataSourceNames" :key="name">{{ name }}</li>
      </ul>
      <h3>Workflow steps</h3>
      <ul>
        <li v-for="node in nodes" :key="node.id">
          {{ node.label || getNodeLabel(node.type) }}
        </li>
      </ul>
    </Dialog>

    <p v-if="recentlyDeletedSnapshot" class="node-undo-banner" role="status">
      {{ recentlyDeletedSnapshot.label }} deleted
    </p>

    <!-- Three-column layout: Toolbar | Canvas | Inspector Sidebar -->
    <div
      class="workflow-workspace"
      :style="{ '--inspector-scale': inspectorScale }"
      :class="{
        'inspector-open': inspectorOpen,
        'toolbar-collapsed': toolbarCollapsed,
        'catalog-open': toolbarCatalogOpen,
        'trial-active': isTrialTabActive,
      }"
    >
      <WorkflowToolbar
        v-show="!isTrialTabActive && !retainedReadOnly"
        :class="{ 'trial-hidden': isTrialTabActive }"
        @add-node="onAddNode"
        @toggle-collapsed="onToolbarCollapsedChange"
        @view-mode="onToolbarViewModeChange"
      />

      <!-- Center: Canvas -->
      <div class="canvas-stack">
        <WorkbookSheetTabs
          ref="sheetTabs"
          v-if="workbookStore.sheets.length > 0"
          class="canvas-sheet-tabs"
          :sheets="workbookStore.sheets"
          :active-index="workbookStore.activeIndex"
          :has-unsaved-changes="workflowStore.hasUnsavedChanges"
          :active-workflow-hash="workflowStore.workflowHash"
          @switch="switchWorkbookSheet"
          @add="addWorkbookSheet"
          @duplicate="duplicateWorkbookSheet"
          @open-template-picker="openTemplatePicker"
          @rename="renameWorkbookSheet"
          @copy-integrity="copyWorkflowIntegrity"
          @export-png="exportSheetPng"
          @color="colorWorkbookSheet"
          @reorder="reorderWorkbookSheets"
          @delete="deleteWorkbookSheet"
        />
        <div
          v-else-if="workbookStore.isLoading"
          class="canvas-sheet-tabs sheet-tabs-skeleton"
          aria-hidden="true"
        >
          <div class="skeleton-tab"></div>
          <div class="skeleton-tab skeleton-tab-narrow"></div>
        </div>
        <div
          class="canvas-container"
          :aria-busy="workflowContextLoading"
          :class="{
            'with-sheet-tabs': workbookStore.sheets.length > 0,
            'trial-container': isTrialTabActive,
          }"
        >
          <section v-if="retainedReadOnly && workflowStore.retainedInspection" class="retained-workspace" aria-label="Read-only retained workflow">
            <p role="status">Some analysis steps are unavailable. You can still review the saved settings and results.</p>
            <Button label="Open saved runs" icon="pi pi-history" @click="openRunHistory" />
            <RetainedGraphView :graph="workflowStore.retainedInspection.graph" />
          </section>
          <NodeDetailView
            v-else-if="workbookStore.activeTrialSheet"
            :key="workbookStore.activeTrialSheet.trialId"
            embedded
            :initial-node-data="workbookStore.activeTrialSheet.trialData"
            @save="saveTrialParams"
            :saving="applyingTrial"
            @close="closeActiveTrialTab"
          />
          <WorkflowCanvas
            v-else
            :inert="workflowContextLoading"
            ref="canvasRef"
            :nodes="nodes"
            :edges="edges"
            :node-outputs="nodeOutputs"
            @update:nodes="onNodesUpdate"
            @update:edges="onEdgesUpdate"
            @node-select="onNodeSelect"
            @node-connect="onNodeConnect"
            @connection-error="onConnectionError"
            @run-node="onRunNode"
            @view-output="onViewOutput"
            @cut-selection="onCutSelection"
            @copy-selection="onCopySelection"
            @paste-selection="onPasteSelection"
            @duplicate-selection="onDuplicateSelection"
            @delete-selection="onDeleteSelection"
          />
        </div>
      </div>

      <!-- Right Panel: Inspector Sidebar (persistent until closed). Hidden during trial tabs.
           v-show (not v-if) keeps it pre-mounted so there is no mount delay on the first click;
           display:none from v-show removes it from grid flow when hidden, preventing the phantom
           third-row that appeared with the old v-show="!isTrialTabActive" approach. -->
      <ResizableInspectorPanel v-if="!retainedReadOnly" v-show="inspectorOpen && !isTrialTabActive" v-model="inspectorScale">
      <WorkflowInspector
        ref="inspectorRef"
        v-show="inspectorOpen && !isTrialTabActive"
        :class="{ 'trial-hidden': isTrialTabActive }"
        :selected-node="selectedNode"
        :node-output="selectedNodeOutput"
        :input-connections="selectedNodeInputConnections"
        :is-open="inspectorOpen"
        :execution-disabled="isManagedCandidateAuthority || pendingDataSelection"
        :execution-disabled-reason="
          pendingDataSelection
            ? 'Choose an analysis starter to bind the incoming My Dataset selection before running.'
            : 'This campaign candidate can be inspected here; only its Optimize campaign can run it.'
        "
        @update-params="onUpdateParams"
        @execute-node="onExecuteNode"
        @delete-node="onDeleteNode"
        @open-trial="openTrialTab"
        @close="onCloseInspector"
      />
      </ResizableInspectorPanel>
    </div>
  </section>
</template>

<script setup lang="ts">
import { newIdempotencyKey } from "@/utils/idempotency";
/* eslint-disable @typescript-eslint/no-explicit-any -- builder canvas mixes generic node-library metadata with loose drag/drop payloads. */
import { ref, computed, provide, watch, watchPostEffect, onMounted, onUnmounted, nextTick } from "vue";
import { captureGuiTrace } from "@/lib/guiTrace";
import { useConfirmAction } from "@/composables/useConfirmAction";
import { storeToRefs } from "pinia";
import Button from "primevue/button";
import Dialog from "primevue/dialog";
import Checkbox from "primevue/checkbox";
import OverlayPanel from "primevue/overlaypanel";
import { useToast } from "primevue/usetoast";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { useWorkflowStore, type WorkflowNode, type WorkflowEdge } from "@/stores/workflow";
import { WORKFLOW_POPULATION_ACTIONS } from "@/utils/workflowPopulation";
import { useExperimentStore } from "@/stores/experiment";
import { useProjectProvenanceStore } from "@/stores/projectProvenance";
import { useProjectStore } from "@/stores/project";
import { useWorkbookStore } from "@/stores/workbook";
import { useAuthStore } from "@/stores/auth";
import { useContextualActions } from "@/composables/useContextualActions";
import { useScopedRequest } from "@/composables/useScopedRequest";
import { useWorkflowBuilderConfigStore } from "@/stores/workflowBuilderConfig";
import { useClipboardStore, type ClipboardPayload } from "@/stores/clipboard";
import WorkbookSheetTabs from "@/components/WorkbookSheetTabs.vue";
import ProjectUnavailable from "@/views/ProjectUnavailable.vue";
import RetainedGraphView from "@/components/RetainedGraphView.vue";
import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import PromotionFitContext from "@/components/PromotionFitContext.vue";
import { portfolioDetail } from "@/utils/dataPortfolio";
import VersionHistoryDialog from "@/components/VersionHistoryDialog.vue";
import TemplatePickerDialog from "@/components/TemplatePickerDialog.vue";
import { useAppConfig } from "@/composables/useAppConfig";
import { usePrimaryNavigation } from "@/composables/usePrimaryNavigation";
import WorkflowToolbar from "./WorkflowToolbar.vue";
import ContextualActions from "@/components/ContextualActions.vue";
import type { HostActionContext } from "@/extension-contract/v1";
import WorkflowCanvas from "./WorkflowCanvas.vue";
import WorkflowInspector from "./WorkflowInspector.vue";
import ResizableInspectorPanel from "@/components/ResizableInspectorPanel.vue";
import NodeDetailView from "./NodeDetailView.vue";
import { buildNodeOutput, type NodeOutput } from "@/utils/nodeOutput";
import { downloadText } from "@/utils/download";
import { getErrorMessage, WorkflowValidationError } from "@/utils/errors";
import { activeWorkflowQuery } from "@/utils/workflowDeepLink";
import {
  editableWorkflowGraph,
  workflowDraftKey,
  workflowDraftSignature,
} from "@/utils/workflowDraft";
import {
  consumeDataSelectionReceipt,
  loadDataSelectionReceipt,
  type DataSelectionReceipt,
} from "@/utils/workflowDataSelection";
import { handleBroadcastMessage as _handleBroadcastMessage } from "./handleBroadcastMessage";

type ParamsMap = Record<string, unknown>;

type DeletedWorkflowSnapshot = {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  outputs: Array<[string, NodeOutput]>;
  selectedNodeId: string | null;
  label: string;
};

const toast = useToast();
const { appConfig } = useAppConfig();
const { items: navigationItems } = usePrimaryNavigation();
const canOptimize = computed(() =>
  appConfig.value?.features.managedCampaigns === true
  && navigationItems.value.some(item => item.label === "Optimize"),
);
const route = useRoute();
const router = useRouter();
const workflowStore = useWorkflowStore();
const retainedReadOnly = computed(() => workflowStore.retainedInspection?.read_only === true);
provide(WORKFLOW_POPULATION_ACTIONS, workflowStore.workflowPopulationActions);
const experimentStore = useExperimentStore();
const projectStore = useProjectStore();
const provenanceStore = useProjectProvenanceStore();
const workbookStore = useWorkbookStore();
const authStore = useAuthStore();
const workflowBuilderConfigStore = useWorkflowBuilderConfigStore();
const { autoExecute } = storeToRefs(workflowBuilderConfigStore);
const clipboardStore = useClipboardStore();
const versionHistoryVisible = ref(false);
const templatePickerVisible = ref(false);
const canvasRef = ref();
const sheetTabs = ref<InstanceType<typeof WorkbookSheetTabs> | null>(null);
const settingsPanelRef = ref();
const RETIRED_DATA_SELECTION_STORAGE_KEY = "spectra-my-dataset-workflow-selection-v1";
const DATA_ENTRY_MODE_KEY = "sherpa:data-entry-mode";
const DATA_ENTRY_PROJECT_KEY = "sherpa:data-entry-project-id";
const DATA_ENTRY_DATASET_KEY = "sherpa:data-entry-dataset-intent";

type AnalysisStarterDatasetIntent = {
  schema_version: "spectra-analysis-starter-dataset-intent/1";
  project_id: number;
  dataset_id: string;
  source: string;
  name: string;
  label: string;
  template_slug: string | null;
  imported_experiment_id?: number | null;
};

function readDataSelectionReceipt(
  options: { requireRouteFlag?: boolean } = {},
): DataSelectionReceipt | null {
  window.sessionStorage.removeItem(RETIRED_DATA_SELECTION_STORAGE_KEY);
  if (options.requireRouteFlag && route.query.fromDataSelection !== "1") return null;
  try {
    const routeReceiptId =
      typeof route.query.selection === "string" ? route.query.selection : null;
    if (options.requireRouteFlag && !routeReceiptId) return null;
    const value = loadDataSelectionReceipt(
      options.requireRouteFlag ? routeReceiptId : null,
    );
    if (
      value?.schema_version !== "spectra-my-dataset-workflow-selection/3" ||
      typeof value.receipt_id !== "string" ||
      !value.receipt_id ||
      !Array.isArray(value.datasets) ||
      value.datasets.length === 0 ||
      !value.datasets.every((dataset) =>
        ["raw", "preprocessed", "synthetic"].includes(dataset.stage),
      ) ||
      value.project_id !== projectStore.currentProjectId
    ) {
      return null;
    }
    if (
      options.requireRouteFlag &&
      routeReceiptId !== value.receipt_id
    ) {
      return null;
    }
    return value;
  } catch {
    return null;
  }
}

const dataSelectionReceipt = ref<DataSelectionReceipt | null>(
  readDataSelectionReceipt({ requireRouteFlag: true }),
);
// A missing receipt cannot be diagnosed until the routed project has loaded.
// Also suppress notices retained from the previous sheet during navigation.
const workbookContextReady = ref(false);
const workbookLoadError = ref("");
const projectSelectionUnavailable = ref(false);
const workflowContextLoading = computed(() =>
  !workbookContextReady.value || workbookStore.isLoading || workflowStore.isLoading,
);
// Diagnostic snapshots follow the rendered predicate. Equal tuples produce no
// extra events; session changes drop queued observations of the previous owner.
let previousLoadingTrace: readonly unknown[] | undefined;
watchPostEffect(() => {
  const values = [workbookContextReady.value, workbookStore.isLoading, workflowStore.isLoading,
    projectStore.currentProjectId, workflowStore.workflowId, authStore.user?.id, authStore.sessionRevision] as const;
  if (previousLoadingTrace && values.every((value, index) => Object.is(value, previousLoadingTrace?.[index]))) return;
  previousLoadingTrace = values;
  const [ready, workbookLoading, workflowLoading, projectId, workflowId, actor, revision] = values;
  const emit = captureGuiTrace(() => authStore.user?.id === actor && authStore.sessionRevision === revision);
  emit("workflow_loading", !ready || workbookLoading || workflowLoading ? "start" : "ok", {
    workbook_context_ready: ready, workbook_loading: Boolean(workbookLoading), workflow_loading: Boolean(workflowLoading),
    project_id: projectId, workflow_id: workflowId,
  });
});
// Warn once per current issue, via the canonical toast → notification centre
// path. Autosave preflight must not turn the workspace header into an error log.
let notifiedWorkflow: number | null = null;
const notifiedWarnings = new Set<string>();
const notifyWorkflowWarnings = (warnings: readonly string[]) => {
  if (workflowStore.workflowId !== notifiedWorkflow) notifiedWarnings.clear();
  notifiedWorkflow = workflowStore.workflowId;
  const current = new Set(warnings);
  const added = [...current].filter(message => !notifiedWarnings.has(message));
  notifiedWarnings.clear();
  for (const message of current) notifiedWarnings.add(message);
  if (added.length) toast.add({
    severity: "warn",
    summary: "Workflow needs attention",
    detail: added.join("\n"),
    life: 6000,
  });
};
watch(
  () => [workflowContextLoading.value, workflowStore.workflowId, [...workflowStore.workflowWarnings]] as const,
  ([loading, , warnings]) => {
    if (loading) return;
    if (workflowStore.hasUnsavedChanges) {
      for (const message of notifiedWarnings) if (!warnings.includes(message)) notifiedWarnings.delete(message);
      return;
    }
    notifyWorkflowWarnings(warnings);
  },
);
const preferredAnalysisStarterSlug = ref<string | null>(null);
const dataSelectionFileCount = computed(() =>
  (dataSelectionReceipt.value?.datasets ?? []).reduce(
    (total, dataset) => total + dataset.selected_file_count,
    0,
  ),
);
const pendingDataSelection = computed(() => route.query.fromDataSelection === "1");

// A project started from a Starter goal names its planned starter template.
// Keep that recommendation until a template sheet exists. Recommendations
// never instantiate: the user opens the picker and chooses the data action.
const goalPlanTemplateSlug = computed(() => {
  const project = projectStore.currentProject;
  const stored = project?.metadata?.analysis_starter;
  const durable = stored && typeof stored === "object" && !Array.isArray(stored)
    ? stored as Record<string, unknown> : null;
  const gallerySlug = durable?.schema_version === "spectra-analysis-starter-dataset-intent/1"
    && typeof durable.template_slug === "string" ? durable.template_slug : null;
  const slug = project?.goal_plan?.template_slug ?? gallerySlug;
  if (!slug) return null;
  return (project?.workflows ?? []).some((workflow) => workflow.created_from_template_name) ? null : slug;
});

const openTemplatePicker = () => {
  preferredAnalysisStarterSlug.value = readAnalysisStarterIntent()?.template_slug ?? goalPlanTemplateSlug.value;
  dataSelectionReceipt.value = readDataSelectionReceipt({
    requireRouteFlag: pendingDataSelection.value,
  });
  if (pendingDataSelection.value && !dataSelectionReceipt.value) return;
  templatePickerVisible.value = true;
};

function readAnalysisStarterIntent(): AnalysisStarterDatasetIntent | null {
  if (
    window.sessionStorage.getItem(DATA_ENTRY_MODE_KEY) !== "analysis-starter" ||
    window.sessionStorage.getItem(DATA_ENTRY_PROJECT_KEY) !==
      String(projectStore.currentProjectId ?? "")
  ) {
    return null;
  }
  try {
    const parsed = JSON.parse(window.sessionStorage.getItem(DATA_ENTRY_DATASET_KEY) || "null");
    if (
      parsed?.schema_version !== "spectra-analysis-starter-dataset-intent/1" ||
      parsed.project_id !== projectStore.currentProjectId ||
      typeof parsed.dataset_id !== "string" ||
      typeof parsed.source !== "string" ||
      typeof parsed.name !== "string" ||
      typeof parsed.label !== "string" ||
      (parsed.template_slug !== null && typeof parsed.template_slug !== "string")
    ) {
      return null;
    }
    return parsed as AnalysisStarterDatasetIntent;
  } catch {
    return null;
  }
}

function clearAnalysisStarterIntent(): void {
  if (window.sessionStorage.getItem(DATA_ENTRY_MODE_KEY) !== "analysis-starter") return;
  window.sessionStorage.removeItem(DATA_ENTRY_MODE_KEY);
  window.sessionStorage.removeItem(DATA_ENTRY_PROJECT_KEY);
  window.sessionStorage.removeItem(DATA_ENTRY_DATASET_KEY);
}

async function onTemplateSheetOpened(): Promise<void> {
  resetDialogOpenedSheetUi();
  clearAnalysisStarterIntent();
  const query = { ...route.query };
  const activeQuery = activeWorkflowQuery(query, workbookStore.projectId, workbookStore.activeSheet?.workflowId ?? null);
  if (activeQuery) Object.assign(query, activeQuery);
  if (query.fromDataSelection === "1") {
    delete query.fromDataSelection;
    delete query.selection;
  }
  await router.replace({ query });
  if (dataSelectionReceipt.value) {
    consumeDataSelectionReceipt(dataSelectionReceipt.value.receipt_id);
  }
  dataSelectionReceipt.value = null;
  if (projectStore.currentProjectId != null) {
    try {
      await projectStore.fetchProject(projectStore.currentProjectId);
    } catch {
      // The starter has already created and bound its sheet. A transient
      // project-summary refresh must not leave that completed handoff marked
      // pending or restore its one-time navigation receipt.
      console.warn("Failed to refresh project summary after opening workflow sheet");
    }
  }
}

// Use store for workflow state
const nodes = computed({
  get: () => workflowStore.nodes,
  set: (val) => workflowStore.setNodes(val),
});
const edges = computed({
  get: () => workflowStore.edges,
  set: (val) => workflowStore.setEdges(val),
});
const hasChanges = computed(() => workflowStore.hasUnsavedChanges);
const savedRunIsStale = computed(() => workflowStore.restoredRunId != null && workflowStore.isWorkflowStale);
const workflowParameterErrors = computed(() =>
  workflowStore.nodes.flatMap((node) =>
    workflowStore
      .validateNodeParams(node.type, node.params)
      .filter((error) => error.param_name !== "_metadata")
      .map((error) => ({ ...error, nodeId: node.id })),
  ),
);

// Local state
const selectedNode = ref<WorkflowNode | null>(null);
const nodeOutputs = ref<Map<string, NodeOutput>>(new Map());
const inspectorOpen = ref(false);
const inspectorScale = ref(1);
// Mirrors WorkflowToolbar's collapsed state so the workspace grid can shrink the
// toolbar column to just the chevron strip. Initialized from localStorage so the
// layout matches the toolbar on first paint (no flash of expanded column).
const toolbarCollapsed = ref<boolean>(
  (() => {
    try {
      return (
        typeof localStorage !== "undefined" &&
        localStorage.getItem("workflow-toolbar-collapsed") === "1"
      );
    } catch {
      return false;
    }
  })(),
);
const onToolbarCollapsedChange = (collapsed: boolean) => {
  toolbarCollapsed.value = collapsed;
};
const toolbarCatalogOpen = ref(false);
const onToolbarViewModeChange = (mode: "add" | "catalog") => {
  toolbarCatalogOpen.value = mode === "catalog";
};
const runAllSheets = ref(false); // Run all sheets on clicking 'Run'
const continueWorkbookOnError = ref(true);
const isBatchExecuting = ref(false);

const toggleSettingsPanel = (event: Event) => {
  settingsPanelRef.value?.toggle(event);
};

// ----------------------------------------------------------------------------
// Keyboard & Clipboard Actions
// ----------------------------------------------------------------------------

const handleKeyDown = (e: KeyboardEvent) => {
  // skip if the focused element is an input, textarea, or contenteditable
  const target = e.target as HTMLElement;
  if (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable) {
    return;
  }

  const isMac = navigator.platform.toUpperCase().indexOf("MAC") >= 0;
  const isCmdOrCtrl = isMac ? e.metaKey : e.ctrlKey;
  const key = e.key.toLowerCase();
  const browserHasSelectedText = Boolean(window.getSelection()?.toString());

  if (isCmdOrCtrl && key === "c" && browserHasSelectedText) {
    return;
  }

  if (isCmdOrCtrl && key === "c") {
    onCopySelection();
    e.preventDefault();
  } else if (isCmdOrCtrl && key === "x") {
    onCutSelection();
    e.preventDefault();
  } else if (isCmdOrCtrl && key === "v") {
    onPasteSelection();
    e.preventDefault();
  } else if (isCmdOrCtrl && key === "d") {
    onDuplicateSelection();
    e.preventDefault();
  } else if (isCmdOrCtrl && key === "a") {
    canvasRef.value?.selectAll();
    e.preventDefault();
  } else if (e.key === "Delete" || e.key === "Backspace") {
    onDeleteSelection();
    e.preventDefault();
  } else if (e.key === "Escape") {
    canvasRef.value?.clearSelection();
    e.preventDefault();
  }
};

const getSelectedNodes = () => {
  if (!canvasRef.value?.selectedNodeIds) return [];
  const selectedIds = canvasRef.value.selectedNodeIds;
  return workflowStore.nodes.filter((n) => selectedIds.has(n.id));
};

const getInternalEdges = (selectedIds: Set<string>) => {
  return workflowStore.edges.filter((e) => selectedIds.has(e.from) && selectedIds.has(e.to));
};

const onCopySelection = () => {
  if (!canvasRef.value?.selectedNodeIds) return;
  const selectedIds = canvasRef.value.selectedNodeIds;
  if (selectedIds.size === 0) return;

  const copiedNodes = getSelectedNodes();
  const copiedEdges = getInternalEdges(selectedIds);

  clipboardStore.set({
    nodes: copiedNodes,
    edges: copiedEdges,
    sourceWorkflowId: workflowStore.workflowId,
  });

  toast.add({
    severity: "info",
    summary: "Copied",
    detail: `${copiedNodes.length} node(s) copied to clipboard`,
    life: 2000,
  });
};

const onCutSelection = () => {
  onCopySelection();
  onDeleteSelection();
};

const saveDeletedSnapshot = (snapshot: DeletedWorkflowSnapshot) => {
  clearDeleteUndoTimer();
  recentlyDeletedSnapshot.value = snapshot;
  deleteUndoTimer.value = window.setTimeout(() => {
    recentlyDeletedSnapshot.value = null;
    deleteUndoTimer.value = null;
  }, 8000);
};

const restoreDeletedNodes = () => {
  const snapshot = recentlyDeletedSnapshot.value;
  if (!snapshot) return;
  clearDeleteUndoTimer();
  const existingNodeIds = new Set(workflowStore.nodes.map((node) => node.id));
  const restoredNodes = snapshot.nodes.filter((node) => !existingNodeIds.has(node.id));
  if (restoredNodes.length === 0) {
    recentlyDeletedSnapshot.value = null;
    return;
  }
  const restoredNodeIds = new Set(restoredNodes.map((node) => node.id));
  const existingEdges = new Set(
    workflowStore.edges.map(
      (edge) => `${edge.from}->${edge.to}:${edge.fromPort || ""}:${edge.toPort || ""}`,
    ),
  );
  const restoredEdges = snapshot.edges.filter((edge) => {
    if (!restoredNodeIds.has(edge.from) && !restoredNodeIds.has(edge.to)) return false;
    const key = `${edge.from}->${edge.to}:${edge.fromPort || ""}:${edge.toPort || ""}`;
    return !existingEdges.has(key);
  });
  workflowStore.setNodes([...workflowStore.nodes, ...restoredNodes]);
  workflowStore.setEdges([...workflowStore.edges, ...restoredEdges]);
  const restoredOutputs = new Map(nodeOutputs.value);
  for (const [nodeId, output] of snapshot.outputs) {
    restoredOutputs.set(nodeId, output);
  }
  nodeOutputs.value = restoredOutputs;
  if (snapshot.selectedNodeId) {
    selectedNode.value =
      workflowStore.nodes.find((node) => node.id === snapshot.selectedNodeId) || null;
    inspectorOpen.value = selectedNode.value !== null;
  }
  workflowStore.hasUnsavedChanges = true;
  recentlyDeletedSnapshot.value = null;
  toast.add({
    severity: "success",
    summary: "Node Restored",
    detail: `${snapshot.label} restored to the canvas.`,
    life: 2500,
  });
};

const confirmAction = useConfirmAction();

const deleteNodesById = async (ids: Set<string>, options: { requireConfirmation?: boolean } = {}) => {
  const requireConfirmation = options.requireConfirmation ?? true;
  if (ids.size === 0) return;
  const requested = workflowStore.nodes.filter((node) => ids.has(node.id));
  if (requested.length === 0) return;
  const workflowId = workflowStore.workflowId;
  const requestedLabel =
    requested.length === 1 ? getNodeLabel(requested[0].type) : `${requested.length} nodes`;
  if (
    requireConfirmation &&
    !(await confirmAction({
      title: requested.length === 1 ? "Delete node" : "Delete nodes",
      message: `Delete ${requestedLabel}? You can undo this immediately after deletion.`,
      acceptLabel: "Delete",
      destructive: true,
    }))
  ) {
    return;
  }
  // The canvas may have changed while the dialog was open. Node ids repeat
  // across workflows, so stop if another workflow is now open; otherwise
  // delete only the confirmed nodes that still exist, named exactly.
  if (workflowStore.workflowId !== workflowId) return;
  const deletedNodes = workflowStore.nodes.filter((node) => ids.has(node.id));
  if (deletedNodes.length === 0) return;
  const label =
    deletedNodes.length === 1 ? getNodeLabel(deletedNodes[0].type) : `${deletedNodes.length} nodes`;
  const deletedEdges = workflowStore.edges.filter((edge) => ids.has(edge.from) || ids.has(edge.to));
  const deletedOutputs = Array.from(nodeOutputs.value.entries()).filter(([nodeId]) =>
    ids.has(nodeId),
  );
  const selectedNodeId =
    selectedNode.value && ids.has(selectedNode.value.id) ? selectedNode.value.id : null;

  workflowStore.setNodes(workflowStore.nodes.filter((node) => !ids.has(node.id)));
  workflowStore.setEdges(
    workflowStore.edges.filter((edge) => !ids.has(edge.from) && !ids.has(edge.to)),
  );
  const nextOutputs = new Map(nodeOutputs.value);
  for (const nodeId of ids) nextOutputs.delete(nodeId);
  nodeOutputs.value = nextOutputs;
  if (selectedNodeId) {
    selectedNode.value = null;
    inspectorOpen.value = false;
  }
  canvasRef.value?.clearSelection?.();
  workflowStore.hasUnsavedChanges = true;
  saveDeletedSnapshot({
    nodes: deletedNodes,
    edges: deletedEdges,
    outputs: deletedOutputs,
    selectedNodeId,
    label,
  });
};

const onDeleteSelection = () => {
  if (!canvasRef.value?.selectedNodeIds) return;
  const selectedIds = canvasRef.value.selectedNodeIds;
  if (selectedIds.size === 0) return;

  deleteNodesById(new Set(selectedIds));
};

let lastPasteCount = 0;
let lastClipboardHash = "";

const executePaste = (payload: ClipboardPayload, isDuplicate: boolean = false) => {
  if (!payload || payload.nodes.length === 0) return;

  // Track paste count to increment offset
  const hash = payload.nodes.map((n) => n.id).join(",");
  if (!isDuplicate) {
    if (hash === lastClipboardHash) {
      lastPasteCount++;
    } else {
      lastClipboardHash = hash;
      lastPasteCount = 1;
    }
  }

  const offsetX = isDuplicate ? 40 : 20 + lastPasteCount * 20;
  const offsetY = isDuplicate ? 40 : 20 + lastPasteCount * 20;

  const idMap = new Map<string, string>();
  const newNodes: WorkflowNode[] = [];
  const allNodes = [...workflowStore.nodes];

  payload.nodes.forEach((oldNode) => {
    const newId = createNodeId(oldNode.type, allNodes);
    idMap.set(oldNode.id, newId);

    const newNode = {
      ...oldNode,
      id: newId,
      x: oldNode.x + offsetX,
      y: oldNode.y + offsetY,
      executionState: undefined, // Clear state
    };
    newNodes.push(newNode);
    allNodes.push(newNode); // for next createNodeId iteration
  });

  const newEdges: WorkflowEdge[] = [];
  payload.edges.forEach((oldEdge) => {
    const newFrom = idMap.get(oldEdge.from);
    const newTo = idMap.get(oldEdge.to);
    if (newFrom && newTo) {
      newEdges.push({
        ...oldEdge,
        from: newFrom,
        to: newTo,
      });
    }
  });

  workflowStore.setNodes(allNodes);
  workflowStore.setEdges([...workflowStore.edges, ...newEdges]);
  workflowStore.hasUnsavedChanges = true;

  canvasRef.value?.clearSelection();
  newNodes.forEach((n) => canvasRef.value?.selectedNodeIds.add(n.id));

  if (newNodes.length === 1) {
    onNodeSelect(newNodes[0]);
  } else {
    onNodeSelect(null);
  }
};

const onPasteSelection = async () => {
  const payload = clipboardStore.get();
  if (payload && (await ensureSheet())) {
    executePaste(payload, false);
  }
};

const onDuplicateSelection = () => {
  if (!canvasRef.value?.selectedNodeIds) return;
  const selectedIds = canvasRef.value.selectedNodeIds;
  if (selectedIds.size === 0) return;

  const duplicatedNodes = getSelectedNodes();
  const duplicatedEdges = getInternalEdges(selectedIds);

  const temporaryPayload: ClipboardPayload = {
    nodes: duplicatedNodes,
    edges: duplicatedEdges,
    sourceWorkflowId: workflowStore.workflowId,
  };

  executePaste(temporaryPayload, true);
};

const inspectorRef = ref<InstanceType<typeof WorkflowInspector> | null>(null);
const onRunNode = async (nodeId: string) => {
  const node = workflowStore.nodes.find((candidate) => candidate.id === nodeId);
  if (!node) return;
  onNodeSelect(node);
  await nextTick();
  // Use the Inspector's draft and contextual validation, not a second runner.
  if (selectedNode.value?.id === nodeId) inspectorRef.value?.executeNode();
};

const onViewOutput = (nodeId: string) => {
  const node = workflowStore.nodes.find((n) => n.id === nodeId);
  if (node) {
    onNodeSelect(node);
  }
};

// Autosave state
const autosaveStatus = ref<"idle" | "saving" | "saved" | "error">("idle");
const autosaveErrorMessage = ref("");
const autosaveFailureToastShown = ref(false);
const autosaveTimer = ref<number | null>(null);
let autosaveInFlight: Promise<boolean> | null = null;
const autoExecuteTimer = ref<number | null>(null);
const recentlyDeletedSnapshot = ref<DeletedWorkflowSnapshot | null>(null);
const deleteUndoTimer = ref<number | null>(null);
const AUTOSAVE_DELAY = 2000; // Persist after a brief editing pause.
const EXPENSIVE_AUTO_EXECUTE_TYPES = [
  "model.",
  "classification.",
  "selection.",
  "baseline.",
  "preprocess.osc",
  "preprocess.msc",
  "transfer.",
  "synthesis.",
];

type WorkflowDraftSnapshot = {
  projectId: number;
  workflowId: number;
  savedAt: string;
  workflowName: string;
  workflowDescription: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
};

const pendingRecoveryDraft = ref<ReturnType<typeof editableWorkflowGraph> | null>(null);

// Recovery belongs to the sheet on which it was discovered, not the canvas
// component's lifetime (template creation can replace that sheet in-place).
watch(
  () => [authStore.user?.id, workbookStore.projectId, workflowStore.workflowId],
  () => { pendingRecoveryDraft.value = null; },
  { flush: "sync" },
);

const currentWorkflowDraftKey = (): string | null => {
  const projectId = workbookStore.projectId;
  const currentWorkflowId = workflowStore.workflowId;
  if (projectId === null || currentWorkflowId === null) return null;
  return workflowDraftKey(authStore.user?.id, projectId, currentWorkflowId);
};

const clearPendingAutosave = () => {
  if (autosaveTimer.value !== null) {
    window.clearTimeout(autosaveTimer.value);
    autosaveTimer.value = null;
  }
};

const clearPendingAutoExecute = () => {
  if (autoExecuteTimer.value !== null) {
    window.clearTimeout(autoExecuteTimer.value);
    autoExecuteTimer.value = null;
  }
};

const clearDeleteUndoTimer = () => {
  if (deleteUndoTimer.value !== null) {
    window.clearTimeout(deleteUndoTimer.value);
    deleteUndoTimer.value = null;
  }
};

const persistWorkflowDraftSnapshot = () => {
  if (!workflowStore.hasUnsavedChanges) return;
  if (workbookStore.activeSheet?.kind === "trial") return;
  const key = currentWorkflowDraftKey();
  if (!key || workbookStore.projectId === null || workflowStore.workflowId === null) return;
  try {
    const draft: WorkflowDraftSnapshot = {
      projectId: workbookStore.projectId,
      workflowId: workflowStore.workflowId,
      savedAt: new Date().toISOString(),
      ...editableWorkflowGraph(workflowStore),
    };
    localStorage.setItem(key, JSON.stringify(draft));
  } catch {
    // Draft persistence is best-effort; server autosave remains primary.
  }
};

const clearWorkflowDraftSnapshot = () => {
  const key = currentWorkflowDraftKey();
  if (!key) return;
  try {
    localStorage.removeItem(key);
  } catch {
    // ignore
  }
};

const restoreWorkflowDraftSnapshot = () => {
  pendingRecoveryDraft.value = null;
  if (workbookStore.activeSheet?.kind === "trial") return;
  const key = currentWorkflowDraftKey();
  if (!key) return;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return;
    const draft = JSON.parse(raw) as Partial<WorkflowDraftSnapshot>;
    if (
      draft.projectId !== workbookStore.projectId ||
      draft.workflowId !== workflowStore.workflowId ||
      !Array.isArray(draft.nodes) ||
      !Array.isArray(draft.edges)
    ) {
      return;
    }
    const restoredGraph = editableWorkflowGraph({
      workflowName: draft.workflowName ?? workflowStore.workflowName,
      workflowDescription: draft.workflowDescription ?? workflowStore.workflowDescription,
      nodes: draft.nodes,
      edges: draft.edges,
    });
    if (workflowDraftSignature(restoredGraph) === workflowDraftSignature(workflowStore)) {
      clearWorkflowDraftSnapshot();
      return;
    }
    // A local draft may predate edits saved by another session. Never apply it
    // silently or let it autosave over the server copy during initialization.
    pendingRecoveryDraft.value = restoredGraph;
  } catch {
    // Corrupt drafts should not block loading the server copy.
  }
};

const applyRecoveryDraft = () => {
  const draft = pendingRecoveryDraft.value;
  if (!draft) return;
  pendingRecoveryDraft.value = null;
  workflowStore.workflowName = draft.workflowName;
  workflowStore.workflowDescription = draft.workflowDescription;
  workflowStore.setNodes(draft.nodes);
  workflowStore.setEdges(draft.edges);
  workflowStore.hasUnsavedChanges = true;
  workflowStore.markWorkflowStale();
};

const discardRecoveryDraft = () => {
  pendingRecoveryDraft.value = null;
  clearWorkflowDraftSnapshot();
};

const flushWorkflowDraftBeforeUnload = () => {
  persistWorkflowDraftSnapshot();
};

const shouldWarnAboutUnsavedWorkflow = () =>
  workflowStore.hasUnsavedChanges || autosaveStatus.value === "error";

const handleBeforeUnload = (event: BeforeUnloadEvent) => {
  persistWorkflowDraftSnapshot();
  if (!shouldWarnAboutUnsavedWorkflow()) return;
  event.preventDefault();
  event.returnValue = "";
};

onBeforeRouteLeave(async () => {
  persistWorkflowDraftSnapshot();
  if (!shouldWarnAboutUnsavedWorkflow()) return true;
  if (workflowParameterErrors.value.length > 0) return true;

  clearPendingAutosave();
  if (workflowStore.hasUnsavedChanges) {
    const saved = await triggerAutosave(workflowStore.workflowId, workbookStore.activeIndex);
    if (saved && !workflowStore.hasUnsavedChanges) return true;
  }

  return confirmAction({
    title: "Leave without saving to the server?",
    message:
      "Autosave failed. Your edits are preserved in this browser but are not saved to the server.",
    acceptLabel: "Leave page",
    destructive: true,
  });
});

const sanitizeNodeIdSeed = (nodeType: string): string =>
  nodeType.replace(/[^a-zA-Z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "node";

const createNodeId = (
  nodeType: string,
  existingNodes: WorkflowNode[] = workflowStore.nodes,
): string => {
  const seed = sanitizeNodeIdSeed(nodeType);
  let counter = existingNodes.filter((node) => node.id.startsWith(`${seed}_`)).length + 1;
  let candidate = `${seed}_${counter}`;
  while (existingNodes.some((node) => node.id === candidate)) {
    counter += 1;
    candidate = `${seed}_${counter}`;
  }
  return candidate;
};

// Handle BroadcastChannel messages from NodeDetailView.
// DetailView is send-only for `node_params_updated` (fired on Save and Exit).
let trialOwnerId = newIdempotencyKey();
watch([() => authStore.user?.id, () => authStore.sessionRevision], () => {
  trialOwnerId = newIdempotencyKey();
}, { flush: "sync" });
const handleBroadcastMessage = (event: MessageEvent) => {
  if (event.data?.ownerId && event.data.ownerId !== trialOwnerId) return;
  if (event.data?.execute && event.data.ownerId !== trialOwnerId) {
    broadcastChannel.value?.postMessage({ type: "node_params_applied", requestId: event.data.requestId,
      applied: false, reason: "Reopen the trial from its workflow tab." });
    return;
  }
  const result = _handleBroadcastMessage(
    event,
    nodes,
    workflowStore.updateNode,
    workflowStore.workflowId,
  );
  if (
    event.data?.type === "node_params_updated" &&
    event.data?.requestId &&
    broadcastChannel.value
  ) {
    broadcastChannel.value.postMessage({
      type: "node_params_applied",
      requestId: event.data.requestId,
      nodeId: event.data.nodeId,
      workflowId: event.data.workflowId ?? null,
      applied: result.applied,
      reason: result.reason ?? null,
    });
  }
  if (result.applied && event.data?.execute === true) {
    // Detached detail windows use the same retained execution as embedded trials.
    void saveTrialParams(String(event.data.nodeId), event.data.params, true, false);
  }
};

// Load supporting data for the workflow bench
onMounted(async () => {
  // Load experiments for DATA node selection
  if (experimentStore.experiments.length === 0) {
    try {
      await experimentStore.fetchExperiments(projectStore.currentProjectId);
    } catch {
      console.warn("Failed to load experiments for workflow builder");
    }
  }

  // Set up BroadcastChannel for cross-tab communication with NodeDetailView
  try {
    broadcastChannel.value = new BroadcastChannel(BROADCAST_CHANNEL_NAME);
    broadcastChannel.value.onmessage = handleBroadcastMessage;
    console.log("[WorkflowBuilder] BroadcastChannel initialized");
  } catch (e) {
    console.warn("[WorkflowBuilder] BroadcastChannel not supported:", e);
  }

  await initializeWorkbook();
  workbookReadyForProjectSwitches = true;

  // A copied or cold-opened workflow tab can hydrate its project only during
  // workbook initialization. Resolve the route-scoped receipt again after
  // that project authority is established; never accept it against a null or
  // previously active project during module setup.
  if (pendingDataSelection.value) {
    dataSelectionReceipt.value = readDataSelectionReceipt({ requireRouteFlag: true });
  }
  workbookContextReady.value = true;

  if (dataSelectionReceipt.value && route.query.fromDataSelection === "1") {
    const starterIntent = readAnalysisStarterIntent();
    preferredAnalysisStarterSlug.value = starterIntent?.template_slug ?? goalPlanTemplateSlug.value;
    // A known recommendation stays behind the Analysis Starter button;
    // canonical Guidance can point to it without a transient modal.
    templatePickerVisible.value = !preferredAnalysisStarterSlug.value && starterIntent?.template_slug !== null;
    if (starterIntent?.template_slug === null) {
      clearAnalysisStarterIntent();
    }
  }

  if (route.query.addNode === "preprocess.wavenumber_align") {
    await onAddNode("preprocess.wavenumber_align");
    const query = { ...route.query };
    delete query.addNode;
    await router.replace({ query });
    toast.add({
      severity: "info",
      summary: "Wavenumber Align added",
      detail:
        "Connect the spectra to align and the reference spectrum whose grid should be retained.",
      life: 6000,
    });
  }

  window.addEventListener("keydown", handleKeyDown);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener("pagehide", flushWorkflowDraftBeforeUnload);
  document.addEventListener("visibilitychange", flushWorkflowDraftBeforeUnload);
});

// Project's New workflow action opens the existing picker after workbook admission.
watch(
  () => [workbookContextReady.value, route.query.templates, route.query.project_id, projectStore.currentProjectId] as const,
  ([ready, templates, linkedProject, project]) => {
    if (!ready || templates !== "1" || project == null || String(project) !== linkedProject) return;
    openTemplatePicker();
    const query = { ...route.query };
    delete query.templates;
    void router.replace({ query });
  },
  { flush: "post" },
);

// Clean up BroadcastChannel and autosave timer on unmount
onUnmounted(() => {
  if (broadcastChannel.value) {
    broadcastChannel.value.close();
    broadcastChannel.value = null;
    console.log("[WorkflowBuilder] BroadcastChannel closed");
  }
  if (autosaveTimer.value !== null) {
    clearPendingAutosave();
  }
  clearPendingAutoExecute();
  clearDeleteUndoTimer();

  window.removeEventListener("keydown", handleKeyDown);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener("pagehide", flushWorkflowDraftBeforeUnload);
  document.removeEventListener("visibilitychange", flushWorkflowDraftBeforeUnload);
});

// Watch for store changes - only react to node count changes (add/remove)
// NOT param changes which would reset selection during editing
watch(
  () => workflowStore.nodes.length,
  (newLength, oldLength) => {
    // Only clear selection if nodes were removed or workflow was cleared
    if (newLength < oldLength || newLength === 0) {
      const nodeIds = new Set(workflowStore.nodes.map((node) => node.id));
      if (selectedNode.value && !nodeIds.has(selectedNode.value.id)) {
        selectedNode.value = null;
      }
    }
  },
);

const scheduleAutosave = () => {
  clearPendingAutosave();
  if (retainedReadOnly.value) return;
  if (!workflowStore.hasUnsavedChanges || workflowStore.workflowId === null) return;

  autosaveStatus.value = "idle";
  autosaveErrorMessage.value = "";
  if (workflowParameterErrors.value.length > 0) return;

  autosaveFailureToastShown.value = false;
  const scheduledWorkflowId = workflowStore.workflowId;
  const scheduledSheetIndex = workbookStore.activeIndex;
  autosaveTimer.value = window.setTimeout(() => {
    void triggerAutosave(scheduledWorkflowId, scheduledSheetIndex);
  }, AUTOSAVE_DELAY);
};

watch(
  () => hasChanges.value,
  (hasChangesVal) => {
    if (hasChangesVal) return;
    clearPendingAutosave();
    autosaveStatus.value = "idle";
    autosaveErrorMessage.value = "";
  },
);

watch(
  [
    () => workflowStore.nodes,
    () => workflowStore.edges,
    () => workflowStore.workflowName,
    () => workflowStore.workflowDescription,
  ],
  () => {
    persistWorkflowDraftSnapshot();
    scheduleAutosave();
  },
  { deep: true },
);

// Execution state
const isExecuting = ref(false);
const executionCount = ref(0);
const lastExecutionTime = ref<string | null>(null);

// BroadcastChannel for cross-tab communication with NodeDetailView
const BROADCAST_CHANNEL_NAME = "workflow_node_updates";
const broadcastChannel = ref<BroadcastChannel | null>(null);

const getNodeLabel = (nodeType: string): string => {
  const metadata = workflowStore.getNodeMetadata(nodeType);
  if (metadata?.label) {
    return metadata.label;
  }
  return nodeType;
};

// Computed
const selectedNodeOutput = computed(() => {
  if (!selectedNode.value) return null;
  return nodeOutputs.value.get(selectedNode.value.id) || null;
});

const isTrialTabActive = computed(() => workbookStore.activeSheet?.kind === "trial");
const { actions: contextualActions, error: contextualError, running: contextualRunning, execute: executeContextualAction } = useContextualActions();
const workflowRunAction = computed(() => contextualActions.value.find(action => action.placement === "workflow-run"));
const workflowReviewVisible = ref(false);
watch(() => [projectStore.currentProjectId, workflowStore.workflowId], () => { workflowReviewVisible.value = false; });
watch(contextualError, (detail, _, onCleanup) => {
  if (!detail) return;
  const message = { severity: "error" as const, detail };
  toast.add(message);
  onCleanup(() => toast.remove(message));
});
const savedWorkflowActionContext = computed<HostActionContext | null>(() => {
  const projectId = projectStore.currentProjectId;
  const workflowId = workflowStore.workflowId;
  if (projectId == null || workflowId == null || workbookStore.projectId !== projectId ||
      workbookStore.activeSheet?.workflowId !== workflowId || workflowContextLoading.value ||
      retainedReadOnly.value || isTrialTabActive.value) return null;
  return { surface: "workflow", projectId, workflowId, workflowHash: workflowStore.workflowHash, unsaved: workflowStore.hasUnsavedChanges };
});
const isManagedCandidateAuthority = computed(
  () => workbookStore.activeSheet?.purpose === "managed_candidate_authority",
);



const activeSheetName = computed(
  () => workbookStore.activeSheet?.name || (workflowStore.workflowId && workflowStore.workflowName) || "No sheet open",
);

const activeWorkflowDataSourceIds = computed(() => {
  // Per-active-sheet count, not project total: look up the active sheet's
  // workflow in ProjectDetail.workflows and tally the data sources it binds
  // (primary_data_source_id + data_source_ids, deduped). Switching sheets
  // re-runs this computed so the strip reflects the sheet you're on.
  const activeWorkflowId = workbookStore.activeSheet?.workflowId ?? workflowStore.workflowId;
  if (activeWorkflowId == null) return null;
  const workflow = projectStore.currentProject?.workflows?.find(
    (entry) => entry.id === activeWorkflowId,
  );
  if (!workflow) return null;

  const ids = new Set<number>();
  if (workflow.primary_data_source_id != null) ids.add(workflow.primary_data_source_id);
  for (const id of workflow.data_source_ids ?? []) ids.add(id);
  return [...ids];
});

const activeWorkflowDataSourceNames = computed(() => {
  const ids = activeWorkflowDataSourceIds.value;
  if (!ids?.length) return [];
  const namesById = new Map(
    (projectStore.currentProject?.data_sources ?? []).map((source) => [
      source.id,
      source.display_name,
    ]),
  );
  return ids.map((id) => namesById.get(id)).filter((name): name is string => !!name);
});

const linkedDataLabel = computed(() => {
  if (pendingDataSelection.value) {
    const datasets = dataSelectionReceipt.value?.datasets ?? [];
    if (!datasets.length) return "Pending selection unavailable";
    if (datasets.length === 1) return `Pending: ${datasets[0].dataset_name}`;
    return `${datasets.length} datasets pending binding`;
  }
  const ids = activeWorkflowDataSourceIds.value;
  if (ids) {
    if (ids.length === 0) return "No datasets bound";
    const names = activeWorkflowDataSourceNames.value;
    if (names.length === ids.length) {
      return names.length === 1 ? names[0] : `${names[0]} + ${names.length - 1} more`;
    }
    return `${ids.length} dataset${ids.length === 1 ? "" : "s"} bound`;
  }
  // No active sheet yet — fall back to the project's total.
  const total = projectStore.currentProject?.experiment_count ?? 0;
  return total > 0 ? `${total} in project` : "No linked datasets";
});

const boundPortfolios = computed(() =>
  nodes.value
    .filter(
      (node) =>
        node.type === "data.collection_load" ||
        (node.type === "data.load_group" && node.params.source_mode === "experiment_collection"),
    )
    .map((node) => {
      const params = node.params;
      const authority = params.target_authority as { column?: string } | null;
      const files = Array.isArray(params.selected_file_ids) ? params.selected_file_ids : [];
      return {
        name: String(params.group_title || node.label || "Unnamed portfolio"),
        detail: portfolioDetail(
          files.length || null,
          authority?.column,
          params.group_column,
        ),
      };
    }),
);
const portfolioName = computed(() =>
  pendingDataSelection.value
    ? linkedDataLabel.value
    : boundPortfolios.value.length
      ? boundPortfolios.value.map((item) => item.name).join(" + ")
      : linkedDataLabel.value,
);
const portfolioSummary = computed(() => {
  if (pendingDataSelection.value) {
    const receipt = dataSelectionReceipt.value;
    if (!receipt) return "Choose a selection in My Dataset";
    return (
      "Pending binding · " +
      portfolioDetail(
        dataSelectionFileCount.value,
        receipt.target_authority?.column,
        receipt.group,
      )
    );
  }
  return (
    boundPortfolios.value.map((item) => item.detail).join("; ") ||
    "Inspect source nodes for selection details"
  );
});
const runButtonTitle = computed(() => {
  if (retainedReadOnly.value) return "Read-only retained workflow: recorded operations are unavailable";
  if (pendingDataSelection.value) {
    return "Choose an Analysis Starter to bind the incoming My Dataset selection before running";
  }
  if (isManagedCandidateAuthority.value) {
    return "Inspection only: execution requires this workflow's declared runtime";
  }
  const parameterError = workflowParameterErrors.value[0];
  if (parameterError) {
    return `Fix ${parameterError.nodeId}: ${parameterError.message}`;
  }
  const sheetName = workbookStore.activeSheet?.name;
  const scope = sheetName ? `Run the active sheet "${sheetName}"` : "Run the active sheet";
  if (savedRunIsStale.value) {
    return `${scope} — modified since last execution`;
  }
  return scope;
});

const hasExpensiveAutoExecuteNodes = computed(() =>
  nodes.value.some((node) =>
    EXPENSIVE_AUTO_EXECUTE_TYPES.some((prefix) => node.type.startsWith(prefix)),
  ),
);

watch(
  hasExpensiveAutoExecuteNodes,
  (hasExpensiveNodes) => {
    if (!hasExpensiveNodes) return;
    if (autoExecute.value) {
      autoExecute.value = false;
      clearPendingAutoExecute();
    }
  },
  { immediate: true },
);

const buildOutputForNode = (
  nodeId: string,
  result: unknown,
  diagnostics?: Record<string, unknown> | null,
): NodeOutput => {
  const node = nodes.value.find((n) => n.id === nodeId);
  const outputPorts = node ? workflowStore.getNodeMetadata(node.type)?.output_ports : undefined;
  return buildNodeOutput(
    result,
    outputPorts,
    diagnostics,
    workflowStore.lastExecutionResultDescriptors[nodeId],
    (() => {
      const record = workflowStore.lastExecutionPresentations[nodeId];
      return record ? { digest: record.contract_digest, payload: record.contract } : null;
    })(),
  );
};

const hasRenderableOutput = (output: NodeOutput): boolean => {
  if (Array.isArray(output.data) && output.data.length > 0) {
    return true;
  }
  if (output.plots && Object.keys(output.plots).length > 0) {
    return true;
  }
  if (output.descriptor || Object.values(output.ports || {}).some((port) => port.descriptor)) {
    return true;
  }
  for (const port of Object.values(output.ports || {})) {
    if (Array.isArray(port.data) && port.data.length > 0) {
      return true;
    }
    if (port.plots && Object.keys(port.plots).length > 0) {
      return true;
    }
  }
  return false;
};

const hydrateNodeOutputsFromRunResults = (results: Record<string, unknown> | null | undefined) => {
  if (workbookStore.activeSheet?.kind === "trial") return;
  const currentNodeIds = new Set(nodes.value.map((node) => node.id));
  const nextOutputs = new Map<string, NodeOutput>();
  for (const [nodeId, result] of Object.entries(results ?? {})) {
    if (!currentNodeIds.has(nodeId)) {
      continue;
    }
    const diagnostics = workflowStore.lastExecutionDiagnostics?.[nodeId] ?? null;
    const output = buildOutputForNode(nodeId, result, diagnostics);
    if (!hasRenderableOutput(output)) {
      continue;
    }
    nextOutputs.set(nodeId, output);
  }
  {
    nodeOutputs.value = nextOutputs;
    if (workbookStore.activeSheet) {
      workbookStore.activeSheet.nodeOutputsCache = new Map(nextOutputs);
    }
  }
};

const restoreNodeOutputsForActiveSheet = () => {
  const currentNodeIds = new Set(nodes.value.map((node) => node.id));
  const restoredOutputs = new Map<string, NodeOutput>();
  const cachedOutputs =
    workbookStore.activeSheet?.kind !== "trial"
      ? workbookStore.activeSheet?.nodeOutputsCache
      : null;

  for (const [nodeId, output] of cachedOutputs ?? []) {
    if (currentNodeIds.has(nodeId)) {
      restoredOutputs.set(nodeId, output);
    }
  }

  nodeOutputs.value = restoredOutputs;
  hydrateNodeOutputsFromRunResults(
    workflowStore.lastExecutionResults as Record<string, unknown> | null,
  );
};

watch(
  [
    () => workflowStore.lastExecutionResults,
    () => workflowStore.lastExecutionDiagnostics,
    () => workflowStore.lastExecutionResultDescriptors,
    () => workflowStore.lastExecutionPresentations,
  ],
  ([results]) => hydrateNodeOutputsFromRunResults(results as Record<string, unknown> | null),
  { deep: true },
);

// Compute input connections for selected node
const selectedNodeInputConnections = computed(() => {
  if (!selectedNode.value) return [];

  // Find edges pointing to this node (edge.to is the target node id)
  const incomingEdges = edges.value.filter((e) => e.to === selectedNode.value!.id);

  return incomingEdges.map((edge) => {
    const sourceNode = nodes.value.find((n) => n.id === edge.from);
    const sourceOutput = sourceNode ? nodeOutputs.value.get(sourceNode.id) : null;
    const fromPort = edge.fromPort || sourceOutput?.primary_port || "default";
    // Never substitute a different primary output for an unavailable named port.
    const portOutput = sourceOutput?.ports && Object.keys(sourceOutput.ports).length > 0
      ? sourceOutput.ports[fromPort] ?? null
      : sourceOutput;

    return {
      nodeId: edge.from,
      nodeType: sourceNode?.type || "Unknown",
      nodeLabel: sourceNode ? getNodeLabel(sourceNode.type) : "Unknown",
      port: fromPort,
      toPort: edge.toPort || "default", // Include input port name for multi-input nodes
      data: portOutput || null,
    };
  });
});

// Provide workflow context to child components
provide("workflowContext", {
  nodes,
  edges,
  selectedNode,
  nodeOutputs,
});

// Workflow actions
const resetCanvasUi = () => {
  selectedNode.value = null;
  nodeOutputs.value.clear();
  executionCount.value = 0;
  lastExecutionTime.value = null;
};

const resetDialogOpenedSheetUi = () => {
  resetCanvasUi();
  inspectorOpen.value = false;
};

const triggerAutosave = async (
  expectedWorkflowId?: number | null,
  expectedSheetIndex?: number,
): Promise<boolean> => {
  autosaveTimer.value = null;
  if (retainedReadOnly.value) return false;
  if (autosaveInFlight) return autosaveInFlight;
  if (
    expectedWorkflowId != null &&
    (workflowStore.workflowId !== expectedWorkflowId ||
      workbookStore.activeIndex !== expectedSheetIndex)
  ) {
    autosaveStatus.value = "idle";
    return true;
  }
  if (workflowStore.workflowId === null && nodes.value.length === 0 && edges.value.length === 0) {
    return true;
  }

  autosaveInFlight = (async () => {
    const isNewWorkflow = workflowStore.workflowId === null;
    autosaveStatus.value = "saving";
    try {
      const savedId = await workflowStore.saveWorkflow({
        createVersion: false,
        projectId: workbookStore.projectId,
      });
      if (isNewWorkflow && workbookStore.projectId !== null) {
        await workbookStore.refreshSheets();
        await workbookStore.selectWorkflowSheet(savedId);
      }
      autosaveStatus.value = "saved";
      autosaveErrorMessage.value = "";
      autosaveFailureToastShown.value = false;
      console.log("[WorkflowBuilder] Autosaved workflow");

      setTimeout(() => {
        if (autosaveStatus.value === "saved" && !hasChanges.value) {
          autosaveStatus.value = "idle";
        }
      }, 5000);
      return true;
    } catch (err: unknown) {
      autosaveStatus.value = "error";
      autosaveErrorMessage.value = getErrorMessage(err, "Autosave failed");
      console.error("[WorkflowBuilder] Autosave failed:", err);
      if (!autosaveFailureToastShown.value) {
        toast.add({
          severity: "error",
          summary: "Autosave Failed",
          detail: `${autosaveErrorMessage.value}. Your edits are kept as a local draft. Correct the settings and retry saving.`,
          life: 6000,
        });
        autosaveFailureToastShown.value = true;
      }
      return false;
    }
  })();

  try {
    return await autosaveInFlight;
  } finally {
    autosaveInFlight = null;
  }
};

const initializeWorkbook = async (respectDeepLink = true) => {
  workbookLoadError.value = "";
  projectSelectionUnavailable.value = false;
  try {
    const queryProjectId = Number(route.query.project_id);
    let targetProjectId: number | null =
      respectDeepLink && Number.isFinite(queryProjectId) && queryProjectId > 0
        ? queryProjectId
        : projectStore.currentProjectId;

    // Prefer the user's last active project before falling back to "any recent" or
    // auto-creating a placeholder. Without this, a cold reload on /workflow with
    // no query param drops the user into a different project than they left.
    if (targetProjectId === null) {
      const remembered = projectStore.getLastActiveProjectId?.();
      if (remembered) {
        await projectStore.fetchProjects();
        const stillExists = projectStore.projects.some((p) => p.id === remembered);
        if (stillExists) {
          targetProjectId = remembered;
        }
      }
    }

    if (targetProjectId === null) {
      if (projectStore.projects.length === 0) {
        await projectStore.fetchProjects();
      }
      targetProjectId = projectStore.recentProjects[0]?.id ?? null;
    }

    if (targetProjectId === null) {
      const project = await projectStore.createProject({
        name: "My Project",
        description: "Default project for workflow sheets",
      });
      targetProjectId = project?.id ?? null;
    }

    if (targetProjectId === null) {
      throw new Error("Unable to create or select a project for workflow sheets");
    }

    await projectStore.selectProject(targetProjectId);
    if (projectStore.currentProjectId !== targetProjectId) {
      projectSelectionUnavailable.value = true;
      return;
    }
    const accountAtLoad = [authStore.user?.id, authStore.sessionRevision];
    await workbookStore.loadSheets(targetProjectId);
    // Actor hydration can reset both stores during the first load. Retry that
    // known invalidation once; never accept an abandoned load as an empty graph.
    if (workbookStore.projectId !== targetProjectId && projectStore.currentProjectId === targetProjectId &&
        accountAtLoad[0] === authStore.user?.id && accountAtLoad[1] !== authStore.sessionRevision) {
      await workbookStore.loadSheets(targetProjectId);
    }
    if (workbookStore.projectId !== targetProjectId ||
        (workbookStore.activeSheet?.kind !== "trial" && workbookStore.activeSheet && workflowStore.workflowId !== workbookStore.activeSheet.workflowId)) {
      throw new Error("Workbook loading was interrupted by a workspace change. Reload the workbook to retry.");
    }
    if (respectDeepLink && route.query.workflow_id !== undefined) {
      const requestedId = Number(route.query.workflow_id);
      const requestedIndex = workbookStore.sheets.findIndex(sheet => sheet.workflowId === requestedId);
      if (!Number.isSafeInteger(requestedId) || requestedIndex < 0) {
        throw new Error("The requested workflow is not available in this project.");
      }
      await workbookStore.switchSheet(requestedIndex);
    }
    restoreWorkflowDraftSnapshot();
    resetCanvasUi();
    restoreNodeOutputsForActiveSheet();

  } catch (err: unknown) {
    const message = getErrorMessage(err, "Unable to load workflow sheets");
    workbookLoadError.value = message;
    console.error("[WorkflowBuilder] Workbook load failed:", err);
    toast.add({
      severity: "error",
      summary: "Workbook Load Failed",
      detail: message,
      life: 5000,
    });
  }
};

let workbookReadyForProjectSwitches = false;
const projectWorkbookLoads = useScopedRequest(
  () => [authStore.user?.id, authStore.sessionRevision, projectStore.currentProjectId],
);

watch(
  () => [projectStore.currentProjectId, authStore.user?.id, authStore.sessionRevision] as const,
  async ([projectId]) => {
    if (
      !workbookReadyForProjectSwitches ||
      projectId === null ||
      projectId === workbookStore.projectId
    ) {
      return;
    }

    const request = projectWorkbookLoads.begin();
    workbookLoadError.value = "";
    clearPendingAutosave();
    clearPendingAutoExecute();
    resetDialogOpenedSheetUi();
    workflowStore.clearWorkflow();

    try {
      if (Number(route.query.project_id) !== projectId) {
        const query: typeof route.query = { ...route.query, project_id: String(projectId) };
        for (const key of ["project", "workflow_id", "selection", "fromDataSelection", "addNode"]) delete query[key];
        await router.replace({ path: route.path, query });
        if (!request.isCurrent()) return;
      }
      await workbookStore.loadSheets(projectId);
      if (
        !request.isCurrent() ||
        projectStore.currentProjectId !== projectId
      ) {
        return;
      }
      try {
        await experimentStore.fetchExperiments(projectId);
      } catch {
        if (!request.isCurrent()) return;
        console.warn("Failed to load experiments for selected workflow project");
      }
      if (!request.isCurrent()) return;
      projectSelectionUnavailable.value = false;
      restoreWorkflowDraftSnapshot();
      restoreNodeOutputsForActiveSheet();
    } catch (err: unknown) {
      if (!request.isCurrent()) return;
      const message = getErrorMessage(err, "Unable to load workflow sheets");
      workbookLoadError.value = message;
      console.error("[WorkflowBuilder] Project workbook load failed:", err);
      toast.add({
        severity: "error",
        summary: "Workbook Load Failed",
        detail: message,
        life: 5000,
      });
    }
  },
);

const exportingPng = ref(false);
const exportSheetPng = async (index: number) => {
  if (exportingPng.value) return;
  const sheet = workbookStore.sheets[index];
  if (!sheet || sheet.kind === "trial") return;
  exportingPng.value = true;
  try {
    if (index !== workbookStore.activeIndex) await switchWorkbookSheet(index);
    await nextTick();
    if (workbookStore.activeSheet?.workflowId !== sheet.workflowId || !canvasRef.value) {
      throw new Error("Open this workflow sheet before exporting its canvas.");
    }
    await canvasRef.value.exportPng(sheet.name);
    toast.add({ severity: "success", summary: "Canvas exported", detail: "PNG download started.", life: 3000 });
  } catch (error) {
    toast.add({ severity: "error", summary: "PNG export failed", detail: error instanceof Error ? error.message : String(error), life: 5000 });
  } finally { exportingPng.value = false; }
};

const switchWorkbookSheet = async (index: number) => {
  if (isBatchExecuting.value) {
    toast.add({
      severity: "info",
      summary: "Workbook Running",
      detail: "Wait for the workbook run to finish before switching sheets.",
      life: 2500,
    });
    return;
  }

  // Capture dirtiness + previous sheet name before the switch — switchSheet()
  // autosaves silently with createVersion=false, so without this the user would
  // see no feedback that their edits were persisted before navigation.
  const wasDirty = workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null;
  const previousSheetName = workbookStore.activeSheet?.name ?? "previous sheet";
  clearPendingAutosave();

  // Cache current outputs before switching
  if (workbookStore.activeSheet && workbookStore.activeSheet.kind !== "trial") {
    workbookStore.activeSheet.nodeOutputsCache = new Map(nodeOutputs.value);
  }

  try {
    await workbookStore.switchSheet(index);
    restoreWorkflowDraftSnapshot();
    if (workbookStore.activeSheet?.kind !== "trial") {
      resetCanvasUi();
      restoreNodeOutputsForActiveSheet();

      const lastSelectedId = workbookStore.activeSheet?.lastSelectedNodeId;
      if (lastSelectedId) {
        const restoredNode = nodes.value.find((n) => n.id === lastSelectedId);
        if (restoredNode) {
          selectedNode.value = restoredNode;
        }
      }
    }
    if (wasDirty) {
      toast.add({
        severity: "success",
        summary: "Auto-saved",
        detail: `Saved "${previousSheetName}" before switching`,
        life: 2000,
      });
    }
    const nextQuery = activeWorkflowQuery(
      route.query,
      workbookStore.projectId,
      workbookStore.activeSheet?.workflowId ?? null,
    );
    if (nextQuery) {
      try {
        await router.replace({ path: route.path, query: nextQuery });
      } catch {
        toast.add({
          severity: "warn",
          summary: "Workflow Link Not Updated",
          detail: "The sheet changed, but this URL may still open the previous sheet after a reload.",
          life: 5000,
        });
      }
    }
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Switch Failed",
      detail: getErrorMessage(err, "Unable to switch sheets"),
      life: 4000,
    });
  }
};

const addWorkbookSheet = async () => {
  try {
    await workbookStore.addSheet();
    resetCanvasUi();
    const query = activeWorkflowQuery(route.query, workbookStore.projectId, workbookStore.activeSheet?.workflowId ?? null);
    if (query) await router.replace({ query });
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Add Sheet Failed",
      detail: getErrorMessage(err, "Unable to add sheet"),
      life: 4000,
    });
  }
};

const duplicateWorkbookSheet = async (workflowId: number) => {
  try {
    await workbookStore.duplicateSheet(workflowId);
    resetCanvasUi();
    const query = activeWorkflowQuery(route.query, workbookStore.projectId, workbookStore.activeSheet?.workflowId ?? null);
    if (query) await router.replace({ query });
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Duplicate Failed",
      detail: getErrorMessage(err, "Unable to duplicate sheet"),
      life: 4000,
    });
  }
};

const renameWorkbookSheet = async (workflowId: number, name: string) => {
  try {
    await workbookStore.renameSheet(workflowId, name);
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Rename Failed",
      detail: getErrorMessage(err, "Unable to rename sheet"),
      life: 4000,
    });
  }
};

const colorWorkbookSheet = async (workflowId: number, color: string | null) => {
  try {
    await workbookStore.setSheetColor(workflowId, color);
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Color Failed",
      detail: getErrorMessage(err, "Unable to update sheet color"),
      life: 4000,
    });
  }
};

const reorderWorkbookSheets = async (orderedIds: number[]) => {
  try {
    await workbookStore.reorderSheets(orderedIds);
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Reorder Failed",
      detail: getErrorMessage(err, "Unable to reorder sheets"),
      life: 4000,
    });
  }
};

const deleteWorkbookSheet = async (workflowId: number) => {
  try {
    await workbookStore.deleteSheet(workflowId);
    resetCanvasUi();
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Delete Failed",
      detail: getErrorMessage(err, "Unable to delete sheet"),
      life: 4000,
    });
  }
};

const openTrialTab = async (nodeData: any) => {
  const sourceWorkflowId = workflowStore.workflowId;
  if (sourceWorkflowId === null) {
    toast.add({
      severity: "error",
      summary: "Trial Unavailable",
      detail: "Save or load a workflow before opening a trial sheet",
      life: 4000,
    });
    return;
  }
  try {
    await workbookStore.openTrialTab(
      { ...nodeData, ownerId: trialOwnerId },
      sourceWorkflowId,
      workbookStore.activeSheet?.tabColor ?? null,
    );
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Trial Failed",
      detail: getErrorMessage(err, "Unable to open trial sheet"),
      life: 4000,
    });
  }
};

const closeActiveTrialTab = async () => {
  const trialId = workbookStore.activeTrialSheet?.trialId;
  if (!trialId) return;

  // Capture the selected node ID before closing so we can re-anchor it to the
  // freshly-loaded nodes array that loadWorkflow sets on closeTrialTab.
  const prevNodeId = selectedNode.value?.id ?? null;
  await workbookStore.closeTrialTab(trialId);

  // After closeTrialTab, the workflow store reloads the source workflow and
  // replaces nodes.value with a new array. Re-find the node by ID so the
  // inspector holds a live reference and re-shows immediately.
  if (prevNodeId && inspectorOpen.value) {
    const restoredNode = nodes.value.find((n) => n.id === prevNodeId) ?? null;
    selectedNode.value = restoredNode;
  }
};

const trialSaveScope = useScopedRequest(
  () => [authStore.user?.id, authStore.sessionRevision, projectStore.currentProjectId, workflowStore.workflowId],
);
const applyingTrial = ref(false);
const saveTrialParams = async (
  nodeId: string, params: Record<string, unknown>, execute = false, closeTrial = true,
) => {
  if (applyingTrial.value) return;
  const request = trialSaveScope.begin();
  const trialId = workbookStore.activeTrialSheet?.trialId;
  const sourceWorkflowId = workflowStore.workflowId;
  if (closeTrial && (!trialId || workbookStore.activeTrialSheet?.sourceWorkflowId !== sourceWorkflowId)) return;
  applyingTrial.value = true;
  try {
    workflowStore.updateNode(nodeId, { params });
    const intendedGraph = workflowDraftSignature(workflowStore);
    if (workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null) {
      await workflowStore.saveWorkflow({ createVersion: false });
    }
    if (!request.isCurrent() || (closeTrial && workbookStore.activeTrialSheet?.trialId !== trialId)) return;
    if (workflowStore.hasUnsavedChanges) throw new Error("Settings have not been saved. Review the draft and try again.");
    if (closeTrial) await closeActiveTrialTab();
    if (!request.isCurrent() || workflowStore.workflowId !== sourceWorkflowId) return;
    if (workflowDraftSignature(workflowStore) !== intendedGraph) {
      throw new Error("The workflow changed while applying the trial. Review its current settings before running.");
    }
    if (execute) {
      // Trial outputs are previews, not retained run evidence. Re-enter the
      // normal node execution path so canvas, Inspector and Runs agree.
      const result = await workflowStore.executeNode(nodeId);
      if (!request.isCurrent()) return;
      if (result.error || result.status === "error") {
        throw new Error(result.error || "Node execution failed");
      }
    }
    toast.add({
      severity: "success",
      summary: "Saved",
      detail: execute ? "Settings and results updated in the workflow" : "Settings applied to the workflow",
      life: 1500,
    });
  } catch (err: unknown) {
    if (!request.isCurrent()) return;
    toast.add({
      severity: "error",
      summary: "Apply Trial Failed",
      detail: getErrorMessage(err, "Unable to save trial settings"),
      life: 4000,
    });
  } finally {
    applyingTrial.value = false;
  }
};

const exportToPython = async () => {
  try {
    const pythonCode = await workflowStore.exportToPython();

    downloadText(
      pythonCode,
      `${workflowStore.workflowName.replace(/\s+/g, "_").toLowerCase()}.py`,
      "text/plain",
    );

    toast.add({
      severity: "success",
      summary: "Exported",
      detail: "Workflow Python script downloaded",
      life: 2000,
    });
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Export Failed",
      detail: getErrorMessage(
        err,
        "Export failed — check that the workflow is saved and the backend is running",
      ),
      life: 5000,
    });
  }
};

const exportToNotebook = async () => {
  try {
    const notebook = await workflowStore.exportToNotebook();
    const content = JSON.stringify(notebook, null, 1);
    const safeName = workflowStore.workflowName.replace(/\s+/g, "_").toLowerCase();
    downloadText(content, `${safeName}_workflow.ipynb`, "application/x-ipynb+json");

    toast.add({
      severity: "success",
      summary: "Exported",
      detail: "Jupyter notebook downloaded",
      life: 2000,
    });
  } catch (err: unknown) {
    toast.add({
      severity: "error",
      summary: "Export Failed",
      detail: getErrorMessage(err, "Could not generate notebook"),
      life: 3000,
    });
  }
};

const downloadZip = async () => {
  try {
    await workflowStore.downloadExport("zip");
    toast.add({
      severity: "success",
      summary: "Export",
      detail: "Zip bundle downloaded",
      life: 3000,
    });
  } catch (err: any) {
    toast.add({
      severity: "error",
      summary: "Export Failed",
      detail: getErrorMessage(err, "Failed to download zip bundle"),
      life: 5000,
    });
  }
};

const exportProjectArchive = async () => {
  const projectId = projectStore.currentProjectId;
  if (projectId == null) {
    toast.add({ severity: "error", summary: "Export Failed", detail: "Select a project before exporting.", life: 5000 });
    return;
  }
  await projectStore.exportProject(projectId);
  if (projectStore.error) {
    toast.add({ severity: "error", summary: "Export Failed", detail: projectStore.error, life: 5000 });
  } else if (projectStore.lastExportOmittedModels > 0) {
    toast.add({ severity: "warn", summary: "Partial project package exported", detail: `${projectStore.lastExportOmittedModels} saved model(s) had no portable link to their training data and were omitted. The sheet remains, but workflows using those models may need retraining.`, life: 9000 });
  } else {
    toast.add({ severity: "success", summary: "Project package exported", life: 4000 });
  }
};

const exportMenuItems = computed(() => [
  {
    label: "Project package (.sherpa)",
    icon: "pi pi-download",
    command: exportProjectArchive,
  },
  { separator: true },
  ...(workflowStore.hasFoldValidationPlan
    ? [{ label: "Code export unavailable — fold validation", disabled: true }]
    : []),
  {
    label: "Workflow Python (.py)",
    icon: "pi pi-file",
    disabled: workflowStore.hasFoldValidationPlan,
    command: exportToPython,
  },
  {
    label: "Jupyter Notebook (.ipynb)",
    icon: "pi pi-book",
    disabled: workflowStore.hasFoldValidationPlan,
    command: exportToNotebook,
  },
  {
    separator: true,
  },
  {
    label: "Download Bundle (.zip)",
    icon: "pi pi-box",
    disabled: workflowStore.hasFoldValidationPlan,
    command: downloadZip,
  },
]);

const saveActionDisabled = computed(() =>
  isTrialTabActive.value || isManagedCandidateAuthority.value || retainedReadOnly.value
  || !hasChanges.value || workflowParameterErrors.value.length > 0
);

const openRunHistory = () => {
  void router.push({ path: "/runs", query: { project: projectStore.currentProjectId, tab: "run_history" } });
};

const workflowIdentity = computed(() => {
  if (workflowContextLoading.value) return undefined;
  const count = nodes.value.length;
  return [
    !pendingDataSelection.value ? portfolioName.value : null,
    `${count} step${count === 1 ? "" : "s"}`,
    lastExecutionTime.value ? `Last run ${lastExecutionTime.value}` : null,
  ].filter(Boolean).join(" · ");
});
const runPending = computed(() => Boolean(
  isExecuting.value || isBatchExecuting.value || workflowStore.isExecuting || contextualRunning.value,
));
const sheetReady = computed(() => !workflowContextLoading.value && !workbookLoadError.value
  && workbookStore.projectId === projectStore.currentProjectId
  && workbookStore.activeSheet?.workflowId === workflowStore.workflowId);
const inspectableRun = computed(() => {
  const id = workflowStore.restoredRunId;
  if (!id || !sheetReady.value || runPending.value || isTrialTabActive.value ||
      workflowStore.isWorkflowStale || workflowStore.restoredDefinitionUnverified) return null;
  return { path: `/runs/${id}`, query: { project: projectStore.currentProjectId, tab: "inspect" } };
});
const runDisabled = computed(() => Boolean(
  workflowRunAction.value?.disabled || !sheetReady.value || isTrialTabActive.value
  || isManagedCandidateAuthority.value || retainedReadOnly.value || pendingDataSelection.value
  || !nodes.value.length || workflowParameterErrors.value.length || runPending.value,
));

const actionMenuItems = computed(() => [
  { label: "Rename", icon: "pi pi-pencil", command: () => sheetTabs.value?.renameActive(),
    disabled: !workbookStore.activeSheet || isTrialTabActive.value || retainedReadOnly.value || isExecuting.value },
  ...(pendingRecoveryDraft.value ? [
    { label: "Restore draft", icon: "pi pi-history", command: applyRecoveryDraft },
    { label: "Keep saved workflow", icon: "pi pi-check", command: discardRecoveryDraft },
  ] : []),
  ...(recentlyDeletedSnapshot.value ? [{ label: "Undo delete", icon: "pi pi-undo", command: restoreDeletedNodes }] : []),
  { label: "Reload workbook", icon: "pi pi-refresh", disabled: hasChanges.value || isExecuting.value || isBatchExecuting.value, command: () => initializeWorkbook(false) },

  ...(workflowStore.workflowExcludedCount ? [{ label: `Restore all (${workflowStore.workflowExcludedCount} excluded)`,
    icon: "pi pi-undo", disabled: isExecuting.value || retainedReadOnly.value, command: () => workflowStore.restoreWorkflowObservations() }] : []),
  {
    label: "Analysis Starter",
    icon: "pi pi-sparkles",
    disabled:
      isTrialTabActive.value || (pendingDataSelection.value && !dataSelectionReceipt.value),
    command: openTemplatePicker,
  },
  {
    label: "Save",
    icon: "pi pi-save",
    disabled: saveActionDisabled.value,
    loading: autosaveStatus.value === "saving",
    command: () => triggerAutosave(),
  },
  {
    label: "Review Workflow",
    icon: "pi pi-list",
    disabled: workflowContextLoading.value || !nodes.value.length,
    command: () => { workflowReviewVisible.value = true; },
  },
  {
    label: "Version history…",
    icon: "pi pi-history",
    disabled: isTrialTabActive.value || workflowStore.workflowId === null,
    command: () => {
      versionHistoryVisible.value = true;
    },
  },
  {
    separator: true,
  },
  {
    label: "Export",
    icon: "pi pi-download",
    disabled: isTrialTabActive.value || retainedReadOnly.value,
    items: exportMenuItems.value,
  },
  ...(!["demo", "pro"].includes(appConfig.value?.siteProfile || "")
    && (appConfig.value?.audit?.localQuery || appConfig.value?.audit?.fullPipeline) ? [{
    label: "Audit",
    icon: "pi pi-shield",
    disabled: isTrialTabActive.value || workflowStore.workflowId === null,
    command: openWorkflowAudit,
  }] : []),
]);

const openWorkflowAudit = () => {
  if (workflowStore.workflowId === null || ["demo", "pro"].includes(appConfig.value?.siteProfile || "")
    || !(appConfig.value?.audit?.localQuery || appConfig.value?.audit?.fullPipeline)) return;
  void router.push({
    path: "/audit",
    query: {
      scope_type: "Workflow",
      scope_id: String(workflowStore.workflowId),
      target_type: "Workflow",
      target_id: String(workflowStore.workflowId),
    },
  });
};

const copyWorkflowIntegrity = async (hash: string) => {
  try {
    await navigator.clipboard.writeText(hash);
    toast.add({
      severity: "success",
      summary: "Integrity SHA Copied",
      detail: hash,
      life: 2500,
    });
  } catch {
    toast.add({
      severity: "error",
      summary: "Copy Failed",
      detail: "The workflow integrity SHA could not be copied.",
      life: 3500,
    });
  }
};

// Auto-execute toggle handler
const onAutoExecuteChange = () => {
  if (isManagedCandidateAuthority.value || hasExpensiveAutoExecuteNodes.value) {
    autoExecute.value = false;
    return;
  }
  toast.add({
    severity: "info",
    summary: autoExecute.value ? "Auto-Execute Enabled" : "Auto-Execute Disabled",
    detail: autoExecute.value
      ? "Workflow will automatically execute when nodes connect or parameters change"
      : "Manual execution mode - click Run to start",
    life: 3000,
  });

  // Mark as having unsaved changes
  workflowStore.hasUnsavedChanges = true;
};

const scheduleAutoExecute = (delayMs: number) => {
  if (
    !autoExecute.value ||
    hasExpensiveAutoExecuteNodes.value ||
    isManagedCandidateAuthority.value ||
    pendingDataSelection.value ||
    isExecuting.value ||
    isBatchExecuting.value ||
    workflowParameterErrors.value.length > 0
  )
    return;
  clearPendingAutoExecute();
  autoExecuteTimer.value = window.setTimeout(() => {
    autoExecuteTimer.value = null;
    void executeWorkflow();
  }, delayMs);
};

const focusFirstWorkflowParameterError = (): boolean => {
  const parameterError = workflowParameterErrors.value[0];
  if (!parameterError) return false;
  selectedNode.value =
    workflowStore.nodes.find((node) => node.id === parameterError.nodeId) ?? selectedNode.value;
  inspectorOpen.value = true;
  toast.add({
    severity: "warn",
    summary: "Fix Workflow Parameters",
    detail: `${parameterError.nodeId}: ${parameterError.message}`,
    life: 4000,
  });
  return true;
};

const onRunClick = async () => {
  if (pendingDataSelection.value) {
    toast.add({
      severity: "info",
      summary: "Data selection is waiting for a sheet",
      detail: "Choose an Analysis Starter to bind the selected dataset, views, target, and groups.",
      life: 4500,
    });
    return;
  }
  if (focusFirstWorkflowParameterError()) return;
  if (runDisabled.value) return;
  clearPendingAutoExecute();
  if (workflowRunAction.value) {
    await executeContextualAction(workflowRunAction.value.key);
    return;
  }
  if (runAllSheets.value) {
    await executeWorkbook();
  } else {
    await executeWorkflow();
  }
};



const executeWorkbook = async () => {
  if (workbookStore.sheets.length === 0) return;

  isBatchExecuting.value = true;
  const failures: string[] = [];
  let completed = 0;
  try {
    if (workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null) {
      await workflowStore.saveWorkflow({ createVersion: false });
    }

    const workflowSheets = workbookStore.sheets.filter(
      (sheet) => sheet.kind !== "trial" && sheet.purpose === "analysis",
    );
    toast.add({
      severity: "info",
      summary: "Running Workbook",
      detail: `Executing ${workflowSheets.length} sheets in the background...`,
      life: 3000,
    });

    for (const sheet of workflowSheets) {
      try {
        if (sheet.workflowId === workflowStore.workflowId) {
          await executeWorkflow();
        } else {
          await workflowStore.executeStoredWorkflow(sheet.workflowId);
        }
        completed += 1;
      } catch {
        failures.push(sheet.name);
        toast.add({
          severity: "error",
          summary: continueWorkbookOnError.value ? "Sheet Run Failed" : "Workbook Run Failed",
          detail: `Failed on sheet "${sheet.name}"`,
          life: 5000,
        });
        if (!continueWorkbookOnError.value) {
          break;
        }
      }
    }

    if (failures.length > 0) {
      toast.add({
        severity: continueWorkbookOnError.value ? "warn" : "error",
        summary: continueWorkbookOnError.value
          ? "Workbook Complete With Errors"
          : "Workbook Stopped",
        detail: `${completed} succeeded, ${failures.length} failed: ${failures.join(", ")}`,
        life: 6000,
      });
    } else {
      toast.add({
        severity: "success",
        summary: "Workbook Complete",
        detail: `${completed} sheet${completed === 1 ? "" : "s"} executed successfully.`,
        life: 3000,
      });
    }
  } finally {
    isBatchExecuting.value = false;
  }
};

// Execute workflow via backend API
const executeWorkflow = async () => {
  if (isManagedCandidateAuthority.value || pendingDataSelection.value) return;
  if (focusFirstWorkflowParameterError()) return;
  isExecuting.value = true;

  try {
    // An explicit retry starts a new notification cycle. The watcher and
    // this attempt's validation error still share a single notification.
    notifiedWarnings.clear();
    // Execute via backend DAG executor
    const executingProject = projectStore.currentProjectId;
    const response = await workflowStore.executeWorkflow({});
    void provenanceStore.refreshAfterRun(executingProject);

    // The run-results watcher owns outputs/cache from the accepted store snapshot.
    executionCount.value++;
    lastExecutionTime.value = new Date().toLocaleTimeString();

    if (response.error) {
      toast.add({
        severity: "warn",
        summary: "Execution Completed with Warnings",
        detail: response.error,
        life: 4000,
      });
    } else {
      toast.add({
        severity: "success",
        summary: "Execution Complete",
        detail: `Workflow executed successfully (status: ${response.status})`,
        life: 2000,
      });
    }
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    if (error instanceof WorkflowValidationError) {
      // The preflight watcher may already have delivered this same refusal.
      // Keep one notification and do not label an unstarted run as failed.
      notifyWorkflowWarnings([...workflowStore.workflowWarnings, ...error.messages]);
      return;
    }
    const message = getErrorMessage(error);
    toast.add({
      severity: "error",
      summary: "Execution Failed",
      detail: message,
      life: 4000,
    });
  } finally {
    isExecuting.value = false;
  }
};

// Event handlers
// An empty project has no sheet. The first step creates one; quick clicks share it.
let firstSheet: Promise<unknown> | null = null;
const ensureSheet = async (): Promise<boolean> => {
  if (workbookStore.activeSheet) return true;
  if (workbookStore.projectId === null || workbookStore.isLoading) return false;
  try {
    firstSheet ??= workbookStore.addSheet().finally(() => { firstSheet = null; });
    await firstSheet;
  } catch (err: unknown) {
    toast.add({ severity: "error", summary: "Add Sheet Failed", detail: getErrorMessage(err, "Unable to add sheet"), life: 4000 });
    return false;
  }
  return workbookStore.activeSheet !== null;
};

const onAddNode = async (nodeType: string) => {
  if (!(await ensureSheet())) return;
  const newNode: WorkflowNode = {
    id: createNodeId(nodeType),
    type: nodeType,
    ...(canvasRef.value?.insertionPoint?.() ?? { x: 100, y: 100 }),
    params: getDefaultParams(nodeType),
  };
  workflowStore.addNode(newNode);
  selectedNode.value = newNode;
  void nextTick(() => canvasRef.value?.centerNode?.(newNode.id));
};

const getDefaultParams = (nodeType: string): ParamsMap => {
  const defaults: ParamsMap = {};
  for (const parameter of workflowStore.getNodeMetadata(nodeType)?.parameters ?? []) {
    if (parameter.default != null) {
      defaults[parameter.name] = JSON.parse(JSON.stringify(parameter.default));
    }
  }
  return defaults;
};

const onNodesUpdate = (updatedNodes: WorkflowNode[]) => {
  workflowStore.setNodes(updatedNodes);
};

const onEdgesUpdate = (updatedEdges: WorkflowEdge[]) => {
  workflowStore.setEdges(updatedEdges);
};

const onNodeSelect = (node: WorkflowNode | null) => {
  selectedNode.value = node;
  if (workbookStore.activeSheet?.workflowId) {
    workbookStore.setLastSelectedNodeId(workbookStore.activeSheet.workflowId, node?.id || null);
  }
  inspectorOpen.value = !!node;
};

const onCloseInspector = () => {
  inspectorOpen.value = false;
};

// Pointer selection must not recenter the canvas under an active drag.
// Adding a node explicitly reveals it through onAddNode instead.

const onNodeConnect = (connection: {
  from: string;
  to: string;
  fromPort?: string;
  toPort?: string;
}) => {
  workflowStore.addEdge(connection);

  // Auto-execute if enabled
  scheduleAutoExecute(500);
};

const onConnectionError = (errorMessage: string) => {
  toast.add({
    severity: "error",
    summary: "Invalid Connection",
    detail: errorMessage,
    life: 4000,
  });
};

const stableStringify = (value: unknown): string => {
  if (Array.isArray(value)) {
    return `[${value.map((item) => stableStringify(item)).join(",")}]`;
  }
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    return `{${Object.keys(record)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${stableStringify(record[key])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value);
};

const stripUndefinedAndDefaultParams = (nodeType: string, params: ParamsMap): ParamsMap => {
  const metadataDefaults: ParamsMap = {};
  const metadata = workflowStore.getNodeMetadata(nodeType);
  for (const param of metadata?.parameters || []) {
    if (param.default !== undefined) {
      metadataDefaults[param.name] = param.default;
    }
  }
  const defaults = { ...getDefaultParams(nodeType), ...metadataDefaults };
  const normalized: ParamsMap = {};
  for (const [key, value] of Object.entries(params || {})) {
    if (value === undefined) {
      continue;
    }
    if (
      Object.prototype.hasOwnProperty.call(defaults, key) &&
      stableStringify(value) === stableStringify(defaults[key])
    ) {
      continue;
    }
    normalized[key] = value;
  }
  return normalized;
};

const onUpdateParams = (nodeId: string, params: ParamsMap) => {
  const node = workflowStore.nodes.find((candidate) => candidate.id === nodeId);
  if (!node) {
    return;
  }
  const previous = stripUndefinedAndDefaultParams(node.type, node.params || {});
  const next = stripUndefinedAndDefaultParams(node.type, params || {});
  if (stableStringify(previous) === stableStringify(next)) {
    return;
  }

  workflowStore.updateNode(nodeId, { params });

  // Auto-execute if enabled (with longer debounce for parameter changes)
  scheduleAutoExecute(1000);
};

const onExecuteNode = async (nodeId: string) => {
  if (isManagedCandidateAuthority.value || pendingDataSelection.value) return;
  const node = nodes.value.find((n) => n.id === nodeId);
  if (!node) return;

  try {
    // Execute single node via backend
    const response = await workflowStore.executeNode(nodeId, {});

    // The run-results watcher replaces all outputs/cache, including partial runs.

    if (response.error) {
      toast.add({
        severity: "warn",
        summary: "Node Completed with Warning",
        detail: response.error,
        life: 3000,
      });
    } else {
      toast.add({
        severity: "success",
        summary: "Node Executed",
        detail: `${node.type} completed`,
        life: 2000,
      });
    }
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    const message = getErrorMessage(error);
    toast.add({
      severity: "error",
      summary: "Node Failed",
      detail: message,
      life: 3000,
    });
  }
};

const onDeleteNode = (nodeId: string) => {
  deleteNodesById(new Set([nodeId]));
};
</script>

<style scoped>
.retained-workspace { overflow: auto; padding: 1rem; width: 100%; }


/*
  Page-level chrome adopts the canonical Zen vocabulary used on Project /
  Dashboard / Data / Models: 0.9375rem base font, 1.75rem h1 at weight 500,
  hairline section dividers, restrained accent. The dark slate background
  was removed so the workflow page reads as part of the same app surface
  as everything else. The canvas, Add-Nodes toolbar, sheet tabs, and
  inspector live in their own components and own their internal styling.
*/

.workflow-builder-content :deep(.responsive-header-actions),
.workflow-builder-content :deep(.responsive-header-actions__primary),
.workflow-builder-content :deep(.responsive-header-actions__after) {
  gap: 12px;
}

.workflow-builder-content {
  display: flex;
  flex-direction: column;
  padding: 0 1rem;
  color: var(--text-color);
  font-size: 0.9375rem;
  line-height: 1.5;
}

:global(.content:has(.workflow-builder-content)) {
  background: var(--workspace-background);
}

.section-title-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-width: 0;
}



.workflow-meta-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  background: color-mix(in srgb, var(--ss-success) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--ss-success) 30%, transparent);
  border-radius: 4px;
  font-family: "JetBrains Mono", "Fira Code", monospace;
  font-size: 0.75rem;
  color: var(--ss-panel-success);
  cursor: help;
  max-width: 18rem;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: middle;
  white-space: nowrap;
}

.workflow-run-notice {
  margin: 0.375rem 0;
  padding: 0.375rem 0.625rem;
  border-inline-start: 3px solid var(--surface-border);
  overflow-wrap: anywhere;
}

.workflow-run-notice--changed {
  border-inline-start-color: var(--ss-warning);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  flex-wrap: nowrap;
  min-width: 0;
}

.toolbar-action-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: nowrap;
}

.header-actions :deep(.toolbar-action-btn.p-button) {
  width: 108px;
}

.header-actions :deep(.toolbar-action-btn.p-button) {
  height: 34px;
  font-size: 0.8rem;
  font-weight: 500;
  padding: 0 10px;
  border-radius: 6px;
  background: var(--ss-panel-raised);
  border: 1px solid var(--ss-panel-border);
  color: var(--ss-panel-secondary);
  white-space: nowrap;
  box-sizing: border-box;
}

.header-actions :deep(.toolbar-action-btn.p-button) {
  justify-content: center;
}

.header-actions :deep(.toolbar-actions-menu-btn.p-button) {
  display: none;
}

.workflow-builder-content :deep(.toolbar-settings-btn.p-button) {
  width: 2.25rem;
  min-height: 2.25rem;
  padding: 0;
}

.header-actions :deep(.toolbar-action-btn.p-button:hover:not(:disabled)) {
  background: var(--ss-panel-border);
  border-color: var(--ss-border-strong);
  color: var(--ss-panel-text);
}

.header-actions :deep(.toolbar-action-btn.p-button:disabled) {
  opacity: 0.45;
}

.autosave-indicator {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: color-mix(in srgb, var(--ss-success) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--ss-success) 30%, transparent);
  border-radius: 6px;
  color: var(--ss-success-strong);
  font-size: 0.75rem;
  font-weight: 500;
}

.autosave-indicator-error {
  background: color-mix(in srgb, var(--ss-danger) 14%, transparent);
  border-color: color-mix(in srgb, var(--ss-danger) 35%, transparent);
  color: var(--ss-danger-strong);
}

.toolbar-state-control {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  border: 1px solid var(--ss-panel-border);
  background: var(--ss-panel-inset);
  color: var(--ss-panel-secondary);
  font-size: 0.82rem;
  font-weight: 500;
}

.toolbar-state-control span {
  user-select: none;
}

.toolbar-state-control :deep(.p-checkbox) {
  width: 18px;
  height: 18px;
}

.toolbar-state-control :deep(.p-checkbox-box) {
  border-color: var(--ss-border-strong);
  background: var(--ss-panel-inset);
}

.toolbar-state-control :deep(.p-checkbox.p-highlight .p-checkbox-box) {
  border-color: var(--ss-action-border);
  background: var(--ss-action);
}

.settings-panel-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 8px 4px;
}

.toolbar-settings-note {
  max-width: 240px;
  color: var(--ss-text-muted);
  font-size: 0.78rem;
  line-height: 1.35;
}

.execution-banner {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.5rem 0;
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  border-bottom: 1px solid var(--surface-border);
  margin-bottom: 1rem;
}

.execution-banner i {
  color: var(--primary-color);
  font-size: 0.95rem;
}

.execution-time {
  margin-left: auto;
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}

.node-undo-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.5rem 0;
  color: var(--text-color);
  font-size: 0.875rem;
  border-bottom: 1px solid var(--surface-border);
  margin-bottom: 1rem;
}

.workflow-workspace {
  display: grid;
  --inspector-min: 320px;
  grid-template-columns: 200px 1fr;
  gap: 16px;
  flex: 1;
  align-items: stretch;
}

/* All direct grid children must be able to shrink below their content's intrinsic width. */
.workflow-workspace > * {
  min-width: 0;
}

/* Three-column layout when inspector is open */
.workflow-workspace.inspector-open {
  grid-template-columns: 200px 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
}

/* The canonical catalog carries complete scientific detail and therefore
   expands deliberately; the compact Add palette retains its 200px column. */
.workflow-workspace.catalog-open:not(.toolbar-collapsed) {
  grid-template-columns: minmax(360px, 34vw) 1fr;
}

.workflow-workspace.catalog-open.inspector-open:not(.toolbar-collapsed) {
  grid-template-columns: minmax(340px, 30vw) 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
}

/* Collapsed toolbar: shrink the left column to just the chevron strip. */
.workflow-workspace.toolbar-collapsed {
  grid-template-columns: 44px 1fr;
}

.workflow-workspace.toolbar-collapsed.inspector-open {
  grid-template-columns: 44px 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
}

/* Trial active: canvas-stack is the only visible item — collapse to a single
   column so the canvas fills the full width without a 0px ghost column. */
.workflow-workspace.trial-active,
.workflow-workspace.trial-active.inspector-open,
.workflow-workspace.trial-active.toolbar-collapsed,
.workflow-workspace.trial-active.toolbar-collapsed.inspector-open {
  grid-template-columns: 1fr;
}

/* Remove hidden items from the grid flow entirely during a trial tab.
   display:none takes the item out of the grid; the canvas-stack then
   occupies the single 1fr column with no leftover ghost space. */
.trial-hidden {
  display: none !important;
}

.canvas-stack {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.canvas-container {
  background: var(--ss-panel);
  border-radius: 8px;
  border: 1px solid var(--ss-panel-border);
  overflow: hidden;
  position: relative;
  display: flex;
  min-width: 0;
}

.canvas-container.with-sheet-tabs {
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}

.sheet-tabs-skeleton {
  display: flex;
  align-items: flex-end;
  gap: 0.25rem;
  background: var(--ss-panel);
  border: 1px solid var(--ss-panel-border);
  border-bottom: 0;
  border-radius: 8px 8px 0 0;
  min-height: 40px;
  padding: 0.35rem 0.5rem 0;
}

.skeleton-tab {
  background: linear-gradient(90deg, var(--ss-panel-raised) 0%, var(--ss-panel-border) 50%, var(--ss-panel-raised) 100%);
  background-size: 200% 100%;
  border-radius: 6px 6px 0 0;
  height: 30px;
  margin-bottom: 4px;
  width: 7.5rem;
  animation: sheet-skeleton-shimmer 1.4s infinite linear;
}

.skeleton-tab.skeleton-tab-narrow {
  width: 5rem;
}

@keyframes sheet-skeleton-shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}

.canvas-container.trial-container {
  min-height: 0;
  overflow: auto;
}

.canvas-container > * {
  flex: 1 1 auto;
  min-height: 100%;
}

.workflow-data-selection {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin: 0 0 0.8rem;
  padding: 0.7rem 0.85rem;
  border: 1px solid var(--surface-border);
  border-left: 4px solid var(--ss-success);
  border-radius: 8px;
  background: var(--surface-card);
}

.workflow-data-selection > i {
  color: var(--ss-success);
}

.workflow-data-selection.pending {
  border-left-color: var(--ss-warning);
}

.workflow-data-selection.pending > i {
  color: var(--ss-warning);
}

.workflow-data-selection > div {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 0.12rem;
}

.workflow-data-selection span {
  color: var(--text-color-secondary);
  font-size: 0.8rem;
}

.run-name-form {
  display: grid;
  gap: 0.65rem;
}

.run-name-form label {
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-weight: 600;
}

@media (max-width: 1200px) {
  .workflow-workspace { --inspector-min: 280px; }
  .workflow-workspace.inspector-open {
    grid-template-columns: 180px 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
  }
  .workflow-workspace.toolbar-collapsed.inspector-open {
    grid-template-columns: 44px 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
  }
  .workflow-workspace.catalog-open.inspector-open:not(.toolbar-collapsed) {
    grid-template-columns: 320px 1fr calc(var(--inspector-min) * var(--inspector-scale, 1));
  }
}

@media (max-width: 900px) {
  .workflow-workspace { --inspector-min: 260px; }

  .workflow-workspace {
    grid-template-columns: minmax(120px, 180px) minmax(120px, 1fr);
    overflow-x: auto;
  }

  .workflow-workspace.inspector-open {
    grid-template-columns: minmax(120px, 180px) minmax(120px, 1fr) calc(var(--inspector-min) * var(--inspector-scale, 1));
  }

  .workflow-workspace.toolbar-collapsed {
    grid-template-columns: 44px minmax(120px, 1fr);
  }

  .workflow-workspace.toolbar-collapsed.inspector-open {
    grid-template-columns: 44px minmax(120px, 1fr) calc(var(--inspector-min) * var(--inspector-scale, 1));
  }

  .workflow-workspace.catalog-open:not(.toolbar-collapsed),
  .workflow-workspace.catalog-open.inspector-open:not(.toolbar-collapsed) {
    grid-template-columns: minmax(220px, 280px) minmax(120px, 1fr);
  }

  .workflow-workspace.catalog-open.inspector-open:not(.toolbar-collapsed) {
    grid-template-columns: minmax(220px, 280px) minmax(120px, 1fr) calc(var(--inspector-min) * var(--inspector-scale, 1));
  }
}

@media (max-width: 768px) {
  .workflow-workspace {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .workflow-workspace :deep(.inspector-resize-handle) {
    display: none;
  }
}

/* Template drawer header (Sidebar renders outside scoped context) */
.drawer-header {
  display: flex;
  align-items: center;
  gap: 10px;
}

.drawer-header-icon {
  font-size: 1.1rem;
  color: var(--ss-panel-action);
}

.drawer-header-title {
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--ss-text-strong);
}
</style>
