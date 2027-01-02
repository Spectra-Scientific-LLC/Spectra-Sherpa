import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { defineComponent, h, nextTick, onUnmounted, reactive } from "vue";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { enableGuiTrace, flushGuiTrace, resetGuiTrace } from "@/lib/guiTrace";
import { WorkflowValidationError } from "@/utils/errors";
import { registerContextualActions, removeContextualActions } from "@/composables/useContextualActions";
import {
  dataSelectionReceiptStorageKey,
  storeDataSelectionReceipt,
} from "@/utils/workflowDataSelection";

enableAutoUnmount(afterEach);

const lifecycleCounts = reactive({
  toolbarUnmounts: 0,
  inspectorUnmounts: 0,
});

const workbookStore = reactive({
  isLoading: false,
  sheets: [
    {
      kind: "workflow",
      workflowId: 101,
      name: "PCA Sheet",
      purpose: "analysis",
      tabColor: null,
      sheetOrder: 0,
    },
    {
      kind: "trial",
      workflowId: -1,
      trialId: "trial-101-pca-1",
      sourceWorkflowId: 101,
      sourceNodeId: "pca_1",
      name: "Trial: PCA",
      purpose: "analysis",
      tabColor: null,
      sheetOrder: 1,
      trialData: { id: "pca_1", label: "PCA", type: "model.pca", params: { n_components: 3 } },
    },
  ],
  activeIndex: 1,
  projectId: 1,
  isLoading: false,
  get activeSheet() {
    return this.sheets[this.activeIndex] ?? null;
  },
  get activeTrialSheet() {
    return this.activeSheet?.kind === "trial" ? this.activeSheet : null;
  },
  loadSheets: vi.fn(),
  switchSheet: vi.fn(),
  addSheet: vi.fn(),
  duplicateSheet: vi.fn(),
  renameSheet: vi.fn(),
  setSheetColor: vi.fn(),
  reorderSheets: vi.fn(),
  deleteSheet: vi.fn(),
  openTrialTab: vi.fn(),
  closeTrialTab: vi.fn(async () => {
    workbookStore.sheets.splice(1, 1);
    workbookStore.activeIndex = 0;
  }),
  setLastSelectedNodeId: vi.fn(),
});

const workflowStore = reactive({
  isLoading: false,
  nodes: [{ id: "pca_1", type: "model.pca", x: 0, y: 0, params: { n_components: 3 } }],
  edges: [],
  workflowId: 101,
  workflowName: "PCA Sheet",
  workflowHash: null,
  workflowWarnings: [] as string[],
  hasFoldValidationPlan: false,
  hasUnsavedChanges: false,
  isWorkflowStale: false,
  markWorkflowStale: vi.fn(),
  setNodes: vi.fn((nodes) => {
    workflowStore.nodes = nodes;
  }),
  setEdges: vi.fn((edges) => {
    workflowStore.edges = edges;
  }),
  saveWorkflow: vi.fn(),
  loadWorkflow: vi.fn(),
  clearWorkflow: vi.fn(),
  updateNode: vi.fn(),
  executeNode: vi.fn(async () => ({ status: "completed" })),
  addNode: vi.fn(),
  getNodeMetadata: vi.fn(() => ({ label: "PCA" })),
  validateNodeParams: vi.fn(() => []),
  executeWorkflow: vi.fn(),
  exportToPython: vi.fn(),
  exportToNotebook: vi.fn(),
  downloadZipBundle: vi.fn(),
});

const workflowBuilderConfigStore = {
  autoExecute: { __v_isRef: true, value: false },
};

const projectStore = reactive({
  currentProjectId: 1,
  currentProject: {
    id: 1,
    name: "Iris PCA",
    experiment_count: 2,
    workflows: [
      {
        id: 101,
        primary_data_source_id: 702,
        data_source_ids: [702],
      },
    ],
    data_sources: [
      {
        id: 701,
        display_name: "Iris",
      },
      {
        id: 702,
        display_name: "Synthetic Atmospheric FTIR",
      },
    ],
  },
  projects: [{ id: 1 }],
  recentProjects: [{ id: 1 }],
  getLastActiveProjectId: vi.fn(() => 1),
  fetchProject: vi.fn(async () => projectStore.currentProject),
  fetchProjects: vi.fn(),
  createProject: vi.fn(),
  selectProject: vi.fn(),
  exportProject: vi.fn(async () => undefined),
  error: null as string | null,
});

const routeQuery = reactive<Record<string, string>>({ project_id: "1" });
const routeLeaveGuards: Array<() => Promise<boolean>> = [];

vi.mock("vue-router", () => ({
  RouterLink: defineComponent({ props: ["to"], setup(props, { slots }) {
    return () => h("a", { href: props.to }, slots.default?.());
  } }),
  useRoute: () => ({ query: routeQuery }),
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(async ({ query }) => {
      Object.keys(routeQuery).forEach((key) => {
        delete routeQuery[key];
      });
      Object.assign(routeQuery, query);
    }),
  }),
  onBeforeRouteLeave: vi.fn((guard: () => Promise<boolean>) => {
    routeLeaveGuards.push(guard);
  }),
}));

const confirmAction = vi.hoisted(() => vi.fn(async () => false));
vi.mock("@/composables/useConfirmAction", () => ({ useConfirmAction: () => confirmAction }));

const toastAdd = vi.hoisted(() => vi.fn());
const toastRemove = vi.hoisted(() => vi.fn());
vi.mock("primevue/usetoast", () => ({
  useToast: () => ({ add: toastAdd, remove: toastRemove }),
}));

vi.mock("@/stores/workbook", () => ({
  useWorkbookStore: () => workbookStore,
}));

vi.mock("@/stores/runs", () => ({
  useRunsStore: () => ({
    saveRun: vi.fn(),
  }),
}));

vi.mock("@/stores/workflow", () => ({
  useWorkflowStore: () => workflowStore,
}));

const authStore = reactive({ user: { id: 1 }, sessionRevision: "session-1" });
vi.mock("@/stores/auth", () => ({ useAuthStore: () => authStore }));

vi.mock("@/stores/workflowBuilderConfig", () => ({
  useWorkflowBuilderConfigStore: () => workflowBuilderConfigStore,
}));

vi.mock("@/stores/sherpa", () => ({
  useSherpaStore: () => ({
    compactConversationMemory: vi.fn(),
  }),
}));

vi.mock("@/stores/experiment", () => ({
  useExperimentStore: () => ({
    experiments: [],
    fetchExperiments: vi.fn(),
  }),
}));

const refreshAfterRun = vi.hoisted(() => vi.fn());
vi.mock("@/stores/projectProvenance", () => ({
  useProjectProvenanceStore: () => ({ refreshAfterRun }),
}));

vi.mock("@/stores/project", () => ({
  useProjectStore: () => projectStore,
}));

