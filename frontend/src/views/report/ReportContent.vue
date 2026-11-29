<template>
  <section class="page-content report-content">
    <WorkspacePageHeader
      :title="activeTab === 'exports' ? 'Exports' : reportStore.reportData ? reportTitle : 'Report'"
      :identity="draftIdentity"
      :actions="reportHeaderActionItems"
      :menu-label="reportStore.isReady && activeTab !== 'exports' ? 'Other formats' : 'Actions'"
      :primary-icon="reportPrimary?.icon"
    />
    <div v-if="reportStore.error" class="error-banner" role="alert">{{ reportStore.error }}</div>
    <p v-if="desktopReport && reportStore.isReady && activeTab !== 'setup'" data-workspace-note>
      Open the HTML report in a browser and print to PDF.
    </p>
    <WorkspaceTabs :model-value="activeTab" :tab-ids="tabIds" :sections="reportNavigationSections" @update:model-value="selectReportSection">
      <TabPanel header="Setup">
        <p v-if="reportStore.workflowsError" role="alert">
          {{ reportStore.workflowsError }}
          <Button label="Retry" @click="reportStore.fetchWorkflows()" />
        </p>
        <p v-if="reportStore.runsError" role="alert">
          {{ reportStore.runsError }}
          <Button
            label="Retry"
            @click="
              reportStore.selectedWorkflowId &&
              reportStore.fetchRunsForWorkflow(reportStore.selectedWorkflowId)
            "
          />
        </p>
        <!-- Configuration bar -->
        <div class="report-config">
          <div class="config-field">
            <label for="report-workflow">Workflow</label>
            <Dropdown
              inputId="report-workflow"
              v-model="reportStore.selectedWorkflowId"
              :options="reportStore.workflows"
              optionLabel="display_label"
              optionValue="id"
              placeholder="Select a workflow..."
              class="w-full"
              :loading="reportStore.workflowsLoading"
              @change="onWorkflowChange"
            />
          </div>

          <div class="config-field">
            <label for="report-runs">Runs</label>
            <Dropdown
              inputId="report-runs"
              v-model="selectedRunProxy"
              :options="runDropdownOptions"
              optionLabel="label"
              optionValue="value"
              :placeholder="reportStore.selectedRunIds.length ? `${reportStore.selectedRunIds.length} run${reportStore.selectedRunIds.length === 1 ? '' : 's'} selected · Add another` : 'Select runs…'"
              class="w-full"
              :disabled="!reportStore.selectedWorkflowId || reportStore.runsLoading"
              :loading="reportStore.runsLoading"
            />
          </div>

          <div class="config-field">
            <label for="report-mode">Report length</label>
            <Dropdown
              inputId="report-mode"
              v-model="reportStore.reportMode"
              :options="reportModeOptions"
              optionLabel="label"
              optionValue="value"
              class="w-full"
            />
          </div>
          <div
            v-if="reportStore.selectedRunIds.length"
            class="selected-runs-chips"
            aria-label="Selected execution runs"
          >
            <span>Selected runs</span>
            <button
              v-for="runId in reportStore.selectedRunIds"
              :key="runId"
              type="button"
              class="run-chip"
              :aria-label="`Remove ${getRunName(runId)}`"
              @click="removeRun(runId)"
            >
              {{ getRunName(runId) }} <i class="pi pi-times" aria-hidden="true"></i>
            </button>
          </div>
          <div class="report-options">
            <MethodHelp topic="shortSummary" label="Report length" :context="reportStore.reportMode === 'summary' ? 'Key retained results and context, without AI.' : 'All retained results, settings, diagnostics, and execution evidence.'" />
            <label class="row-level-option">
              <input type="checkbox" v-model="reportStore.includeRowLevelPlots" />
              <span>Include figures and individual reference/prediction values</span>
            </label>
          </div>
        </div>
      </TabPanel>
      <TabPanel header="Preview">
        <p v-if="reportStore.isStale" class="message warning" role="status">
          Setup has changed; this preview and its exports retain the previously generated report.
        </p>
        <details v-if="reportStore.reportData">
          <summary>Provenance</summary>
          <p>
            Workflow {{ reportStore.reportData.workflow_id }} · Runs
            {{ reportStore.reportData.runs?.map((run) => run.id).join(", ") || "None" }}
          </p>
          <p v-if="reportStore.generatedSelection">
            Generated {{ reportStore.generatedSelection.generatedAt }}
          </p>
        </details>
        <p v-if="historicalExecutableExport" class="execution-export-scope" role="status">
          Code export follows the current workflow, not this saved run. Export it from Workflow.
        </p>
        <!-- Section toggles -->
        <div v-if="reportStore.isReady" class="section-toggles">
          <template v-if="(reportStore.generatedSelection?.reportMode || reportStore.reportMode) === 'detailed'">
            <ToggleButton
              v-model="reportStore.sections.pipelineDetails"
              onLabel="Workflow"
              offLabel="Workflow"
              onIcon="pi pi-check"
              offIcon="pi pi-times"
              class="toggle-chip"
            />
            <ToggleButton
              v-model="reportStore.sections.connections"
              onLabel="Connections"
              offLabel="Connections"
              onIcon="pi pi-check"
              offIcon="pi pi-times"
              class="toggle-chip"
            />
            <ToggleButton
              v-model="reportStore.sections.executionResults"
              onLabel="Results"
              offLabel="Results"
              onIcon="pi pi-check"
              offIcon="pi pi-times"
              class="toggle-chip"
              :disabled="!reportStore.hasRuns"
            />
            <ToggleButton
              v-model="reportStore.sections.diagnostics"
              onLabel="Diagnostics"
              offLabel="Diagnostics"
              onIcon="pi pi-check"
              offIcon="pi pi-times"
              class="toggle-chip"
              :disabled="!reportStore.hasRuns"
            />
            <ToggleButton
              v-model="reportStore.sections.runComparison"
              onLabel="Comparison"
              offLabel="Comparison"
              onIcon="pi pi-check"
              offIcon="pi pi-times"
              class="toggle-chip"
              :disabled="!reportStore.hasComparison"
            />
          </template>
          <ToggleButton
            v-model="reportStore.sections.aiNarrative"
            onLabel="AI Summary"
            offLabel="AI Summary"
            onIcon="pi pi-check"
            offIcon="pi pi-times"
            class="toggle-chip"
            :disabled="!llmAvailable"
            @change="onNarrativeToggle"
          />
          <ProgressSpinner
            v-if="reportStore.narrativeLoading"
            style="width: 20px; height: 20px"
            strokeWidth="4"
          />
        </div>

        <MemoryAttribution
          v-if="reportStore.narrativeText"
          :scopes="reportStore.narrativeMemoryScopes"
        />

        <!-- Loading state -->
        <WorkspaceState v-if="reportStore.loading" kind="loading" variant="page" message="Generating report…" />

        <!-- Live preview -->
        <div v-else-if="reportStore.isReady" class="report-preview-container">
          <ReportPreviewFrame
            :html="previewHtml"
            class="preview-iframe"
          />
        </div>

        <!-- Empty state -->
        <WorkspaceState
          v-else
          kind="empty"
          variant="page"
          icon="pi pi-file-pdf"
          message="Choose inputs in Setup, then generate the report."
        />
      </TabPanel>
      <TabPanel header="Exports">
        <p v-if="exportHistoryError" role="alert">{{ exportHistoryError }}</p>
        <section v-if="exportHistory.length" class="report-export-history" aria-labelledby="recent-exports">
          <h2 id="recent-exports">Recent exports</h2>
          <ul>
            <li v-for="entry in exportHistory" :key="entry.id">
              <strong>{{ reportFormatLabels[entry.format] }}</strong>
              <span>{{ entry.workflow_name }}</span>
              <span v-if="entry.run_ids?.length">{{ entry.run_ids.map(id => `Run #${id}`).join(', ') }}</span>
              <time :datetime="entry.prepared_at">{{ formatTimestamp(entry.prepared_at) }}</time>
            </li>
          </ul>
        </section>
        <WorkspaceState v-if="!reportStore.isReady" kind="empty" variant="page" message="Generate a draft to export it." />
        <section v-else class="report-formats" aria-label="Available formats">
          <p v-if="historicalExecutableExport" class="execution-export-scope" role="status">
            Code export follows the current workflow. Export it from Workflow.
          </p>
          <Button v-if="!desktopReport" label="Export PDF" icon="pi pi-file-pdf" outlined @click="exportPdf" />
          <Button
