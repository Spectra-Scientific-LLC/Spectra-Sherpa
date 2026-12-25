import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { reactive } from "vue";
import PrimeVue from "primevue/config";
const m = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), runs: null as any, project: null as any }));
vi.mock("@/api/client", () => ({ default: { get: m.get, post: m.post } }));
vi.mock("primevue/usetoast", () => ({ useToast: () => ({ add: vi.fn() }) }));
vi.mock("@/stores/project", () => ({ useProjectStore: () => m.project }));
vi.mock("@/stores/runs", () => ({ useRunsStore: () => m.runs }));
vi.mock("@/stores/auth", () => ({ useAuthStore: () => ({ user: { id: 1 } }) }));
vi.mock("@/stores/workflow", () => ({ useWorkflowStore: () => ({ workflowId: null, nodes: [], edges: [] }) }));
vi.mock("@/stores/advisor", () => ({ useAdvisorStore: () => ({ switchScope: vi.fn() }) }));
vi.mock("@/composables/useAppConfig", () => ({ useAppConfig: () => ({ config: { value: {} }, appMode: { value: "local" }, isCapabilityDisabled: () => false }) }));
vi.mock("@/composables/useDemoMode", () => ({ useDemoMode: () => ({ isDemoMode: { value: false } }) }));
import BatchRunTab from "@/views/experiments/BatchRunTab.vue";
import ModelsContent from "@/views/models/ModelsContent.vue";

// Real history: the defect only appears when Back returns to a run-free address.
async function mountAt(start: string) {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: "/runs", component: ModelsContent }, { path: "/runs/:runId", component: ModelsContent },
  ] });
  await router.push(start);
  await router.isReady();
  const view = mount(RouterView, { global: { plugins: [router, PrimeVue], renderStubDefaultSlot: true,
    stubs: { WorkspaceHeader: true, WorkspaceContext: true, WorkspaceContextItem: true, RunDetailContent: true,
      EvidenceComparisonView: true, ComparisonPanel: true, QualificationApplications: true,
      QualificationPanel: true, SavedModelProjectTable: true, SavedModelQualification: true, Dialog: true,
      DataTable: true, Dropdown: true, Button: true, InputText: true, ProgressSpinner: true, Tag: true,
      Textarea: true, LabelChips: true },
    directives: { tooltip: () => undefined } } });
  await flushPromises();
  return { router, view };
}
const selectedTab = (view: ReturnType<typeof mount>) =>
  view.findAll('[role="tab"]').find(tab => tab.attributes("aria-selected") === "true")?.text();

