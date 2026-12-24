import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";
import api from "@/api/client";
import { traceGui } from "@/lib/guiTrace";
import { useAdvisorStore } from "@/stores/advisor";
import { useAuthStore } from "@/stores/auth";
import { useProjectStore } from "@/stores/project";
import { useWorkflowStore } from "@/stores/workflow";
import { registerProjectScopeReset } from "@/stores/projectScopeRegistry";
import { useScopedRequest, type ScopedRequestTicket } from "@/composables/useScopedRequest";
import type {
  TemplateDataBinding,
  TemplateExampleBinding,
  TemplateLaunchMode,
  WorkflowListItem,
  WorkflowPurpose,
} from "@/stores/workflow-types";
import type { NodeOutput } from "@/utils/nodeOutput";

export interface WorkbookSheet {
  workflowId: number;
  createdAt?: string;
  updatedAt?: string;
  name: string;
  purpose: WorkflowPurpose;
  tabColor: string | null;
  tabColorOverride?: string | null;
  /** Preserve legacy server metadata; rendering below retains its existing fallbacks. */
  colorSource?: WorkflowListItem["color_source"];
  primaryDataSourceId?: number | null;
  primaryDataSourceName?: string | null;
  dataOrigin?: "current" | "example" | null;
  dataSourceIds?: number[];
  advisorChannelId?: number | null;
  createdFromTemplateName?: string | null;
  createdFromTemplateVersion?: string | null;
  createdFromWorkflowId?: number | null;
  sheetOrder: number;
  nodeCount?: number;
  kind?: "workflow" | "trial";
  trialId?: string;
  sourceWorkflowId?: number;
  sourceNodeId?: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- trial tabs carry the existing node-detail payload shape.
  trialData?: any;
  executionStatus?: "idle" | "running" | "success" | "error";
  lastSelectedNodeId?: string;
  nodeOutputsCache?: Map<string, NodeOutput>;
}

const activeSheetKey = (projectId: number): string => {
  // "local" matches the sentinel used by project.ts / data.ts /
  // synthesis.ts for "no signed-in user" so a local-mode user's saved
  // active sheet, active data tab, and synthesis state all key under the
  // same userId space.
  const userId = useAuthStore().user?.id ?? "local";
  return `spectra_sherpa_active_sheet_${userId}_${projectId}`;
};

const QUOTA_RECOVERY_PREFIXES = ["spectra_sherpa_workflow_draft_v1:"];

const pruneTransientStorageForQuota = (): void => {
  try {
    const keysToRemove: string[] = [];
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index);
      if (key && QUOTA_RECOVERY_PREFIXES.some((prefix) => key.startsWith(prefix))) {
        keysToRemove.push(key);
      }
    }
    keysToRemove.forEach((key) => localStorage.removeItem(key));
  } catch {
    // If storage is blocked entirely, navigation should still continue.
  }
};

const readActiveSheetWorkflowId = (targetProjectId: number): number | null => {
  try {
    const raw = localStorage.getItem(activeSheetKey(targetProjectId));
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : null;
  } catch {
    return null;
  }
};

/**
 * The desktop app starts each time without a remembered sheet. Open the work that
 * changed last, so that a blank sheet never hides it.
 */
const lastWorkedSheetIndex = (sheets: WorkbookSheet[]): number => {
  let best = 0;
  sheets.forEach((sheet, index) => {
    const current = sheets[best];
    const filled = Number((sheet.nodeCount ?? 0) > 0) - Number((current.nodeCount ?? 0) > 0);
    if (filled > 0 || (filled === 0 && (sheet.updatedAt ?? "") > (current.updatedAt ?? ""))) best = index;
  });
  return best;
};