v-for="item in availableReportFormats" :key="item.label" :label="item.label"
            :icon="item.icon" :disabled="item.disabled" outlined @click="item.command?.()" />
        </section>
      </TabPanel>
    </WorkspaceTabs>
  </section>
</template>

<script setup lang="ts">
import { navigationTab } from "@/router/legacyRoutes";
import MethodHelp from "@/components/MethodHelp.vue";
/* eslint-disable @typescript-eslint/no-explicit-any -- report view bridges backend report payloads into export-generator types. */
import { ref, computed, onMounted, onBeforeUnmount, watch } from "vue";
import Dropdown from "primevue/dropdown";
import Button from "primevue/button";
import ToggleButton from "primevue/togglebutton";
import ProgressSpinner from "primevue/progressspinner";
import { useToast } from "primevue/usetoast";
import { useRoute, useRouter } from "vue-router";

import MemoryAttribution from "@/components/MemoryAttribution.vue";
import ReportPreviewFrame from "@/components/ReportPreviewFrame.vue";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import { useWorkspacePrimary, type WorkspacePrimary } from "@/navigation/useWorkspacePrimary";
import WorkspaceTabs from "@/components/workspace/WorkspaceTabs.vue";
import TabPanel from "primevue/tabpanel";
import { focusSection } from "@/lib/sherpaAttention";
import { useAdvisorStore } from "@/stores/advisor";
import { useProjectStore } from "@/stores/project";
import { useReportStore } from "@/stores/report";
import { useWorkbookStore } from "@/stores/workbook";
import { useAppConfig } from "@/composables/useAppConfig";
import {
  generateProvenanceReport,
  type ReportData,
  type ReportNode,
  type ReportEdge,
} from "@/utils/reportGenerator";
import { generateMarkdownReport } from "@/utils/reportMarkdownGenerator";
import { openReportPdfExport } from "@/utils/reportPdf";
import { formatTimestamp } from "@/utils/format";
import { downloadBlob, downloadText, downloadJson } from "@/utils/download";
import api from "@/api/client";
import type { components } from "@/types/api/v1";
import { useAuthStore } from "@/stores/auth";
import { useScopedRequest } from "@/composables/useScopedRequest";