vi.mock("@/stores/clipboard", () => ({
  useClipboardStore: () => ({
    set: vi.fn(),
    get: vi.fn(() => null),
  }),
}));

vi.mock("@/stores/advisor", () => ({
  useAdvisorStore: () => ({
    activeNodeId: null,
    switchScope: vi.fn(),
    activeNode: null,
    topics: [],
    activeTopicId: null,
  }),
}));

const ButtonStub = defineComponent({
  name: "PrimeButtonStub",
  props: {
    label: { type: String, default: "" },
    disabled: { type: Boolean, default: false },
  },
  emits: ["click"],
  template: `<button :disabled="disabled" @click="$emit('click', $event)">{{ label }}</button>`,
});

const PassiveStub = defineComponent({
  name: "PassiveStub",
  template: `<div><slot /></div>`,
});

const ExportMenuStub = defineComponent({
  name: "ExportMenuStub",
  props: { model: { type: Array, default: () => [] } },
  setup(props) {
    return () => h("div", { "data-testid": "export-menu" },
      (props.model as Array<{ label?: string; command?: () => void }>).filter((item) => item.label).map((item) =>
        h("button", { onClick: item.command }, item.label),
      ),
    );
  },
});

const WorkflowToolbarStub = defineComponent({
  name: "WorkflowToolbar",
  setup(_props, { attrs }) {
    onUnmounted(() => {
      lifecycleCounts.toolbarUnmounts += 1;
    });
    return () => h("aside", { ...attrs, "data-testid": "workflow-toolbar" }, "ADD NODES");
  },
});

const inspectorExecute = vi.fn();
const WorkflowInspectorStub = defineComponent({
  name: "WorkflowInspector",
  props: {
    executionDisabled: { type: Boolean, default: false },
    executionDisabledReason: { type: String, default: "" },
  },
  emits: ["open-trial", "close"],
  setup(props, { attrs, expose }) {
    expose({ executeNode: inspectorExecute });
    onUnmounted(() => {
      lifecycleCounts.inspectorUnmounts += 1;
    });
    return () =>
      h(
        "aside",
        {
          ...attrs,
          "data-testid": "workflow-inspector",
          "data-execution-disabled": String(props.executionDisabled),
          "data-execution-disabled-reason": props.executionDisabledReason,
        },
        "Inspector",
      );
  },
});

const NodeDetailViewStub = defineComponent({
  name: "NodeDetailView",
  emits: ["close", "save"],
  template: `<main data-testid="node-detail-view"><button data-testid="close-detail" @click="$emit('close')">Close</button></main>`,
});

const WorkflowCanvasStub = defineComponent({
  name: "WorkflowCanvas",
  template: `<main data-testid="workflow-canvas">Canvas</main>`,
});

const WorkbookSheetTabsStub = defineComponent({
  name: "WorkbookSheetTabs",
  emits: ["open-template-picker"],
  template: `<nav data-testid="workbook-tabs"><button data-testid="tab-analysis-starter" @click="$emit('open-template-picker')">Analysis Starter</button></nav>`,
});

const TemplatePickerDialogStub = defineComponent({
  name: "TemplatePickerDialog",
  props: {
    visible: { type: Boolean, default: false },
    dataSelection: { type: Object, default: null },
    preferredTemplateSlug: { type: String, default: null },
  },
  emits: ["sheet-opened"],
  template: `<section data-testid="template-picker" :data-visible="String(visible)" :data-datasets="String(dataSelection?.datasets?.length ?? 0)" :data-preferred-template-slug="preferredTemplateSlug || ''"><button data-testid="sheet-opened" @click="$emit('sheet-opened')">opened</button>{{ dataSelection?.datasets?.[0]?.dataset_name ?? "" }}</section>`,
});

async function mountBuilder() {
  const { default: WorkflowBuilderContent } =
    await import("@/views/workflow-builder/WorkflowBuilderContent.vue");

  return mount(WorkflowBuilderContent, {
    global: {
      stubs: {
        Button: ButtonStub,
        Checkbox: PassiveStub,
        Menu: ExportMenuStub,
        TieredMenu: PassiveStub,
        OverlayPanel: PassiveStub,
        WorkbookSheetTabs: WorkbookSheetTabsStub,
        WorkflowToolbar: WorkflowToolbarStub,
        WorkflowCanvas: WorkflowCanvasStub,
        WorkflowInspector: WorkflowInspectorStub,
        NodeDetailView: NodeDetailViewStub,
        TemplatePickerDialog: TemplatePickerDialogStub,
      },
    },
  });
}