const toSheet = (item: WorkflowListItem): WorkbookSheet => ({
  workflowId: item.id,
  createdAt: item.created_at,
  updatedAt: item.updated_at,
  name: item.name,
  purpose: item.purpose,
  tabColor: item.tab_color ?? null,
  tabColorOverride: item.tab_color_override ?? null,
  colorSource: item.color_source ?? (item.tab_color ? "manual" : "blank"),
  primaryDataSourceId: item.primary_data_source_id ?? null,
  primaryDataSourceName: item.primary_data_source_name ?? null,
  dataOrigin: item.data_origin ?? null,
  dataSourceIds: item.data_source_ids ?? [],
  advisorChannelId: item.advisor_channel_id ?? null,
  createdFromTemplateName: item.created_from_template_name ?? null,
  createdFromTemplateVersion: item.created_from_template_version ?? null,
  createdFromWorkflowId: item.created_from_workflow_id ?? null,
  sheetOrder: item.sheet_order ?? 0,
  nodeCount: item.node_count ?? 0,
});

export const useWorkbookStore = defineStore("workbook", () => {
  const sheets = ref<WorkbookSheet[]>([]);
  const activeIndex = ref(0);
  const projectId = ref<number | null>(null);
  const isLoading = ref(false);
  const trialCounter = ref(0);

  const activeSheet = computed(() => sheets.value[activeIndex.value] ?? null);
  const activeTrialSheet = computed(() =>
    activeSheet.value?.kind === "trial" ? activeSheet.value : null,
  );
  const workspaceIdentity = () => [useAuthStore().user?.id, useAuthStore().sessionRevision, useProjectStore().currentProjectId];
  const identity = () => [...workspaceIdentity(), projectId.value];
  const loadScope = useScopedRequest(identity, () => { isLoading.value = false; });
  const refreshScope = useScopedRequest(() => [...identity(), activeSheet.value?.workflowId]);
  const switchScope = useScopedRequest(identity);
  const selectionScope = useScopedRequest(workspaceIdentity);
  let activeSwitchTarget: number | null = null;
  let activeSwitchTicket: ScopedRequestTicket | undefined;
  const mutationScope = useScopedRequest(identity);
  let mutationTicket: ScopedRequestTicket | undefined;
  function captureMutationScope(): ScopedRequestTicket {
    if (!mutationTicket?.isCurrent()) mutationTicket = mutationScope.begin();
    return mutationTicket;
  }

  function resetProjectScope(): void {
    traceGui("workbook_reset", "reset", { project_id: projectId.value });
    loadScope.invalidate();
    refreshScope.invalidate();
    switchScope.invalidate();
    selectionScope.invalidate();
    mutationScope.invalidate();
    sheets.value = [];
    activeIndex.value = 0;
    projectId.value = null;
    isLoading.value = false;
    trialCounter.value = 0;
  }

  registerProjectScopeReset(resetProjectScope);
  watch([() => useAuthStore().user?.id, () => useAuthStore().sessionRevision, () => useProjectStore().currentProjectId], resetProjectScope, { flush: "sync" });

  function persistActiveSheet(): void {
    if (projectId.value === null || !activeSheet.value || activeSheet.value.kind === "trial")
      return;
    const key = activeSheetKey(projectId.value);
    const value = String(activeSheet.value.workflowId);
    try {
      localStorage.setItem(key, value);
    } catch {
      // Remembering the last active sheet is best-effort. If quota is full,
      // clear stale workflow drafts (server autosave remains primary) and try
      // once more so refresh lands back on the selected sheet.
      pruneTransientStorageForQuota();
      try {
        localStorage.setItem(key, value);
      } catch {
        // Hardened-browser or still-full storage must never block navigation.
      }
    }
  }

  async function syncAdvisorForSheet(sheet: WorkbookSheet | null): Promise<void> {
    if (!sheet || projectId.value === null) return;

    const advisorStore = useAdvisorStore();
    const sourceSheet =
      sheet.kind === "trial" && sheet.sourceWorkflowId
        ? sheets.value.find(
            (item) => item.kind !== "trial" && item.workflowId === sheet.sourceWorkflowId,
          )
        : sheet;
    if (!sourceSheet || sourceSheet.kind === "trial") return;

    // Canonical scope-based routing.  switchScope returns the active
    // node + topics + active topic, and the sherpa store loads the
    // bound conversation.  No legacy channel fallback — R2 retired it.
    try {
      await advisorStore.switchScope({
        projectId: projectId.value,
        tabKey: "workflow",
        subscopeKey: `sheet:${sourceSheet.workflowId}`,
        resourceType: "workflow",
        resourceId: sourceSheet.workflowId,
        title: sourceSheet.name,
      });
    } catch (err) {
      console.warn("[workbook] switchScope failed", err);
    }
  }

  function nextSheetName(): string {
    const used = new Set(sheets.value.map((sheet) => sheet.name));
    let index = sheets.value.length + 1;
    while (used.has(`Sheet ${index}`)) {
      index += 1;
    }
    return `Sheet ${index}`;
  }

  async function fetchSheets(targetProjectId: number, signal?: AbortSignal): Promise<WorkbookSheet[]> {
    const response = await api.get<WorkflowListItem[]>("/workflows", {
      params: { project_id: targetProjectId, in_workbook: true, limit: 200 },
      signal,
    });
    return response.data.map(toSheet).sort((a, b) => a.sheetOrder - b.sheetOrder);
  }

  async function createSheetRecord(name = nextSheetName()): Promise<WorkbookSheet> {
    if (projectId.value === null) {
      throw new Error("Project is required before creating sheets");
    }
    const response = await api.post<WorkflowListItem>("/workflows", {
      name,
      description: "",
      status: "draft",
      purpose: "analysis",
      project_id: projectId.value,
      tab_color: null,
      color_source: "blank",
      nodes: [],
      edges: [],
    });
    return toSheet(response.data);
  }

  /** A sheet exists only when the scientist adds a step, opens a starter or presses +. */
  async function loadSheets(targetProjectId: number): Promise<void> {
    projectId.value = targetProjectId;
    traceGui("workbook_load", "start", { project_id: targetProjectId });
    switchScope.invalidate();
    const request = loadScope.begin();
    const workflowStore = useWorkflowStore();
    isLoading.value = true;
    let completed = false;
    try {
      const loadedSheets = await fetchSheets(targetProjectId, request.signal);
      if (!request.isCurrent()) return;

      sheets.value = loadedSheets;
      const savedWorkflowId = readActiveSheetWorkflowId(targetProjectId);
      const savedIndex =
        savedWorkflowId !== null
          ? sheets.value.findIndex((sheet) => sheet.workflowId === savedWorkflowId)
          : -1;
      activeIndex.value = savedIndex >= 0 ? savedIndex : lastWorkedSheetIndex(sheets.value);
      persistActiveSheet();

      const sheet = activeSheet.value;
      if (sheet) {
        await workflowStore.loadWorkflow(sheet.workflowId, undefined, request.isCurrent);
        if (!request.isCurrent()) return;
        await syncAdvisorForSheet(sheet);
      } else {
        workflowStore.clearWorkflow();
      }
      completed = true;
    } finally {
      traceGui("workbook_load", !request.isCurrent() ? "superseded" : completed ? "ok" : "error", { project_id: targetProjectId, workflow_id: workflowStore.workflowId, node_count: workflowStore.nodes.length });
      if (request.isCurrent()) {
        isLoading.value = false;
      }
    }
  }

  async function refreshSheets(): Promise<void> {
    if (projectId.value === null) return;
    const request = refreshScope.begin();
    const activeWorkflowId = activeSheet.value?.workflowId ?? null;
    const trialSheets = sheets.value.filter((sheet) => sheet.kind === "trial");
    const loadedSheets = await fetchSheets(projectId.value, request.signal);
    if (!request.isCurrent()) return;
    sheets.value = [...loadedSheets, ...trialSheets];
    const nextIndex = activeWorkflowId
      ? sheets.value.findIndex((sheet) => sheet.workflowId === activeWorkflowId)
      : -1;
    activeIndex.value = nextIndex >= 0 ? nextIndex : 0;
    persistActiveSheet();
  }

  async function switchSheet(index: number): Promise<void> {
    if (index < 0 || index >= sheets.value.length) {
      return;
    }
    if (index === activeIndex.value && activeSwitchTarget === sheets.value[index].workflowId &&
        activeSwitchTicket?.isCurrent()) return;
    // Even a click back to the active sheet supersedes a pending switch
    // waiting for autosave (A → B → A).
    const request = switchScope.begin();
    activeSwitchTicket = request;
    activeSwitchTarget = sheets.value[index].workflowId;
    selectionScope.invalidate();
    if (index === activeIndex.value) return;
    loadScope.invalidate();
    const target = sheets.value[index];

    const workflowStore = useWorkflowStore();
    if (workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null) {
      await workflowStore.saveWorkflow({ createVersion: false });
    }
    if (!request.isCurrent()) return;
    // A refresh/reorder may have moved the target while autosave was pending.
    const targetIndex = sheets.value.findIndex((sheet) => sheet.workflowId === target.workflowId);
    if (targetIndex < 0) return;

    if (target.kind === "trial") {
      if (target.sourceWorkflowId && workflowStore.workflowId !== target.sourceWorkflowId) {
        await workflowStore.loadWorkflow(target.sourceWorkflowId, undefined, request.isCurrent);
      }
      if (!request.isCurrent()) return;
      activeIndex.value = targetIndex;
      await syncAdvisorForSheet(target);
      return;
    }

    activeIndex.value = targetIndex;
    persistActiveSheet();
    await workflowStore.loadWorkflow(target.workflowId, undefined, request.isCurrent);
    if (!request.isCurrent()) return;
    await syncAdvisorForSheet(target);
  }

  async function selectWorkflowSheet(
    workflowId: number,
    targetProjectId = projectId.value,
  ): Promise<void> {
    if (targetProjectId === null) {
      throw new Error("Project is required before selecting a workflow sheet");
    }
    const request = selectionScope.begin();

    const workflowStore = useWorkflowStore();
    if (projectId.value !== targetProjectId || sheets.value.length === 0) {
      if (workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null) {
        await workflowStore.saveWorkflow({ createVersion: false });
      }
      if (!request.isCurrent()) return;
      await loadSheets(targetProjectId);
    }
    if (!request.isCurrent()) return;

    let index = sheets.value.findIndex((sheet) => sheet.workflowId === workflowId);
    if (index < 0) {
      await refreshSheets();
      if (!request.isCurrent()) return;
      index = sheets.value.findIndex((sheet) => sheet.workflowId === workflowId);
    }
    if (index < 0) {
      throw new Error("Selected workflow is not available as a sheet in this project");
    }

    await switchSheet(index);
  }

  async function addSheet(): Promise<WorkbookSheet> {
    const request = captureMutationScope();
    const sheet = await createSheetRecord();
    if (!request.isCurrent()) return sheet;
    sheets.value.push(sheet);
    if (sheets.value.length > 1) {
      await switchSheet(sheets.value.length - 1);
      return sheet;
    }
    // The first sheet is already at the active index, so a switch would not load it.
    activeIndex.value = 0;
    persistActiveSheet();
    await useWorkflowStore().loadWorkflow(sheet.workflowId, undefined, request.isCurrent);
    if (request.isCurrent()) await syncAdvisorForSheet(sheet);
    return sheet;
  }

  async function duplicateSheet(workflowId: number): Promise<WorkbookSheet> {
    const request = captureMutationScope();
    const response = await api.post<WorkflowListItem>(`/workflows/${workflowId}/duplicate`);
    const sheet = toSheet(response.data);
    if (!request.isCurrent()) return sheet;
    sheets.value.push(sheet);
    await switchSheet(sheets.value.length - 1);
    return sheet;
  }

  // Non-destructive version-restore: opens the snapshot of a specific
  // workflow_version as a brand-new sheet in the same project.  The original
  // workflow + its version history are untouched, so users can compare-side
  // by-side or copy nodes between sheets.
  async function openVersionAsSheet(workflowId: number, versionId: number): Promise<WorkbookSheet> {
    const request = captureMutationScope();
    const response = await api.post<WorkflowListItem>(
      `/workflows/${workflowId}/versions/${versionId}/open-as-new-sheet`,
    );
    const sheet = toSheet(response.data);
    if (!request.isCurrent()) return sheet;
    sheets.value.push(sheet);
    await switchSheet(sheets.value.length - 1);
    return sheet;
  }

  // Instantiate a curated template as a new sheet in the current project.
  // The caller decides whether to use certified example data or explicit
  // current-project data bindings.
  async function openTemplateAsSheet(
    templateId: number,
    workflowName: string,
    options: {
      launchMode?: TemplateLaunchMode;
      onInstantiated?: () => void;
      dataBindings?: Record<string, TemplateDataBinding>;
      exampleBindings?: Record<string, TemplateExampleBinding>;
      validationGoal?: "unseen_specimens" | "known_specimen_cross_block";
      heldOutGroups?: string[];
    } = {},
  ): Promise<WorkbookSheet> {
    if (projectId.value === null) {
      throw new Error("Open or create a project before starting analysis.");
    }
    const request = captureMutationScope();
    const launchMode = options.launchMode ?? "example";
    const response = await api.post<WorkflowListItem>(
      `/workflow-templates/${templateId}/instantiate`,
      {
        workflow_name: workflowName,
        project_id: projectId.value,
        launch_mode: launchMode,
        ...(options.validationGoal ? { validation_goal: options.validationGoal } : {}),
        ...(options.heldOutGroups ? { held_out_groups: options.heldOutGroups } : {}),
        data_bindings: Object.fromEntries(
          Object.entries(options.dataBindings || {}).map(([key, binding]) => [
            key,
            {
              source: binding.source ?? "experiment",
              experiment_id: binding.experimentId,
              display_name: binding.displayName ?? null,
              file_id: binding.fileId ?? null,
              file_ids: binding.fileIds ?? null,
              all_files: binding.allFiles ?? false,
              asset_id: binding.assetId ?? null,
              dataset_view_id: binding.datasetViewId ?? null,
              dataset_view_sha256: binding.datasetViewSha256 ?? null,
              stage: binding.stage ?? "raw",
              target_binding: binding.targetBinding
                ? {
                    source: binding.targetBinding.source ?? "experiment",
                    experiment_id: binding.targetBinding.experimentId,
                    file_id: binding.targetBinding.fileId,
                    stage: binding.targetBinding.stage ?? "raw",
                    target_authority: binding.targetBinding.targetAuthority ?? null,
                  }
                : null,
              target_authority: binding.targetAuthority ?? null,
              group_column: binding.groupColumn ?? null,
            },
          ]),
        ),
        example_bindings: Object.fromEntries(
          Object.entries(options.exampleBindings || {}).map(([key, binding]) => [
            key,
            {
              source: binding.source,
              dataset_name: binding.datasetName,
            },
          ]),
        ),
      },
    );
    options.onInstantiated?.();
    const primaryWorkflowId = response.data.id;
    if (!request.isCurrent()) return toSheet(response.data);

    // A canonical starter template may atomically create more than one
    // persisted sheet. Refresh from the project authority instead of assuming
    // the single response row is the complete template result.
    try {
      await refreshSheets();
    } catch (error) {
      // Retry only the read. Replaying instantiate would duplicate the workflow.
      if (!request.isCurrent() || !options.onInstantiated) throw error;
      await refreshSheets();
    }
    if (!request.isCurrent()) return toSheet(response.data);
    const primaryIndex = sheets.value.findIndex((item) => item.workflowId === primaryWorkflowId);
    if (primaryIndex < 0) {
      throw new Error("Instantiated workflow is not available in the project workbook");
    }
    if (primaryIndex === activeIndex.value) {
      const workflowStore = useWorkflowStore();
      const primarySheet = sheets.value[primaryIndex];
      persistActiveSheet();
      await workflowStore.loadWorkflow(primarySheet.workflowId);
      if (!request.isCurrent()) return toSheet(response.data);
      await syncAdvisorForSheet(primarySheet);
    } else {
      await switchSheet(primaryIndex);
    }
    return sheets.value[primaryIndex];
  }

  async function renameSheet(workflowId: number, newName: string): Promise<void> {
    const request = captureMutationScope();
    const trimmed = newName.trim().slice(0, 40);
    if (!trimmed) return;

    const response = await api.put<WorkflowListItem>(`/workflows/${workflowId}`, {
      name: trimmed,
      create_version: false,
    });
    if (!request.isCurrent()) return;
    const sheet = sheets.value.find((item) => item.workflowId === workflowId);
    if (sheet) {
      sheet.name = response.data.name;
    }

    const workflowStore = useWorkflowStore();
    if (workflowStore.workflowId === workflowId) {
      workflowStore.workflowName = response.data.name;
    }
  }

  // Update only server-owned display metadata; preserve selection and local edits.
  function syncSavedSheetMetadata(item: WorkflowListItem): void {
    if (item.project_id !== projectId.value) return;
    const sheet = sheets.value.find((entry) => entry.workflowId === item.id && entry.kind !== "trial");
    if (!sheet) return;
    sheet.tabColor = item.tab_color ?? null;
    sheet.tabColorOverride = item.tab_color_override ?? null;
    sheet.colorSource = item.color_source ?? "blank";
    sheet.primaryDataSourceId = item.primary_data_source_id ?? null;
    sheet.primaryDataSourceName = item.primary_data_source_name ?? null;
    sheet.createdAt = item.created_at;
  }

  async function setSheetColor(workflowId: number, color: string | null): Promise<void> {
    const request = captureMutationScope();
    const response = await api.put<WorkflowListItem>(`/workflows/${workflowId}`, {
      tab_color: color,
      create_version: false,
    });
    if (!request.isCurrent()) return;
    const sheet = sheets.value.find((item) => item.workflowId === workflowId);
    if (sheet) {
      sheet.tabColor = response.data.tab_color ?? null;
      sheet.tabColorOverride = response.data.tab_color_override ?? color;
      sheet.colorSource = response.data.color_source ?? (color ? "manual" : "blank");
    }
  }

  async function reorderSheets(orderedIds: number[]): Promise<void> {
    if (projectId.value === null) return;
    const request = captureMutationScope();
    const currentId = activeSheet.value?.workflowId;
    const response = await api.put<WorkflowListItem[]>(
      `/workflows/reorder-sheets?project_id=${projectId.value}`,
      { ordered_ids: orderedIds },
    );
    if (!request.isCurrent()) return;
    sheets.value = response.data.map(toSheet).sort((a, b) => a.sheetOrder - b.sheetOrder);
    const nextIndex = currentId
      ? sheets.value.findIndex((sheet) => sheet.workflowId === currentId)
      : -1;
    activeIndex.value = nextIndex >= 0 ? nextIndex : 0;
    persistActiveSheet();
  }

  async function deleteSheet(workflowId: number): Promise<void> {
    const request = captureMutationScope();
    const target = sheets.value.find((sheet) => sheet.workflowId === workflowId);
    if (target?.kind === "trial") {
      if (target.trialId) {
        await closeTrialTab(target.trialId);
      }
      return;
    }

    if (sheets.value.filter((sheet) => sheet.kind !== "trial").length <= 1) {
      throw new Error("Cannot delete the last sheet");
    }

    const deleteIndex = sheets.value.findIndex((sheet) => sheet.workflowId === workflowId);
    if (deleteIndex < 0) return;

    const currentWorkflowId = activeSheet.value?.workflowId;
    const wasActive = currentWorkflowId === workflowId;
    // ``activeSheetWasTrialOfDeleted`` covers the edge case where the
    // currently-active sheet is a TRIAL whose ``sourceWorkflowId`` is the
    // workflow being deleted. The cascade loop below will splice that
    // active trial sheet out, and the wasActive flag (computed above)
    // will be false because the trial's own workflowId differs from the
    // deleted workflow id. Without this flag the post-cascade
    // currentWorkflowId lookup returns -1 and activeIndex points at a
    // surprise sheet.
    const activeSheetWasTrialOfDeleted =
      activeSheet.value?.kind === "trial" && activeSheet.value?.sourceWorkflowId === workflowId;
    // R4: conversation cleanup is handled by the server's cascade
    // chain (workflow → advisor_memory_node → advisor_topic), so the
    // frontend no longer needs to chase the channel/conversation
    // pointer.  When the AdvisorChannel table is finally retired, the
    // server's workflow-delete handler will also drop any orphan rows.
    await api.delete(`/workflows/${workflowId}`);
    if (!request.isCurrent()) return;
    useProjectStore().removeWorkflowFromCurrentProject(workflowId);
    sheets.value.splice(deleteIndex, 1);

    // Cascade-drop trial sheets that pointed at the deleted source workflow.
    // Without this they remain in the tab list as orphans whose
    // ``sourceWorkflowId`` no longer resolves — activating them then calls
    // ``loadWorkflow(deletedId)`` which 404s. Walk indices high-to-low so
    // the running splice doesn't shift positions we still need to read.
    let activeShift = 0;
    for (let i = sheets.value.length - 1; i >= 0; i -= 1) {
      const candidate = sheets.value[i];
      if (candidate.kind === "trial" && candidate.sourceWorkflowId === workflowId) {
        sheets.value.splice(i, 1);
        if (i < activeIndex.value) activeShift += 1;
      }
    }

    if (wasActive || activeSheetWasTrialOfDeleted) {
      // Either the active sheet WAS the deleted workflow, or it was a
      // trial whose source got cascade-deleted out from under it. In
      // both cases the active sheet no longer exists in the array, so
      // we need to land on a sensible neighbour rather than letting the
      // currentWorkflowId lookup below (which would return -1) leave
      // activeIndex pointing at a surprise sheet.
      const nextIndex = Math.min(deleteIndex, sheets.value.length - 1);
      activeIndex.value = nextIndex;
      persistActiveSheet();
      const nextSheet = sheets.value[nextIndex];
      await useWorkflowStore().loadWorkflow(nextSheet.workflowId);
      // Switch the Sherpa Advisor to the next sheet's channel — without this,
      // the advisor remains bound to the deleted sheet's channel (now cascaded
      // away in the DB), and the next prompt 404s or orphans data.
      await syncAdvisorForSheet(nextSheet);
    } else {
      if (deleteIndex < activeIndex.value) {
        activeIndex.value -= 1;
      }
      if (activeShift > 0) {
        activeIndex.value = Math.max(0, activeIndex.value - activeShift);
      }
      if (currentWorkflowId) {
        const nextIndex = sheets.value.findIndex((sheet) => sheet.workflowId === currentWorkflowId);
        activeIndex.value = nextIndex >= 0 ? nextIndex : activeIndex.value;
      }
      persistActiveSheet();
    }
    await refreshSheets();
  }

  async function openTrialTab(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- trial tabs reuse WorkflowInspector's node-detail payload.
    trialData: any,
    sourceWorkflowId: number,
    tabColor: string | null,
  ): Promise<WorkbookSheet> {
    const sourceNodeId = String(trialData?.id ?? "");
    const sourceSheet = sheets.value.find(
      (sheet) => sheet.kind !== "trial" && sheet.workflowId === sourceWorkflowId,
    );
    const existingIndex = sheets.value.findIndex(
      (sheet) =>
        sheet.kind === "trial" &&
        sheet.sourceWorkflowId === sourceWorkflowId &&
        sheet.sourceNodeId === sourceNodeId,
    );

    if (existingIndex >= 0) {
      const existing = sheets.value[existingIndex];
      existing.trialData = trialData;
      existing.tabColor = tabColor;
      await switchSheet(existingIndex);
      return existing;
    }

    trialCounter.value += 1;
    const trialId = `trial-${sourceWorkflowId}-${sourceNodeId}-${trialCounter.value}`;
    const sheet: WorkbookSheet = {
      kind: "trial",
      workflowId: -trialCounter.value,
      trialId,
      sourceWorkflowId,
      sourceNodeId,
      name: `Trial: ${trialData?.label || sourceNodeId || "Node"}`,
      purpose: sourceSheet?.purpose ?? "analysis",
      tabColor,
      tabColorOverride: null,
      colorSource: "data",
      primaryDataSourceId: sourceSheet?.primaryDataSourceId,
      dataSourceIds: sourceSheet?.dataSourceIds ?? [],
      advisorChannelId: sourceSheet?.advisorChannelId ?? null,
      sheetOrder: sheets.value.length,
      trialData,
    };

    sheets.value.push(sheet);
    await switchSheet(sheets.value.length - 1);
    return sheet;
  }

  async function closeTrialTab(trialId: string): Promise<void> {
    const request = switchScope.begin();
    // Match strictly on trialId AND kind === "trial". The previous fallback
    // to `String(sheet.workflowId) === trialId` could collide when the caller
    // passed a stringified negative workflowId (e.g. "-1"), closing the wrong
    // trial tab.
    const index = sheets.value.findIndex(
      (sheet) => sheet.kind === "trial" && sheet.trialId === trialId,
    );
    if (index < 0) return;

    const sheet = sheets.value[index];
    const wasActive = index === activeIndex.value;
    sheets.value.splice(index, 1);

    if (!wasActive) {
      if (index < activeIndex.value) activeIndex.value -= 1;
      return;
    }

    const sourceIndex = sheet.sourceWorkflowId
      ? sheets.value.findIndex(
          (item) => item.kind !== "trial" && item.workflowId === sheet.sourceWorkflowId,
        )
      : -1;
    const nextIndex = sourceIndex >= 0 ? sourceIndex : Math.min(index, sheets.value.length - 1);
    if (nextIndex >= 0) {
      activeIndex.value = nextIndex;
      persistActiveSheet();
      const nextSheet = sheets.value[nextIndex];
      if (nextSheet.kind !== "trial") {
        const workflowStore = useWorkflowStore();
        if (workflowStore.hasUnsavedChanges && workflowStore.workflowId !== null) {
          await workflowStore.saveWorkflow({ createVersion: false });
        }
        if (!request.isCurrent()) return;
        await workflowStore.loadWorkflow(nextSheet.workflowId, undefined, request.isCurrent);
      }
      if (!request.isCurrent()) return;
      await syncAdvisorForSheet(nextSheet);
    } else {
      activeIndex.value = 0;
    }
  }

  function setLastSelectedNodeId(workflowId: number, nodeId: string | null): void {
    const sheet = sheets.value.find((s) => s.workflowId === workflowId);
    if (sheet) {
      sheet.lastSelectedNodeId = nodeId || undefined;
    }
  }

  return {
    sheets,
    activeIndex,
    activeSheet,
    activeTrialSheet,
    projectId,
    isLoading,
    loadSheets,
    refreshSheets,
    selectWorkflowSheet,
    addSheet,
    switchSheet,
    duplicateSheet,
    openVersionAsSheet,
    openTemplateAsSheet,
    renameSheet,
    setSheetColor,
    syncSavedSheetMetadata,
    reorderSheets,
    deleteSheet,
    openTrialTab,
    closeTrialTab,
    setLastSelectedNodeId,
  };
});