const reportStore = useReportStore();
const reportModeOptions = [
  { label: "Short summary", value: "summary" },
  { label: "Detailed report", value: "detailed" },
];
const projectStore = useProjectStore();
const workbookStore = useWorkbookStore();
const advisorStore = useAdvisorStore();
const toast = useToast();
const router = useRouter();
const route = useRoute();
const { isFeatureEnabled, appConfig } = useAppConfig();
const auditConfig = computed(() => appConfig.value?.audit);
const canQueryAudit = computed(() => !["demo", "pro"].includes(appConfig.value?.siteProfile || "")
  && Boolean(auditConfig.value?.localQuery || auditConfig.value?.fullPipeline));

const tabIds = ["setup", "preview", "exports"];
const reportNavigationSections = [
  { id: "draft", label: "Draft", tabs: ["setup", "preview"] },
  { id: "exports", label: "Exports", tabs: ["exports"] },
];
const activeTab = ref<string>("setup");
watch(activeTab, () => {
  if (!tabIds.includes(activeTab.value)) activeTab.value = "setup";
});
watch(() => navigationTab(route.query), (section) => {
  activeTab.value = reportSection(section);
});
function selectReportSection(section: string): void {
  activeTab.value = section;
  void router.push({ query: { ...route.query, tab: undefined, section } });
}
function reportSection(section: unknown): string {
  if (section === "draft") return reportStore.isReady ? "preview" : "setup";
  return typeof section === "string" && tabIds.includes(section) ? section : "setup";
}
const draftIdentity = computed(() => {
  if (!reportStore.reportData || activeTab.value === "exports") return undefined;
  const n = reportStore.reportData.runs?.length ?? 0;
  return `Draft · ${n} retained run${n === 1 ? "" : "s"}`;
});
const reportTitle = computed(() => {
  const data = reportStore.reportData;
  return data?.runs?.length === 1 ? data.runs[0].name : data?.name || "Report";
});
watch(activeTab, (section) => focusSection(section), { immediate: true });
async function generateReport(): Promise<void> {
  await reportStore.fetchReportData();
  if (!disposed && reportStore.isReady) activeTab.value = "preview";
}
// All presentation sections retain the existing report memory; section is attention.
async function syncAdvisorForReport(): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null) return;
  try {
    await advisorStore.switchScope({
      projectId,
      tabKey: "report",
      subscopeKey: "draft",
      title: "Draft",
    });
  } catch (err) {
    console.warn("[report] switchScope failed", err);
  }
}

watch(
  () => projectStore.currentProjectId,
  (next) => {
    if (next != null) {
      void syncAdvisorForReport();
      if (reportMounted) void reportStore.fetchWorkflows();
    }
  },
);