describe("WorkflowBuilderContent trial/detail layout", () => {
  it("shows a contextual refusal in one dismissible toast without changing the page content", async () => {
    const message = "These held-out samples have already been evaluated or observed. " +
      "Another design cannot score them again in this project.";
    registerContextualActions("test-refusal", [{
      id: "review-calibration",
      label: "Review calibration",
      surfaces: ["workflow"],
      available: () => true,
      execute: async () => { throw new Error(message); },
    }], () => true);
    workbookStore.activeIndex = 0;
    try {
      const wrapper = await mountBuilder();
      await flushPromises();
      toastAdd.mockClear();
      await wrapper.get(".contextual-actions button").trigger("click");
      await flushPromises();

      expect(toastAdd).toHaveBeenCalledTimes(1);
      expect(toastAdd).toHaveBeenCalledWith({ severity: "error", detail: message });
      expect(wrapper.text()).not.toContain(message);
      wrapper.unmount();
      expect(toastRemove).toHaveBeenCalledWith({ severity: "error", detail: message });
    } finally {
      removeContextualActions("test-refusal");
    }
  });

  it("waits for sheet ownership, shows a pending run and links only current results", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    const run = () => wrapper.get('[data-action="run_workflow"]');
    try {
      workflowStore.workflowId = 999;
      await nextTick();
      expect(run().attributes("disabled")).toBeDefined();
      Object.assign(workflowStore, { workflowId: 101, isExecuting: true });
      await nextTick();
      expect(run().text()).toContain("Running");
      expect(run().attributes("disabled")).toBeDefined();
      Object.assign(workflowStore, { isExecuting: false, restoredRunId: 74 });
      await nextTick();
      expect(wrapper.get('[data-action="inspect_run"]').text()).toBe("Inspect");
      expect(run().element.closest(".responsive-header-actions__primary")).not.toBeNull();
      expect(wrapper.get('[data-action="inspect_run"]').element.closest(".responsive-header-actions__after")).not.toBeNull();
      workflowStore.isWorkflowStale = true;
      await nextTick();
      expect(wrapper.find('[data-action="inspect_run"]').exists()).toBe(false);
    } finally {
      Object.assign(workflowStore, { workflowId: 101, isExecuting: false, restoredRunId: null, isWorkflowStale: false });
      wrapper.unmount();
    }
  });

  it("refreshes project availability when a run returns", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    workflowStore.executeWorkflow.mockResolvedValueOnce({ status: "completed" });
    await wrapper.findAll("button").find(button => button.text() === "Run")!.trigger("click");
    await flushPromises();
    expect(refreshAfterRun).toHaveBeenCalledWith(projectStore.currentProjectId);
    wrapper.unmount();
  });

  it("notifies a preflight refusal once, without a second Execution Failed toast", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    toastAdd.mockClear();
    const message = "Scale / Center: fit after Train/Test Split, using training rows only.";
    workflowStore.executeWorkflow.mockImplementationOnce(async () => {
      workflowStore.workflowWarnings = [message];
      await nextTick();
      throw new WorkflowValidationError([message]);
    });
    await wrapper.findAll("button").find(button => button.text() === "Run")!.trigger("click");
    await flushPromises();
    expect(toastAdd).toHaveBeenCalledTimes(1);
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({
      summary: "Workflow needs attention", severity: "warn", detail: message,
    }));
    workflowStore.executeWorkflow.mockRejectedValueOnce(new WorkflowValidationError([message]));
    await wrapper.findAll("button").find(button => button.text() === "Run")!.trigger("click");
    await flushPromises();
    expect(toastAdd).toHaveBeenCalledTimes(2);
    expect(toastAdd).toHaveBeenLastCalledWith(expect.objectContaining({ detail: message }));
    wrapper.unmount();
  });

  it("sends new warnings to notifications once without inserting header prose", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    toastAdd.mockClear();
    workflowStore.workflowWarnings = ["Input Spectra is not connected"];
    await nextTick();
    expect(wrapper.find('[aria-label="Workflow warnings"]').exists()).toBe(false);
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ severity: "warn", detail: "Input Spectra is not connected" }));
    toastAdd.mockClear();
    workflowStore.workflowWarnings = ["Input Spectra is not connected"];
    await nextTick();
    expect(toastAdd).not.toHaveBeenCalled();
    workflowStore.workflowWarnings = [];
    await nextTick();
    workflowStore.workflowWarnings = ["Input Spectra is not connected"];
    await nextTick();
    expect(toastAdd).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
  it("keeps a refused project out of the editor and offers recovery", async () => {
    routeQuery.project_id = "999999";
    projectStore.selectProject.mockImplementationOnce(async () => undefined);
    const wrapper = await mountBuilder();
    await flushPromises();
    expect(wrapper.get('[aria-label="Project unavailable"]').text()).toContain('The project may have been removed, or you may lack access.');
    expect(wrapper.text()).toContain('Back to Dashboard');
    expect(wrapper.find('.canvas-container').exists()).toBe(false);
    expect(workbookStore.loadSheets).not.toHaveBeenCalled();
    projectStore.selectProject.mockClear();
    const retry = wrapper.findAll('button').find(button => button.text() === 'Retry project')!;
    await retry.trigger('click');
    await flushPromises();
    expect(projectStore.selectProject).toHaveBeenCalledWith(999999);
    projectStore.currentProjectId = 7;
    await flushPromises();
    expect(workbookStore.loadSheets).toHaveBeenCalledWith(7);
    expect(wrapper.find('[aria-label="Project unavailable"]').exists()).toBe(false);
    expect(wrapper.find('.canvas-container').exists()).toBe(true);
    wrapper.unmount();
  });
  it("shows an interrupted load instead of an empty successful workbook", async () => {
    workbookStore.activeIndex = 0;
    workbookStore.loadSheets.mockImplementationOnce(async () => { workbookStore.projectId = null as unknown as number; });
    const wrapper = await mountBuilder();
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("interrupted");
    expect(wrapper.text()).toContain("Reload workbook");
    wrapper.unmount();
  });

  it("retries the selected project rather than a stale project deep link", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    workbookStore.loadSheets.mockRejectedValueOnce(new Error("temporary failure"));
    projectStore.currentProjectId = 7;
    await flushPromises();
    expect(routeQuery.project_id).toBe("7");
    expect(wrapper.get('[role="alert"]').text()).toContain("temporary failure");
    routeQuery.project_id = "1"; // stale history entry must not redirect Retry
    projectStore.selectProject.mockClear();
    const retry = wrapper.findAll("button").find(button => button.text() === "Reload workbook")!;
    await retry.trigger("click");
    await flushPromises();
    expect(projectStore.selectProject).toHaveBeenCalledWith(7);
    expect(projectStore.selectProject).not.toHaveBeenCalledWith(1);
    wrapper.unmount();
  });
  it("keeps canvas input and Run unavailable until retained workbook hydration completes", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    try {
      await flushPromises();
      workbookStore.isLoading = true;
      await nextTick();
      expect(wrapper.get(".canvas-container").attributes("aria-busy")).toBe("true");
      expect(wrapper.getComponent({ name: "WorkflowCanvas" }).attributes()).toHaveProperty("inert");
      expect(wrapper.get('[data-action="run_workflow"]').attributes("disabled")).toBeDefined();
      workbookStore.isLoading = false;
      await nextTick();
      expect(wrapper.get(".canvas-container").attributes("aria-busy")).toBe("false");
      expect(wrapper.getComponent({ name: "WorkflowCanvas" }).attributes("inert")).toBeUndefined();
    } finally {
      workbookStore.isLoading = false;
      wrapper.unmount();
    }
  });
  it("routes the canvas Run Node command through the selected Inspector's validation", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.nodes = [{ id: "pca_1", type: "model.pca", x: 0, y: 0, params: { n_components: 3 } }];
    const wrapper = await mountBuilder();
    try {
      await flushPromises();
      inspectorExecute.mockClear();
      workflowStore.executeNode.mockClear();
      wrapper.getComponent({ name: "WorkflowCanvas" }).vm.$emit("run-node", "pca_1");
      await flushPromises();
      expect(inspectorExecute).toHaveBeenCalledOnce();
      expect(workflowStore.executeNode).not.toHaveBeenCalled();
      wrapper.getComponent({ name: "WorkflowCanvas" }).vm.$emit("run-node", "missing-node");
      await flushPromises();
      expect(inspectorExecute).toHaveBeenCalledOnce();
    } finally {
      wrapper.unmount();
    }
  });
  // Compile the builder once up front: its cold transform takes seconds and
  // otherwise counts against the first test's timeout under a loaded run.
  beforeAll(async () => {
    await import("@/views/workflow-builder/WorkflowBuilderContent.vue");
  }, 60_000);

  beforeEach(() => {
    authStore.user = { id: 1 };
    authStore.sessionRevision = "session-1";
    routeQuery.project_id = "1";
    delete routeQuery.fromDataSelection;
    delete routeQuery.selection;
    window.sessionStorage.clear();
    window.localStorage.clear();
    projectStore.currentProjectId = 1;
    workbookStore.projectId = 1;
    lifecycleCounts.toolbarUnmounts = 0;
    lifecycleCounts.inspectorUnmounts = 0;
    routeLeaveGuards.length = 0;
    confirmAction.mockReset();
    confirmAction.mockResolvedValue(false);
    workflowStore.workflowId = 101;
    workflowStore.workflowWarnings = [];
    toastAdd.mockClear();
    workflowStore.workflowHash = null;
    workflowStore.hasUnsavedChanges = false;
    workflowStore.hasFoldValidationPlan = false;
    projectStore.error = null;
    projectStore.exportProject.mockClear();
    workflowStore.validateNodeParams.mockReturnValue([]);
    workbookStore.sheets = [
      {
        kind: "workflow",
        workflowId: 101,
        name: "PCA Sheet",
        purpose: "analysis",
        tabColor: null,
        sheetOrder: 0,
      },
      {
        kind: "trial",
        workflowId: -1,
        trialId: "trial-101-pca-1",
        sourceWorkflowId: 101,
        sourceNodeId: "pca_1",
        name: "Trial: PCA",
        purpose: "analysis",
        tabColor: null,
        sheetOrder: 1,
        trialData: { id: "pca_1", label: "PCA", type: "model.pca", params: { n_components: 3 } },
      },
    ];
    workbookStore.activeIndex = 1;
    vi.clearAllMocks();
  });

  it("exports a campaign-derived sheet only through the project archive that retains its fold plan", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.hasFoldValidationPlan = true;
    const wrapper = await mountBuilder();
    await flushPromises();

    const actions = wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions");
    const exports = actions.find((item: { label?: string }) => item.label === "Export").items;
    const labels = exports.map((item: { label?: string }) => item.label);
    expect(labels).toContain("Project package (.sherpa)");
    expect(labels).toContain("Code export unavailable — fold validation");
    for (const label of ["Workflow Python (.py)", "Download Bundle (.zip)", "Jupyter Notebook (.ipynb)"]) {
      expect(exports.find((item: { label?: string }) => item.label === label)).toMatchObject({ disabled: true });
    }
    await exports.find((item: { label?: string }) => item.label === "Project package (.sherpa)").command();
    expect(projectStore.exportProject).toHaveBeenCalledWith(1);
    wrapper.unmount();
  });

  it("keeps standalone export formats for sheets without a fold plan", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();

    const actions = wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions");
    const exports = actions.find((item: { label?: string }) => item.label === "Export").items;
    expect(exports.map((item: { label?: string }) => item.label)).toEqual(expect.arrayContaining([
      "Workflow Python (.py)", "Jupyter Notebook (.ipynb)", "Download Bundle (.zip)", "Project package (.sherpa)",
    ]));
    wrapper.unmount();
  });

  it("creates Peak Finding with only current catalog defaults", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.getNodeMetadata.mockReturnValue({
      label: "Peak Finding",
      parameters: [
        { name: "distance", default: 10 },
        { name: "prominence", default: null },
        { name: "consensus_tolerance", default: 0 },
      ],
    } as never);
    const wrapper = await mountBuilder();
    wrapper.getComponent(WorkflowToolbarStub).vm.$emit("add-node", "analysis.peak_finding");
    await flushPromises();
    expect(workflowStore.addNode).toHaveBeenCalledWith(
      expect.objectContaining({
        type: "analysis.peak_finding",
        params: { distance: 10, consensus_tolerance: 0 },
      }),
    );
    wrapper.unmount();
    workflowStore.getNodeMetadata.mockReturnValue({ label: "PCA" });
  });

  it("mounts a workflow on HTTP where randomUUID is unavailable", async () => {
    workbookStore.activeIndex = 0;
    vi.stubGlobal("crypto", { getRandomValues: crypto.getRandomValues.bind(crypto) });
    let wrapper: Awaited<ReturnType<typeof mountBuilder>> | undefined;
    try {
      wrapper = await mountBuilder();
      expect(wrapper.get('[data-testid="workflow-canvas"]').exists()).toBe(true);
    } finally {
      wrapper?.unmount();
      vi.unstubAllGlobals();
    }
  });

  it("loads the selected project's workbook instead of retaining the previous canvas", async () => {
    workbookStore.projectId = 1;
    projectStore.currentProjectId = 1;
    const wrapper = await mountBuilder();
    await flushPromises();
    vi.clearAllMocks();

    projectStore.currentProjectId = 2;
    await flushPromises();

    expect(workflowStore.clearWorkflow).toHaveBeenCalledOnce();
    expect(workbookStore.loadSheets).toHaveBeenCalledWith(2);
    wrapper.unmount();
  });

  it("shows the exact My Dataset handoff without claiming that execution is already bound", async () => {
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "selection-test-1";
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v3",
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: "selection-test-1",
        project_id: 1,
        datasets: [
          {
            experiment_id: 27,
            dataset_name: "Lavender Essential Oil FTIR Corpus v1",
            selection: "subset",
            selected_file_count: 3,
            file_ids: [101, 104, 107],
            file_paths: ["raw/ESL__B1.spa", "raw/ELF__B1.spa", "raw/ELS__B1.spa"],
            stage: "raw",
          },
        ],
        target_authority: {
          schema_version: "spectrasherpa-target-authority/1",
          column: "claimed_botanical_group",
          target_type: "categorical",
          units: null,
          source_digest: "a".repeat(64),
        },
        group: "block",
      }),
    );

    const wrapper = await mountBuilder();
    await flushPromises();

    const handoff = wrapper.get('[aria-label="My Dataset selection"]');
    expect(handoff.text()).toContain("3 files selected");
    expect(handoff.text()).toContain("Choose Analysis Starter to create a workflow using this selection");
    expect(handoff.text()).toContain("block requested for grouping");
    expect(handoff.text()).not.toContain("will be offered");
    expect(handoff.text()).toContain("Pending: Lavender Essential Oil FTIR Corpus v1");
    expect(
      wrapper.get('[data-testid="workflow-inspector"]').attributes("data-execution-disabled"),
    ).toBe("true");
    wrapper.unmount();
  });

  it("fails closed when an incoming selection receipt is missing or belongs to another tab", async () => {
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "selection-for-this-tab";
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v3",
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: "selection-from-another-tab",
        project_id: 1,
        datasets: [
          {
            experiment_id: 44,
            dataset_name: "Stale selection",
            selection: "all",
            selected_file_count: 80,
            file_ids: null,
            file_paths: null,
            stage: "raw",
          },
        ],
        target_authority: null,
        group: null,
      }),
    );

    const wrapper = await mountBuilder();
    await flushPromises();

    expect(wrapper.get('[aria-label="My Dataset selection unavailable"]').text()).toContain(
      "missing, expired, or belongs to another browser tab",
    );
    expect(
      wrapper.get('[data-testid="workflow-inspector"]').attributes("data-execution-disabled"),
    ).toBe("true");
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "Run")
        ?.attributes(),
    ).toHaveProperty("disabled");
    const actions = wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions");
    expect(actions.find((item: { label?: string }) => item.label === "Analysis Starter").disabled).toBe(true);
    wrapper.unmount();
  });

  it("opens each pending route against its own immutable dataset receipt", async () => {
    const selection = (receiptId: string, experimentId: number, datasetName: string) => ({
      schema_version: "spectra-my-dataset-workflow-selection/3" as const,
      receipt_id: receiptId,
      project_id: 1,
      datasets: [
        {
          experiment_id: experimentId,
          dataset_name: datasetName,
          selection: "all" as const,
          selected_file_count: 1,
          file_ids: null,
          file_paths: null,
          stage: "raw" as const,
        },
      ],
      target_authority: null,
      group: null,
    });
    storeDataSelectionReceipt(selection("receipt-wine", 11, "Wine"));
    storeDataSelectionReceipt(selection("receipt-uv", 12, "UV spectra"));
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "receipt-wine";

    const wineTab = await mountBuilder();
    await flushPromises();
    expect(wineTab.get('[aria-label="My Dataset selection"]').text()).toContain(
      "Pending: Wine",
    );
    expect(wineTab.text()).not.toContain("Pending: UV spectra");
    wineTab.unmount();

    routeQuery.selection = "receipt-uv";
    const uvTab = await mountBuilder();
    await flushPromises();
    expect(uvTab.get('[aria-label="My Dataset selection"]').text()).toContain(
      "Pending: UV spectra",
    );
    expect(uvTab.text()).not.toContain("Pending: Wine");
    uvTab.unmount();
  });

  it("traces each rendered loading predicate after flush and deduplicates unchanged snapshots", async () => {
    resetGuiTrace();
    const send = vi.fn().mockResolvedValue(undefined);
    enableGuiTrace(send);
    projectStore.currentProjectId = null;
    let finish!: () => void;
    projectStore.selectProject.mockImplementationOnce(async (id: number) => {
      await new Promise<void>(resolve => { finish = resolve; });
      projectStore.currentProjectId = id;
    });
    const wrapper = await mountBuilder();
    await flushPromises();
    const snapshots = async () => {
      await flushGuiTrace();
      return send.mock.calls.flatMap(([body]) => body.events).filter(e => e.operation === "workflow_loading");
    };
    expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(true);
    expect((await snapshots()).at(-1)).toMatchObject({ state: "start", workbook_context_ready: false, workbook_loading: false, workflow_loading: false });
    finish(); await flushPromises();
    expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(false);
    expect((await snapshots()).at(-1)).toMatchObject({ state: "ok", workbook_context_ready: true, workbook_loading: false, workflow_loading: false, workflow_id: 101 });
    for (const [store, field] of [[workbookStore, "workbook_loading"], [workflowStore, "workflow_loading"]] as const) {
      store.isLoading = true; await nextTick();
      expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(true);
      expect((await snapshots()).at(-1)).toMatchObject({ state: "start", [field]: true });
      const count = (await snapshots()).length;
      store.isLoading = true; await nextTick();
      expect((await snapshots()).length).toBe(count);
      store.isLoading = false; await nextTick();
      expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(false);
      expect((await snapshots()).at(-1)).toMatchObject({ state: "ok", [field]: false });
    }
    wrapper.unmount(); resetGuiTrace();
  });

  it("resolves a pending receipt after a cold tab hydrates its routed project", async () => {
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "receipt-cold-tab";
    projectStore.currentProjectId = null;
    let finishHydration!: () => void;
    const hydration = new Promise<void>((resolve) => {
      finishHydration = resolve;
    });
    projectStore.selectProject.mockImplementationOnce(async (projectId: number) => {
      await hydration;
      projectStore.currentProjectId = projectId;
    });
    storeDataSelectionReceipt({
      schema_version: "spectra-my-dataset-workflow-selection/3",
      receipt_id: "receipt-cold-tab",
      project_id: 1,
      datasets: [
        {
          experiment_id: 11,
          dataset_name: "Wine",
          selection: "all",
          selected_file_count: 1,
          file_ids: null,
          file_paths: null,
          stage: "raw",
        },
      ],
      target_authority: null,
      group: null,
    });

    const wrapper = await mountBuilder();
    await flushPromises();

    expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="My Dataset selection unavailable"]').exists()).toBe(false);
    finishHydration();
    await flushPromises();

    expect(projectStore.selectProject).toHaveBeenCalledWith(1);
    expect(wrapper.find('[aria-label="Loading workflow"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="My Dataset selection unavailable"]').exists()).toBe(false);
    expect(wrapper.get('[aria-label="My Dataset selection"]').text()).toContain(
      "Pending: Wine",
    );

    const starter = wrapper.get<HTMLButtonElement>('[data-action="open_analysis_starters"]');
    workbookStore.isLoading = true;
    await nextTick();
    expect(starter.element.disabled).toBe(true);
    expect(starter.attributes("data-guidance-ready")).toBeUndefined();
    workbookStore.isLoading = false;
    await nextTick();
    expect(starter.element.disabled).toBe(false);
    wrapper.unmount();
  });

  it("names the active sheet data source instead of repeating a stale project-derived identity", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();

    const identity = wrapper.get(".workspace-page-identity").text();
    expect(identity).toBe("Synthetic Atmospheric FTIR · 1 step");
    expect(wrapper.find('[aria-label="Workflow workspace context"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("shows the sheet once and keeps its SHA out of the subtitle", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.workflowHash = "a".repeat(64);
    const wrapper = await mountBuilder();
    await flushPromises();

    const header = wrapper.get(".workspace-page-header");
    expect(header.get("h1").text()).toBe("PCA Sheet");
    expect(header.get(".workspace-page-identity").text()).not.toContain("PCA Sheet");
    expect(header.text()).not.toContain("a".repeat(64));
    wrapper.unmount();
  });

  it("carries the retained My Dataset selection into Analysis Starter opened from workbook tabs", async () => {
    workbookStore.activeIndex = 0;
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v3",
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: "selection-test-2",
        project_id: 1,
        datasets: [
          {
            experiment_id: 44,
            dataset_name: "Eigenvector Corn M5",
            selection: "all",
            selected_file_count: 80,
            file_ids: null,
            file_paths: null,
            stage: "raw",
          },
        ],
        target_authority: null,
        group: null,
      }),
    );

    const wrapper = await mountBuilder();
    await flushPromises();

    expect(wrapper.find('[aria-label="My Dataset selection"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="template-picker"]').attributes("data-datasets")).toBe("0");

    await wrapper.get('[data-testid="tab-analysis-starter"]').trigger("click");
    await nextTick();

    const picker = wrapper.get('[data-testid="template-picker"]');
    expect(picker.attributes("data-visible")).toBe("true");
    expect(picker.attributes("data-datasets")).toBe("1");
    expect(picker.text()).toContain("Eigenvector Corn M5");
    wrapper.unmount();
  });

  it("keeps the Dashboard recommendation behind an explicit starter action", async () => {
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "selection-test-3";
    workbookStore.activeIndex = 0;
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v3",
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: "selection-test-3",
        project_id: 1,
        datasets: [
          {
            experiment_id: 44,
            dataset_name: "Lavender",
            selection: "subset",
            selected_file_count: 3,
            file_ids: [101, 102, 103],
            file_paths: ["raw/a.spa", "raw/b.spa", "raw/c.spa"],
            stage: "raw",
          },
        ],
        target_authority: null,
        group: null,
      }),
    );
    window.sessionStorage.setItem("sherpa:data-entry-mode", "analysis-starter");
    window.sessionStorage.setItem("sherpa:data-entry-project-id", "1");
    window.sessionStorage.setItem(
      "sherpa:data-entry-dataset-intent",
      JSON.stringify({
        schema_version: "spectra-analysis-starter-dataset-intent/1",
        project_id: 1,
        dataset_id: "builtin:lavender-essential-oil-v1",
        source: "builtin",
        name: "lavender-essential-oil-v1",
        label: "Lavender",
        template_slug: "pca",
      }),
    );

    const wrapper = await mountBuilder();
    await flushPromises();

    const picker = wrapper.get('[data-testid="template-picker"]');
    expect(picker.attributes("data-visible")).toBe("false");
    expect(picker.attributes("data-preferred-template-slug")).toBe("pca");
    await wrapper.get('[data-testid="tab-analysis-starter"]').trigger("click");
    await nextTick();
    expect(picker.attributes("data-visible")).toBe("true");
    expect(picker.attributes("data-preferred-template-slug")).toBe("pca");

    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    projectStore.fetchProject.mockRejectedValueOnce(new Error("summary temporarily unavailable"));
    await wrapper.get('[data-testid="sheet-opened"]').trigger("click");
    await flushPromises();

    expect(projectStore.fetchProject).toHaveBeenCalledWith(1);
    expect(warn).toHaveBeenCalledWith(
      "Failed to refresh project summary after opening workflow sheet",
    );
    expect(window.sessionStorage.getItem("sherpa:data-entry-mode")).toBeNull();
    expect(routeQuery.fromDataSelection).toBeUndefined();
    expect(routeQuery.selection).toBeUndefined();
    expect(wrapper.find('[aria-label="My Dataset selection"]').exists()).toBe(false);
    expect(sessionStorage.getItem(dataSelectionReceiptStorageKey("selection-test-3"))).toBeNull();
    warn.mockRestore();
    wrapper.unmount();
  });

  it("uses the project's goal plan as the starter when no session handoff exists", async () => {
    const receipt = (id: string) =>
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: id,
        project_id: 1,
        datasets: [
          {
            experiment_id: 44,
            dataset_name: "Olive oil",
            selection: "all",
            selected_file_count: 3,
            file_ids: null,
            file_paths: null,
            stage: "raw",
          },
        ],
        target_authority: null,
        group: null,
      });
    const original = projectStore.currentProject;
    projectStore.currentProject = {
      ...original,
      goal_plan: { template_slug: "classification_plsda" },
    } as typeof original;
    try {
      routeQuery.fromDataSelection = "1";
      routeQuery.selection = "selection-goal-1";
      window.sessionStorage.setItem("spectra-my-dataset-workflow-selection-v3", receipt("selection-goal-1"));
      let wrapper = await mountBuilder();
      await flushPromises();
      let picker = wrapper.get('[data-testid="template-picker"]');
      expect(picker.attributes("data-visible")).toBe("false");
      expect(picker.attributes("data-preferred-template-slug")).toBe("classification_plsda");
      wrapper.unmount();

      // Opening the picker keeps the suggestion, but does not instantiate it.
      delete routeQuery.fromDataSelection;
      delete routeQuery.selection;
      wrapper = await mountBuilder();
      await flushPromises();
      await wrapper.get('[data-testid="tab-analysis-starter"]').trigger("click");
      await nextTick();
      picker = wrapper.get('[data-testid="template-picker"]');
      expect(picker.attributes("data-preferred-template-slug")).toBe("classification_plsda");
      wrapper.unmount();

      // Once a sheet came from a template, the plan stops standing in.
      projectStore.currentProject = {
        ...original,
        goal_plan: { template_slug: "classification_plsda" },
        workflows: [{ ...original.workflows[0], created_from_template_name: "Classification (PLS-DA)" }],
      } as typeof original;
      routeQuery.fromDataSelection = "1";
      routeQuery.selection = "selection-goal-2";
      window.sessionStorage.setItem("spectra-my-dataset-workflow-selection-v3", receipt("selection-goal-2"));
      wrapper = await mountBuilder();
      await flushPromises();
      expect(wrapper.get('[data-testid="template-picker"]').attributes("data-preferred-template-slug")).toBe("");
      wrapper.unmount();
    } finally {
      projectStore.currentProject = original;
    }
  });

  it("keeps Blank Analysis from reopening the starter picker after data selection", async () => {
    routeQuery.fromDataSelection = "1";
    routeQuery.selection = "selection-test-4";
    workbookStore.activeIndex = 0;
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v3",
      JSON.stringify({
        schema_version: "spectra-my-dataset-workflow-selection/3",
        receipt_id: "selection-test-4",
        project_id: 1,
        datasets: [
          {
            experiment_id: 44,
            dataset_name: "Lavender",
            selection: "all",
            selected_file_count: 33,
            file_ids: null,
            file_paths: null,
            stage: "raw",
          },
        ],
        target_authority: null,
        group: null,
      }),
    );
    window.sessionStorage.setItem("sherpa:data-entry-mode", "analysis-starter");
    window.sessionStorage.setItem("sherpa:data-entry-project-id", "1");
    window.sessionStorage.setItem(
      "sherpa:data-entry-dataset-intent",
      JSON.stringify({
        schema_version: "spectra-analysis-starter-dataset-intent/1",
        project_id: 1,
        dataset_id: "builtin:lavender-essential-oil-v1",
        source: "builtin",
        name: "lavender-essential-oil-v1",
        label: "Lavender",
        template_slug: null,
      }),
    );

    const wrapper = await mountBuilder();
    await flushPromises();

    const picker = wrapper.get('[data-testid="template-picker"]');
    expect(picker.attributes("data-visible")).toBe("false");
    expect(wrapper.find('[aria-label="My Dataset selection"]').exists()).toBe(true);
    expect(window.sessionStorage.getItem("sherpa:data-entry-mode")).toBeNull();
    wrapper.unmount();
  });

  it("removes the retired v1 My Dataset handoff state", async () => {
    window.sessionStorage.setItem(
      "spectra-my-dataset-workflow-selection-v1",
      JSON.stringify({ stale: true }),
    );

    const wrapper = await mountBuilder();
    await nextTick();

    expect(window.sessionStorage.getItem("spectra-my-dataset-workflow-selection-v1")).toBeNull();
    wrapper.unmount();
  });

  it("shows only the detail panel on a trial sheet while preserving ADD NODES state", async () => {
    const wrapper = await mountBuilder();
    await nextTick();

    const toolbar = wrapper.get('[data-testid="workflow-toolbar"]');
    const inspector = wrapper.get('[data-testid="workflow-inspector"]');

    expect(wrapper.get('[data-testid="node-detail-view"]').isVisible()).toBe(true);
    expect(wrapper.find('[data-testid="workflow-canvas"]').exists()).toBe(false);
    expect(toolbar.exists()).toBe(true);
    expect(toolbar.classes()).toContain("trial-hidden");
    expect(inspector.exists()).toBe(true);
    expect(inspector.classes()).toContain("trial-hidden");

    await wrapper.get('[data-testid="close-detail"]').trigger("click");
    await nextTick();

    expect(wrapper.find('[data-testid="node-detail-view"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="workflow-canvas"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="workflow-toolbar"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="workflow-toolbar"]').classes()).not.toContain("trial-hidden");
    expect(wrapper.get('[data-testid="workflow-inspector"]').classes()).not.toContain(
      "trial-hidden",
    );
    expect(lifecycleCounts.toolbarUnmounts).toBe(0);
    expect(lifecycleCounts.inspectorUnmounts).toBe(0);
  });

  it("applies a completed trial through retained node execution after restoring its sheet", async () => {
    workflowStore.executeNode.mockClear();
    const wrapper = await mountBuilder();
    await flushPromises();
    wrapper.getComponent(NodeDetailViewStub).vm.$emit("save", "pca_1", { n_components: 1 }, true);
    await flushPromises();
    expect(workflowStore.updateNode).toHaveBeenCalledWith("pca_1", { params: { n_components: 1 } });
    expect(workbookStore.activeSheet?.workflowId).toBe(101);
    expect(workflowStore.executeNode).toHaveBeenCalledExactlyOnceWith("pca_1");
    wrapper.unmount();
  });

  it("does not run trial settings in a different project after a delayed save", async () => {
    workflowStore.executeNode.mockClear();
    let finish!: () => void;
    const wrapper = await mountBuilder();
    await flushPromises();
    workflowStore.hasUnsavedChanges = true;
    workflowStore.saveWorkflow.mockImplementationOnce(() => new Promise<void>(resolve => { finish = resolve; }));
    wrapper.getComponent(NodeDetailViewStub).vm.$emit("save", "pca_1", { n_components: 1 }, true);
    await flushPromises();
    projectStore.currentProjectId = 2;
    finish();
    await flushPromises();
    expect(workflowStore.executeNode).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("refuses a graph replaced by another tab while returning from a trial", async () => {
    const wrapper = await mountBuilder();
    await flushPromises();
    const originalNodes = workflowStore.nodes;
    workbookStore.closeTrialTab.mockImplementationOnce(async () => {
      workbookStore.activeIndex = 0;
      workflowStore.nodes = originalNodes.map(node => ({ ...node, params: { n_components: 5 } }));
    });
    wrapper.getComponent(NodeDetailViewStub).vm.$emit("save", "pca_1", { n_components: 1 }, true);
    await flushPromises();
    expect(workflowStore.executeNode).not.toHaveBeenCalled();
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ summary: "Apply Trial Failed", detail: expect.stringContaining("workflow changed") }));
    workflowStore.nodes = originalNodes;
    wrapper.unmount();
  });

  it("preserves trial ownership on same-actor profile refresh but revokes it on session change", async () => {
    const wrapper = await mountBuilder();
    await flushPromises();
    const vm = wrapper.vm as unknown as { openTrialTab: (data: object) => Promise<void> };
    await vm.openTrialTab({ id: "pca_1" });
    const owner = workbookStore.openTrialTab.mock.calls.at(-1)![0].ownerId;
    authStore.user = { id: 1 };
    await nextTick();
    await vm.openTrialTab({ id: "pca_1" });
    expect(workbookStore.openTrialTab.mock.calls.at(-1)![0].ownerId).toBe(owner);
    authStore.sessionRevision = "session-2";
    await nextTick();
    await vm.openTrialTab({ id: "pca_1" });
    const nextOwner = workbookStore.openTrialTab.mock.calls.at(-1)![0].ownerId;
    expect(nextOwner).not.toBe(owner);
    authStore.user = { id: 2 };
    await nextTick();
    await vm.openTrialTab({ id: "pca_1" });
    expect(workbookStore.openTrialTab.mock.calls.at(-1)![0].ownerId).not.toBe(nextOwner);
    wrapper.unmount();
  });

  it("only lets the originating workbook execute a detached trial save", async () => {
    const first = await mountBuilder();
    const second = await mountBuilder();
    await flushPromises();
    // Exercise both real message handlers, as BroadcastChannel would.
    const firstVm = first.vm as unknown as { openTrialTab: (data: object) => Promise<void>; handleBroadcastMessage: (event: MessageEvent) => void };
    const secondVm = second.vm as unknown as typeof firstVm;
    await firstVm.openTrialTab({ id: "pca_1" });
    const payload = workbookStore.openTrialTab.mock.calls.at(-1)![0];
    const event = new MessageEvent("message", { data: {
      type: "node_params_updated", requestId: "detached-save", workflowId: 101,
      nodeId: "pca_1", params: { n_components: 1 }, ownerId: payload.ownerId, execute: true,
    } });
    firstVm.handleBroadcastMessage(event);
    secondVm.handleBroadcastMessage(event);
    await flushPromises();
    expect(workflowStore.executeNode).toHaveBeenCalledExactlyOnceWith("pca_1");
    first.unmount(); second.unmount();
  });

  it("keeps a managed-candidate authority inspectable but disables ordinary execution", async () => {
    workbookStore.sheets = [
      {
        kind: "workflow",
        workflowId: 202,
        name: "Harness candidate authority",
        purpose: "managed_candidate_authority",
        tabColor: null,
        sheetOrder: 0,
      },
    ];
    workbookStore.activeIndex = 0;

    const wrapper = await mountBuilder();
    await nextTick();

    expect(wrapper.get('[data-action="run_workflow"]').attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("Campaign candidate");
    expect(wrapper.get('[data-testid="workflow-canvas"]').isVisible()).toBe(true);
    expect(
      wrapper.get('[data-testid="workflow-inspector"]').attributes("data-execution-disabled"),
    ).toBe("true");
    expect(
      wrapper
        .get('[data-testid="workflow-inspector"]')
        .attributes("data-execution-disabled-reason"),
    ).toContain("only its Optimize campaign can run it");
  });

  it("flushes a pending autosave before route navigation without prompting", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.saveWorkflow.mockImplementationOnce(async () => {
      workflowStore.hasUnsavedChanges = false;
      return 101;
    });
    const wrapper = await mountBuilder();
    await flushPromises();

    workflowStore.hasUnsavedChanges = true;
    const guard = routeLeaveGuards.at(-1);
    expect(guard).toBeDefined();
    const allowed = await guard?.();

    expect(allowed).toBe(true);
    expect(workflowStore.saveWorkflow).toHaveBeenCalledWith({
      createVersion: false,
      projectId: 1,
    });
    expect(confirmAction).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("warns on tab close and offers an explicit Save action for unsaved edits", async () => {
    workbookStore.activeIndex = 0;
    const wrapper = await mountBuilder();
    await flushPromises();
    workflowStore.hasUnsavedChanges = true;
    await flushPromises();
    const closing = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(closing);
    expect(closing.defaultPrevented).toBe(true);
    expect(wrapper.find('[role="status"][aria-label="Unsaved changes"]').exists()).toBe(true);
    const actions = wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions");
    await actions.find((item: { label?: string }) => item.label === "Save").command();
    await flushPromises();
    expect(workflowStore.saveWorkflow).toHaveBeenCalled();
    wrapper.unmount();
  });

  it("prompts only after the route-time autosave genuinely fails", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.saveWorkflow.mockRejectedValueOnce(new Error("network unavailable"));
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const wrapper = await mountBuilder();
    await flushPromises();

    workflowStore.hasUnsavedChanges = true;
    const guard = routeLeaveGuards.at(-1);
    expect(guard).toBeDefined();
    const allowed = await guard?.();

    expect(allowed).toBe(false);
    expect(confirmAction).toHaveBeenCalledWith(
      expect.objectContaining({
        message: "Autosave failed. Your edits are preserved in this browser but are not saved to the server.",
        acceptLabel: "Leave page",
      }),
    );
    expect(wrapper.text()).toContain("Save failed");
    consoleError.mockRestore();
    wrapper.unmount();
  });

  it("deletes a node only after confirmation, and only from the workflow it was asked in", async () => {
    workbookStore.activeIndex = 0;
    const node = { id: "pca_1", type: "model.pca", x: 0, y: 0, params: { n_components: 3 } };
    workflowStore.nodes = [node];
    const wrapper = await mountBuilder();
    await flushPromises();
    const inspector = wrapper.getComponent({ name: "WorkflowInspector" });

    inspector.vm.$emit("delete-node", "pca_1");
    await flushPromises();
    expect(confirmAction).toHaveBeenCalledWith(expect.objectContaining({ title: "Delete node", destructive: true }));
    expect(workflowStore.nodes).toEqual([node]);

    // Another workflow with a node of the same id opens while the dialog is up.
    let accept!: (value: boolean) => void;
    confirmAction.mockImplementationOnce(() => new Promise<boolean>((resolve) => { accept = resolve; }));
    inspector.vm.$emit("delete-node", "pca_1");
    await flushPromises();
    workflowStore.workflowId = 202;
    accept(true);
    await flushPromises();
    expect(workflowStore.nodes).toEqual([node]);

    workflowStore.workflowId = 101;
    confirmAction.mockResolvedValueOnce(true);
    inspector.vm.$emit("delete-node", "pca_1");
    await flushPromises();
    expect(workflowStore.nodes).toEqual([]);
    workflowStore.nodes = [node];
    wrapper.unmount();
  });

  it("keeps an invalid workflow as a local draft without attempting autosave", async () => {
    workbookStore.activeIndex = 0;
    workflowStore.validateNodeParams.mockReturnValue([
      {
        param_name: "maximum",
        message: "Maximum Feature Coordinate must be greater than Minimum Feature Coordinate",
      },
    ]);
    const wrapper = await mountBuilder();
    await flushPromises();

    workflowStore.hasUnsavedChanges = true;
    const guard = routeLeaveGuards.at(-1);
    const allowed = await guard?.();

    expect(allowed).toBe(true);
    expect(workflowStore.saveWorkflow).not.toHaveBeenCalled();
    expect(confirmAction).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("offers a stale browser draft without silently replacing the saved workflow", async () => {
    workbookStore.activeIndex = 0;
    const key = "spectra_sherpa_workflow_draft_v1:1:1:101";
    localStorage.setItem(key, JSON.stringify({
      projectId: 1, workflowId: 101, workflowName: "Old draft", workflowDescription: "",
      nodes: [{ id: "deleted_node", type: "preprocess.derivative", params: {}, x: 0, y: 0 }], edges: [],
    }));
    const wrapper = await mountBuilder();
    await flushPromises();
    expect(wrapper.text()).toContain("Saved workflow shown — browser draft available.");
    expect(workflowStore.setNodes).not.toHaveBeenCalled();
    expect(workflowStore.saveWorkflow).not.toHaveBeenCalled();
    const actions = wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions");
    await actions.find((item: { label?: string }) => item.label === "Keep saved workflow").command();
    expect(localStorage.getItem(key)).toBeNull();
    expect(workflowStore.setNodes).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("keeps current execution badges when an obsolete draft matches the saved graph", async () => {
    workbookStore.activeIndex = 0;
    const key = "spectra_sherpa_workflow_draft_v1:1:1:101";
    localStorage.setItem(
      key,
      JSON.stringify({
        projectId: 1,
        workflowId: 101,
        workflowName: workflowStore.workflowName,
        workflowDescription: "",
        nodes: workflowStore.nodes.map((node) => ({
          ...node,
          executionState: { status: "error" },
        })),
        edges: workflowStore.edges,
      }),
    );
    const wrapper = await mountBuilder();
    await flushPromises();
    expect(localStorage.getItem(key)).toBeNull();
    expect(workflowStore.setNodes).not.toHaveBeenCalled();
    expect(workflowStore.markWorkflowStale).not.toHaveBeenCalled();
    expect(workflowStore.hasUnsavedChanges).toBe(false);
    wrapper.unmount();
  });

  it("does not offer the previous sheet's recovery draft after a starter replaces it", async () => {
    workbookStore.activeIndex = 0;
    const key = "spectra_sherpa_workflow_draft_v1:1:1:101";
    localStorage.setItem(key, JSON.stringify({
      projectId: 1, workflowId: 101, workflowName: "Recoverable previous sheet", workflowDescription: "",
      nodes: [{ id: "unsaved", type: "preprocess.derivative", params: {}, x: 0, y: 0 }], edges: [],
    }));
    const wrapper = await mountBuilder();
    await flushPromises();
    expect(wrapper.text()).toContain("Saved workflow shown — browser draft available.");
    workflowStore.workflowId = 999;
    await flushPromises();
    expect(wrapper.getComponent({ name: "WorkspacePageHeader" }).props("actions").some((item: { label?: string }) => item.label === "Restore draft")).toBe(false);
    expect(localStorage.getItem(key)).not.toBeNull();
    expect(workflowStore.setNodes).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});