describe("Runs → retained exclusions → Back", () => {
  beforeEach(() => {
    vi.clearAllMocks(); localStorage.clear();
    m.project = reactive({ ensureProjectForBrowserTab: vi.fn(), currentProjectId: 1, currentProject: { id: 1, name: "Corn" } });
    m.runs = reactive({ runs: [], total: 0, selectedRunIds: new Set([41, 42]), selectedCount: 2, runsLoading: false,
      comparison: { runs: [], metric_keys: [], diff: {} }, loadError: null, fetchProjectRuns: vi.fn(), resetProjectScope: vi.fn(), clearSelection: vi.fn() });
    m.get.mockImplementation(async (path: string) => ({ data: path === "/runs" ? { runs: [], total: 0 } : [] }));
  });

  it("opens a run deep link in Inspect without waiting for the run and model lists", async () => {
    // Hold both list requests open, as a slow hosted project does.
    m.runs.fetchProjectRuns = vi.fn(() => new Promise(() => {}));
    m.get.mockImplementation(() => new Promise(() => {}));
    const { view } = await mountAt("/runs/42?project=1");
    expect(selectedTab(view)).toBe("Inspect");
    expect(view.findComponent({ name: "RunDetailContent" }).exists()).toBe(true);
    expect(view.text()).not.toContain("Loading runs");
    view.unmount();
  });

  it("loads Batch only on first visit per project and keeps a running verification across tabs", async () => {
    localStorage.setItem("spectra_sherpa_runs_active_tab_v4_1_1", "batch");
    m.get.mockImplementation(async (path: string) => ({ data:
      path === "/workflows" ? [{ id: 2, name: "Soil PLS" }] :
      path === "/experiments" ? [{ id: 3, name: "Soil NIR" }] : [],
    }));
    const inventory = () => m.get.mock.calls.map(([path]) => path)
      .filter(path => path === "/workflows" || path.startsWith("/experiments"));
    const { router, view } = await mountAt("/runs/42?project=1");
    const select = async (tab: string) => {
      await router.push("/runs?tab=" + tab);
      await flushPromises();
    };
    expect(inventory()).toEqual([]);
    await select("run_history");
    expect(inventory()).toEqual([]);
    await select("batch");
    const expected = ["/workflows", "/experiments", "/experiments/3/dataset-views"];
    expect(inventory()).toEqual(expected);
    const batch = view.getComponent(BatchRunTab);
    await batch.get('input[value="run_workflow"]').setValue(true);
    await batch.get('[aria-label="Workflows"] input').setValue(true);
    await batch.get('[aria-label="Dataset definitions"] input').setValue(true);
    m.post.mockResolvedValueOnce({ data: { pairs: [{ compatible: true, receipt: "a".repeat(64) }] } });
    await batch.get(".batch-actions button-stub").trigger("click");
    await flushPromises();
    let finish!: () => void;
    m.post.mockReturnValueOnce(new Promise(resolve => { finish = () => resolve({ data: { batch_id: "done", results: [] } }); }));
    const running = batch.vm.primary.run();
    await select("run_history");
    await select("batch");
    expect(view.getComponent(BatchRunTab).element).toBe(batch.element);
    expect(batch.vm.primary.loading).toBe(true);
    expect(batch.text()).toContain("Soil PLS × Soil NIR");
    finish();
    await running;
    await flushPromises();
    expect(batch.text()).toContain("Batch done");
    expect(inventory()).toEqual(expected);

    await select("run_history");
    m.project.currentProjectId = 2;
    await flushPromises();
    expect(inventory()).toEqual(expected);
    await select("batch");
    expect(inventory()).toEqual([...expected, ...expected]);
    expect(m.get).toHaveBeenCalledWith("/experiments", { params: { project_id: 2 } });
    expect(view.getComponent(BatchRunTab).text()).toContain("Combinations (0)");
    view.unmount();
  });

  it.each([["run=42", "Inspect"], ["artifact=model-7", "Models"]])(
    "resolves %s before a remembered Batch can fetch inventory", async (link, tab) => {
      localStorage.setItem("spectra_sherpa_runs_active_tab_v4_1_1", "batch");
      m.runs.fetchProjectRuns = vi.fn(() => new Promise(() => {}));
      m.get.mockImplementation(() => new Promise(() => {}));
      const { view } = await mountAt("/runs?" + link);
      await flushPromises();
      expect(selectedTab(view)).toBe(tab);
      expect(m.get.mock.calls.map(([path]) => path)).not.toContain("/experiments");
      view.unmount();
    },
  );

  it("does not open a remembered Batch while selecting a deep-linked project for Inspect", async () => {
    localStorage.setItem("spectra_sherpa_runs_active_tab_v4_1_2", "batch");
    m.project.selectProject = async (id: number) => {
      m.project.currentProjectId = id;
      await flushPromises();
    };
    m.runs.fetchProjectRuns = vi.fn(() => new Promise(() => {}));
    const { view } = await mountAt("/runs?project=2&tab=inspect");
    await flushPromises();
    expect(selectedTab(view)).toBe("Inspect");
    expect(m.get.mock.calls.map(([path]) => path)).not.toContain("/experiments");
    view.unmount();
  });

  it("drops a late dataset list before fetching views after an off-tab project change", async () => {
    let finish!: () => void;
    m.get.mockImplementation((path: string) => path === "/experiments"
      ? new Promise(resolve => { finish = () => resolve({ data: [{ id: 9, name: "Previous project" }] }); })
      : Promise.resolve({ data: [] }));
    const { router, view } = await mountAt("/runs?project=1&tab=batch");
    await router.push("/runs?tab=run_history");
    await flushPromises();
    m.project.currentProjectId = 2;
    await flushPromises();
    finish();
    await flushPromises();
    expect(m.get.mock.calls.filter(([path]) => path === "/experiments")).toHaveLength(1);
    expect(m.get.mock.calls.map(([path]) => path)).not.toContain("/experiments/9/dataset-views");
    view.unmount();
  });

  it.each([
    ["History opened from the sidebar", "/runs", "History"],
    ["History", "/runs?tab=run_history", "History"],
    ["Compare", "/runs?tab=compare", "Compare"],
  ])("returns from a retained map to %s with its selections", async (_name, start, tab) => {
    const { router, view } = await mountAt(start);
    expect(selectedTab(view)).toBe(tab);
    await router.push("/runs/42?project=1&tab=inspect&view=Summary#retained-observation-exclusions");
    await flushPromises();
    expect(selectedTab(view)).toBe("Inspect");
    router.back();
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe(start);
    expect(selectedTab(view)).toBe(tab);
    expect(m.runs.clearSelection).not.toHaveBeenCalled();
    view.unmount();
  });

  it.each([["batch", "Batch"], ["compare", "Compare"]])(
    "returns from a retained map to the remembered %s tab of a bare /runs address", async (remembered, tab) => {
      localStorage.setItem("spectra_sherpa_runs_active_tab_v4_1_1", remembered);
      const { router, view } = await mountAt("/runs");
      expect(selectedTab(view)).toBe(tab);
      await router.push("/runs/42?project=1&tab=inspect&view=Summary#retained-observation-exclusions");
      await flushPromises();
      expect(selectedTab(view)).toBe("Inspect");
      router.back();
      await flushPromises();
      expect(router.currentRoute.value.fullPath).toBe("/runs");
      expect(selectedTab(view)).toBe(tab);
      view.unmount();
    },
  );

  it("opens the latest run for the project from a Results link on Models and preserves Back", async () => {
    m.get.mockImplementation(async (path: string) => ({
      data: path === "/runs" ? { runs: [{ id: 43 }], total: 1 } : [],
    }));
    const { router, view } = await mountAt("/runs?tab=models");
    await router.push("/runs?tab=inspect");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/runs/43?tab=inspect");
    expect(selectedTab(view)).toBe("Inspect");
    expect(m.get).toHaveBeenCalledWith("/runs", expect.objectContaining({
      params: expect.objectContaining({ project_id: 1, limit: 1 }),
    }));
    router.back();
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/runs?tab=models");
    expect(selectedTab(view)).toBe("Models");
    view.unmount();
  });

  it("keeps the inspected run when returning to Results from Models", async () => {
    const { router, view } = await mountAt("/runs/42?tab=inspect");
    await router.push("/runs?tab=models");
    await router.push("/runs?tab=inspect");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/runs/42?tab=inspect");
    expect(selectedTab(view)).toBe("Inspect");
    view.unmount();
  });

  it("still clears History/Compare selections when leaving for Models", async () => {
    const { router, view } = await mountAt("/runs?tab=run_history");
    await router.push("/runs?tab=models");
    await flushPromises();
    expect(selectedTab(view)).toBe("Models");
    expect(m.runs.clearSelection).toHaveBeenCalled();
    view.unmount();
  });
});