// AI is opt-in and independent of the deterministic scientific summary.
watch(
  () => reportStore.isReady,
  (ready) => {
    if (
      ready &&
      reportStore.sections.aiNarrative &&
      !reportStore.narrativeText &&
      llmAvailable.value
    ) {
      void onNarrativeToggle();
    }
  },
);
onMounted(() => {
  void syncAdvisorForReport();
});


const llmAvailable = computed(() => isFeatureEnabled("sherpaWriteReport"));

// Run dropdown — acts as a "picker" that adds to selectedRunIds
const selectedRunProxy = ref<number | null>(null);

const runDropdownOptions = computed(() => {
  return reportStore.availableRuns
    .filter((r) => !reportStore.selectedRunIds.includes(r.id))
    .map((r) => ({
      label: `${r.name} (${r.status})`,
      value: r.id,
    }));
});

watch(selectedRunProxy, (newVal) => {
  if (newVal !== null) {
    reportStore.selectedRunIds = [...reportStore.selectedRunIds, newVal];
    selectedRunProxy.value = null;
  }
});

function getRunName(runId: number): string {
  return reportStore.availableRuns.find((r) => r.id === runId)?.name || `Run #${runId}`;
}

function removeRun(runId: number): void {
  reportStore.selectedRunIds = reportStore.selectedRunIds.filter((id) => id !== runId);
}

const auditWorkflowId = computed(() =>
  activeTab.value === "preview" && reportStore.reportData
    ? reportStore.reportData.workflow_id
    : reportStore.selectedWorkflowId,
);
function openWorkflowAudit(): void {
  if (!canQueryAudit.value || !auditWorkflowId.value) return;
  void router.push({
    path: "/audit",
    query: {
      scope_type: "Workflow",
      scope_id: String(auditWorkflowId.value),
      target_type: "Workflow",
      target_id: String(auditWorkflowId.value),
    },
  });
}

const linkedRunId = computed(() => {
  const runId = Number(route.query.run);
  return Number.isSafeInteger(runId) && runId > 0 ? runId : null;
});

function openLinkedRun(): void {
  if (!linkedRunId.value || projectStore.currentProjectId == null) return;
  void router.push({
    path: `/runs/${linkedRunId.value}`,
    query: { project: String(projectStore.currentProjectId) },
  });
}

// Build ReportData from backend response for the HTML generator
function buildReportData(): ReportData | null {
  const rd = reportStore.reportData;
  if (!rd) return null;

  const nodes: ReportNode[] = rd.nodes.map((n) => ({
    nodeId: n.node_id,
    nodeType: n.node_type,
    label: n.label || n.node_type,
    parameters: n.parameters as Record<string, any>,
    positionX: n.position_x,
    positionY: n.position_y,
  }));

  const edges: ReportEdge[] = rd.edges.map((e) => ({
    fromNodeId: e.from_node_id,
    toNodeId: e.to_node_id,
    fromOutput: e.from_output,
    toInput: e.to_input,
  }));

  return {
    reportMode: reportStore.generatedSelection?.reportMode || reportStore.reportMode,
    workflowName: reportTitle.value,
    workflowDescription: rd.description,
    integrityHash: rd.integrity_hash,
    generatedAt: reportStore.generatedSelection?.generatedAt || "Generation time unavailable",
    nodes,
    edges,
    plotImages: new Map(),
    terminalMetrics: {},
    technique: rd.technique,
    sampleType: rd.sample_type,
    runs: rd.runs,
    comparison: rd.comparison,
    narrativeMarkdown: reportStore.narrativeText,
    sections: { ...reportStore.sections },
    workflowIdentity: rd.workflow_identity,
    projectEvidence: reportStore.projectEvidenceSnapshot,
  };
}

const previewHtml = computed(() => {
  const data = buildReportData();
  if (!data) return "";
  return generateProvenanceReport(data);
});

// Workflow change handler
async function onWorkflowChange(): Promise<void> {
  reportStore.selectedRunIds = [];
  selectedRunProxy.value = null;

  if (reportStore.selectedWorkflowId) {
    await reportStore.fetchRunsForWorkflow(reportStore.selectedWorkflowId);
  }
}

// AI narrative toggle
async function onNarrativeToggle(): Promise<void> {
  if (reportStore.sections.aiNarrative && !reportStore.narrativeText) {
    await reportStore.generateNarrative();
    if (!reportStore.narrativeText) {
      toast.add({
        severity: "warn",
        summary: "Narrative Unavailable",
        detail:
          reportStore.narrativeError || "Could not generate AI narrative. Check LLM configuration.",
        life: 5000,
      });
      reportStore.sections.aiNarrative = false;
    }
  }
}

// Executable export endpoints consume current authored graphs, not retained run definitions.
// Guard both menus and action handlers so selection changes cannot substitute a graph.
const historicalExecutableExport = computed(
  () =>
    !!linkedRunId.value ||
    reportStore.selectedRunIds.length > 0 ||
    (reportStore.reportData?.runs?.length ?? 0) > 0,
);

function getExportFilename(ext: string): string {
  const name = reportTitle.value;
  const safe = name.replace(/\s+/g, "_").toLowerCase();
  return `${safe}_report.${ext}`;
}

const desktopReport = !!window.spectraDesktop;
const reportPrimary = computed<(WorkspacePrimary & { icon: string }) | null>(() => {
  if (activeTab.value === "exports") return {
    section: "exports", label: "Open draft", icon: "pi pi-arrow-left",
    execute: () => selectReportSection(reportStore.isReady ? "preview" : "setup"),
  };
  if (activeTab.value === "setup") return {
    section: "draft", label: "Generate report", icon: "pi pi-file",
    disabled: !reportStore.selectedWorkflowId || reportStore.loading, execute: generateReport,
  };
  if (!reportStore.isReady) return null;
  return desktopReport
    ? { section: "draft", label: "Export HTML", icon: "pi pi-code", execute: exportHtml }
    : { section: "draft", label: "Export PDF", icon: "pi pi-file-pdf", execute: exportPdf };
});
useWorkspacePrimary("report", reportPrimary);

function exportHtml(): void {
  const html = previewHtml.value;
  if (!html) return;
  downloadBlob(new Blob([html], { type: "text/html" }), getExportFilename("html"));
  recordPreparedExport("html");
  toast.add({
    severity: "success",
    summary: "Exported",
    detail: "HTML report downloaded",
    life: 3000,
  });
}

function exportPdf(): void {
  const html = previewHtml.value;
  if (!html) {
    toast.add({ severity: "warn", summary: "Generate a report first", detail: "Select the saved runs and generate the report before exporting PDF.", life: 5000 });
    return;
  }
  const opened = openReportPdfExport(html, getExportFilename("pdf"));
  if (opened) {
    recordPreparedExport("pdf");
    toast.add({
      severity: "success",
      summary: "PDF Ready",
      detail: "Use the print dialog to save the report as PDF.",
      life: 5000,
    });
  } else {
    toast.add({
      severity: "warn",
      summary: "Popup Blocked",
      detail: "Allow popups for SpectraSherpa, then export PDF again.",
      life: 5000,
    });
  }
}

const exportMenuItems = computed(() => [
  {
    label: "HTML Report",
    icon: "pi pi-code",
    command: exportHtml,
  },
  {
    label: "Markdown",
    icon: "pi pi-file",
    command: () => {
      const data = buildReportData();
      if (!data) return;
      const md = generateMarkdownReport(data);
      downloadText(md, getExportFilename("md"), "text/markdown");
      recordPreparedExport("markdown");
      toast.add({
        severity: "success",
        summary: "Exported",
        detail: "Markdown report downloaded",
        life: 3000,
      });
    },
  },
  {
    label: "JSON Data (full evidence)",
    icon: "pi pi-database",
    command: () => {
      if (!reportStore.reportData) return;
      downloadJson(
        { ...reportStore.reportData, report_presentation: reportStore.generatedSelection,
          project_evidence_at_generation: reportStore.projectEvidenceSnapshot },
        getExportFilename("json"),
      );
      recordPreparedExport("json");
      toast.add({
        severity: "success",
        summary: "Exported",
        detail: "JSON data downloaded",
        life: 3000,
      });
    },
  },
  {
    separator: true,
  },
  {
    label: "Python Script (current workflow)",
    icon: "pi pi-code",
    disabled: !reportStore.selectedWorkflowId || historicalExecutableExport.value,
    command: async () => {
      if (!reportStore.selectedWorkflowId || historicalExecutableExport.value) return;
      const workflowId = reportStore.selectedWorkflowId;
      try {
        const resp = await api.get(`/workflows/${workflowId}/export/python`);
        // A user may switch to a historical report while the request is in flight.
        if (historicalExecutableExport.value || reportStore.selectedWorkflowId !== workflowId)
          return;
        downloadText(
          resp.data.python_code,
          `${String(resp.data.workflow_name || "workflow").replace(/\s+/g, "_")}.py`,
          "text/x-python",
        );
        recordPreparedExport("python", workflowId);
      } catch {
        toast.add({
          severity: "error",
          summary: "Failed",
          detail: "Python export failed",
          life: 3000,
        });
      }
    },
  },
  {
    label: "Jupyter Notebook (current workflow)",
    icon: "pi pi-book",
    disabled: !reportStore.selectedWorkflowId || historicalExecutableExport.value,
    command: async () => {
      if (!reportStore.selectedWorkflowId || historicalExecutableExport.value) return;
      const workflowId = reportStore.selectedWorkflowId;
      try {
        const resp = await api.get(`/workflows/${workflowId}/export/notebook`);
        if (historicalExecutableExport.value || reportStore.selectedWorkflowId !== workflowId)
          return;
        const safeName = (resp.data.workflow_name || "workflow").replace(/\s+/g, "_").toLowerCase();
        downloadText(
          JSON.stringify(resp.data.notebook, null, 1),
          `${safeName}_workflow.ipynb`,
          "application/x-ipynb+json",
        );
        recordPreparedExport("notebook", workflowId);
        toast.add({
          severity: "success",
          summary: "Exported",
          detail: "Notebook downloaded",
          life: 3000,
        });
      } catch {
        toast.add({
          severity: "error",
          summary: "Failed",
          detail: "Notebook export failed",
          life: 3000,
        });
      }
    },
  },
]);

const availableReportFormats = computed(() => exportMenuItems.value.filter(item => item.label && item.command));
const reportHeaderActionItems = computed(() => [
  ...(activeTab.value === "preview" ? [{
    label: "Edit inputs", icon: "pi pi-pencil", command: () => selectReportSection("setup"),
  }] : []),
  ...(activeTab.value === "setup" && reportStore.isReady ? [{
    label: "Open preview", icon: "pi pi-eye", command: () => selectReportSection("preview"),
  }] : []),
  ...(linkedRunId.value ? [{ label: "Open source run", icon: "pi pi-arrow-left", command: openLinkedRun }] : []),
  ...(canQueryAudit.value && auditWorkflowId.value
    ? [{ label: "Audit", icon: "pi pi-shield", command: openWorkflowAudit }] : []),
  ...(reportStore.isReady && activeTab.value !== "exports"
    ? exportMenuItems.value.filter(item => !(desktopReport && activeTab.value === "preview" && item.command === exportHtml))
    : []),
]);

const authStore = useAuthStore();
type ReportExportEntry = components["schemas"]["ReportExportEntry"];
const reportFormatLabels: Record<ReportExportEntry["format"], string> = {
  html: "HTML", pdf: "PDF prepared", markdown: "Markdown", json: "JSON", python: "Python", notebook: "Notebook",
};
const exportHistory = ref<ReportExportEntry[]>([]);
const exportHistoryError = ref("");
const exportHistoryScope = useScopedRequest(() => [projectStore.currentProjectId, authStore.user?.id, authStore.sessionRevision],
  () => { exportHistory.value = []; exportHistoryError.value = ""; });
const refreshExportHistory = useScopedRequest(() => [
  activeTab.value, projectStore.currentProjectId, authStore.user?.id, authStore.sessionRevision,
]);
watch([activeTab, () => projectStore.currentProjectId, () => authStore.sessionRevision], async ([tab, projectId]) => {
  if (tab !== "exports" || projectId == null) return;
  const request = refreshExportHistory.begin();
  try {
    const { data } = await api.get<ReportExportEntry[]>(`/projects/${projectId}/report-exports`, { signal: request.signal });
    if (request.isCurrent()) {
      const merged = new Map([...data, ...exportHistory.value].map(entry => [entry.id, entry]));
      exportHistory.value = [...merged.values()].sort((a, b) => b.id - a.id).slice(0, 25);
    }
  } catch {
    if (request.isCurrent()) exportHistoryError.value = "Recent exports could not be loaded.";
  }
}, { immediate: true });

function recordPreparedExport(format: ReportExportEntry["format"], currentWorkflowId?: number) {
  const selection = reportStore.generatedSelection;
  const projectId = projectStore.currentProjectId;
  const workflowId = currentWorkflowId ?? selection?.workflowId;
  if (projectId == null || workflowId == null) return;
  const request = exportHistoryScope.capture();
  void api.post<ReportExportEntry>(`/projects/${projectId}/report-exports`, {
    format, workflow_id: workflowId, run_ids: currentWorkflowId == null ? selection?.runIds ?? [] : [],
  }).then(({ data }) => {
    if (request.isCurrent()) {
      exportHistory.value = [data, ...exportHistory.value.filter(entry => entry.id !== data.id)]
        .sort((a, b) => b.id - a.id).slice(0, 25);
    }
  }).catch(() => {
    if (request.isCurrent()) exportHistoryError.value = "The export was prepared, but its history could not be saved.";
  });
}

const reportLinkIdentity = () => [route.fullPath, authStore.user?.id, authStore.sessionRevision];
const reportLinkRequests = useScopedRequest(reportLinkIdentity);
const reportProjectRequests = useScopedRequest(() => [...reportLinkIdentity(), projectStore.currentProjectId]);
let disposed = false;
let reportMounted = false;
onBeforeUnmount(() => {
  disposed = true;
});
onMounted(async () => {
  let request = reportProjectRequests.begin();
  const isCurrent = () => !disposed && request.isCurrent();
  const workflowId = Number(route.query.workflow);
  const runId = Number(route.query.run);
  const hasRunLink = Number.isSafeInteger(workflowId) && workflowId > 0
    && Number.isSafeInteger(runId) && runId > 0;
  if (!hasRunLink && (route.query.run != null || route.query.workflow != null)) {
    toast.add({ severity: "error", summary: "Report unavailable",
      detail: "This report link needs a valid retained workflow and run.", life: 5000 });
    return;
  }
  if (hasRunLink) {
    try {
      // The run read authorizes both identities. The active project and an
      // optional URL project are navigation hints, never ownership authority.
      const { data: run } = await api.get<components["schemas"]["ExecutionRunOut"]>(
        `/workflows/${workflowId}/runs/${runId}`, { signal: request.signal },
      );
      if (!isCurrent()) return;
      const projectId = run.project_id;
      if (run.id !== runId || run.workflow_id !== workflowId
        || !Number.isSafeInteger(projectId) || Number(projectId) < 1
        || (route.query.project != null && Number(route.query.project) !== projectId)) {
        throw new Error("The report link does not match this retained run's project.");
      }
      if (projectId !== projectStore.currentProjectId) {
        const handoff = reportLinkRequests.begin();
        const selected = await projectStore.fetchProject(Number(projectId), {
          signal: handoff.signal, onInvalidated: () => reportLinkRequests.invalidate(),
        });
        if (!handoff.isCurrent()) return;
        if (!selected || projectStore.currentProjectId !== projectId) {
          throw new Error("The retained run's project is unavailable.");
        }
        request = reportProjectRequests.begin();
      }
    } catch {
      // A refused or stale link must not generate a report for the active project.
      if (!isCurrent()) return;
      toast.add({ severity: "error", summary: "Report unavailable",
        detail: "This retained run could not be opened in its owning project.", life: 5000 });
      return;
    }
  } else {
    const handoff = reportLinkRequests.begin();
    const owner = { signal: handoff.signal, onInvalidated: () => reportLinkRequests.invalidate() };
    const projectHint = Number(route.query.project);
    if (Number.isSafeInteger(projectHint) && projectHint > 0) {
      await projectStore.fetchProject(projectHint, owner);
    } else {
      await projectStore.ensureProjectForBrowserTab(owner);
    }
    if (!handoff.isCurrent()) return;
    request = reportProjectRequests.begin();
  }
  if (!isCurrent()) return;
  reportMounted = true;
  await reportStore.fetchWorkflows();
  if (!isCurrent()) return;
  const section = String(navigationTab(route.query) || "setup");
  activeTab.value = reportSection(section);
  if (
    !Number.isSafeInteger(workflowId) ||
    workflowId < 1 ||
    !Number.isSafeInteger(runId) ||
    runId < 1
  ) {
    // Report opens on the active non-empty sheet, or the newest saved sheet.
    // This is only a selection: the scientist still chooses Generate Report.
    const activeId = workbookStore.projectId === projectStore.currentProjectId
      ? workbookStore.activeSheet?.workflowId : null;
    const selected = reportStore.workflows.find((workflow) => workflow.id === activeId)
      ?? [...reportStore.workflows].sort((a, b) => b.id - a.id)[0];
    if (selected && !reportStore.selectedWorkflowId) {
      reportStore.selectedWorkflowId = selected.id;
      await reportStore.fetchRunsForWorkflow(selected.id);
      if (!isCurrent()) return;
      const latest = [...reportStore.availableRuns]
        .filter((run) => run.status === "completed")
        .sort((a, b) => b.executed_at.localeCompare(a.executed_at))[0];
      if (latest) reportStore.selectedRunIds = [latest.id];
    }
    return;
  }
  reportStore.selectedWorkflowId = workflowId;
  reportStore.selectedRunIds = [runId];
  await reportStore.fetchReportData();
  if (!isCurrent() || reportStore.selectedWorkflowId !== workflowId) return;
  if (reportStore.isReady && section !== "exports") activeTab.value = "preview";
  await reportStore.fetchRunsForWorkflow(workflowId);
});
</script>

<style scoped>
.page-content {
  display: flex;
  flex-direction: column;
  padding: 0 1rem;
  color: var(--text-color);
  min-width: 0;
  max-width: 100%;
}

:global(.content:has(.report-content)) {
  background: var(--workspace-background);
}

.header-actions {
  display: flex;
  gap: 8px;
}

.report-config {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 16px;
  align-items: end;
  padding: 20px;
  border: 1px solid var(--surface-border);
  border-radius: 12px;
  background: var(--surface-card);
}

.config-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.config-field label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--text-color-secondary);
}

.config-actions {
  display: flex;
  align-items: flex-end;
}

.selected-runs-chips {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 0.8rem;
  color: var(--text-color-secondary);
}

.run-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  overflow-wrap: anywhere;
  text-align: left;
  padding: 6px 10px;
  border: 1px solid var(--surface-border);
  border-radius: 16px;
  background: var(--surface-hover);
  color: var(--primary-color);
  font: inherit;
  cursor: pointer;
}

.report-options {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  text-align: left;
}
.report-mode-help {
  margin: 0;
  color: var(--text-color-secondary);
  font-size: 0.85rem;
  line-height: 1.5;
}
.row-level-option {
  display: flex;
  justify-content: flex-start;
  gap: 10px;
  align-items: flex-start;
  text-align: left;
  font-size: 0.85rem;
  color: var(--text-color);
  cursor: pointer;
}
.row-level-option input[type="checkbox"] {
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  padding: 0;
  margin: 2px 0 0;
}
.row-level-option span {
  min-width: 0;
}
.row-level-option small {
  color: var(--text-color-secondary);
}
.config-field :deep(.p-dropdown) {
  min-height: 42px;
}
.config-field :deep(.p-dropdown-label) {
  overflow: hidden;
  text-overflow: ellipsis;
}
.config-actions :deep(.p-button) {
  min-height: 42px;
  white-space: nowrap;
}
.run-chip:focus-visible {
  outline: 2px solid var(--primary-color);
  outline-offset: 2px;
}
@media (max-width: 1100px) {
  .report-config {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 600px) {
  .report-config {
    grid-template-columns: minmax(0, 1fr);
    padding: 12px;
  }
  .config-actions :deep(.p-button) {
    width: 100%;
  }
}

.section-toggles {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  align-items: center;
}

.toggle-chip {
  font-size: 0.72rem;
}

.toggle-chip :deep(.p-button) {
  padding: 0.25rem 0.55rem;
  border-radius: 999px;
  min-width: 0;
  line-height: 1.1;
}

.toggle-chip :deep(.p-button .p-button-icon) {
  font-size: 0.65rem;
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: var(--ss-danger-surface);
  border: 1px solid var(--ss-danger-surface);
  border-radius: 8px;
  color: var(--ss-danger);
  font-size: 0.85rem;
}

.report-preview-container {
  border: 1px solid var(--surface-border);
  border-radius: 8px;
  overflow: hidden;
  flex: 1;
  min-height: 500px;
  min-width: 0;
  max-width: 100%;
}

.preview-iframe {
  display: block;
  width: 100%;
  height: 100%;
  min-height: 500px;
  border: none;
  background: var(--surface-card);
}

.w-full {
  width: 100%;
}
.report-export-history { padding: 1rem; border: 1px solid var(--surface-border); border-radius: .5rem; background: var(--surface-card); }
.report-export-history h2 { margin: 0 0 .75rem; font-size: 1rem; }
.report-export-history ul { list-style: none; margin: 0; padding: 0; }
.report-export-history li { display: flex; flex-wrap: wrap; gap: .35rem .8rem; overflow-wrap: anywhere; padding: .5rem 0; border-top: 1px solid var(--surface-border); }
.report-formats { display: flex; flex-wrap: wrap; gap: .75rem; margin-block: 1rem; }
</style>
