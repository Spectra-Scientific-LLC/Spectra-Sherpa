import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import PrimeVue from "primevue/config";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useProjectStore } from "@/stores/project";
import { useWorkflowStore } from "@/stores/workflow";
import type { ProjectDetail } from "@/types";
import SimplifiedDashboard from "@/views/dashboard/SimplifiedDashboard.vue";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  toastAdd: vi.fn(),
  route: { hash: "#storage" },
}));

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  useRoute: () => mocks.route,
}));

vi.mock("primevue/usetoast", () => ({
  useToast: () => ({ add: mocks.toastAdd }),
}));

vi.mock("@/views/workflow-builder/TemplateGallery.vue", () => ({
  default: {
    name: "TemplateGallery",
    props: {
      selectedTemplateId: { type: Number, default: null },
      selectedDatasetId: { type: String, default: null },
      requireDatasetSelection: { type: Boolean, default: false },
      showHeader: { type: Boolean, default: true },
    },
    emits: ["select", "publicationView"],
    methods: {
      selectTemplate() {
        this.$emit("select", {
          id: 7,
          slug: "pca",
          name: "PCA",
          description: "Principal component analysis",
          category: "exploratory",
          status: "ready",
          status_detail: null,
          data_modalities: ["spectra"],
          template_data: { nodes: [], edges: [], status: "ready" },
          is_active: true,
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        });
      },
    },
    template:
      '<button data-test="template-start" :disabled="requireDatasetSelection && !selectedDatasetId" @click="selectTemplate">Start Template</button>',
  },
}));

const createdProject = (): ProjectDetail => ({
  id: 99,
  name: "Lavender Essential Oil FTIR Corpus v1 PCA",
  description: null,
  parent_id: null,
  metadata: {},
  technique: "FTIR",
  sample_type: null,
  experiment_count: 0,
  workflow_count: 0,
  script_count: 0,
  model_count: 0,
  children_count: 0,
  created_at: "2026-09-01T00:00:00Z",
  updated_at: "2026-09-01T00:00:00Z",
  experiments: [],
  data_sources: [],
  workflows: [],
  advisor_channels: [],
  scripts: [],
  models: [],
  children: [],
});

describe("SimplifiedDashboard analysis starters", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
    window.sessionStorage.clear();
  });

  it.each(["", "#archive", "#storage"])(
    "keeps project actions and redirects legacy Storage links (%s)",
    async (hash) => {
      mocks.route.hash = hash;
      const projectStore = useProjectStore();
      const workflowStore = useWorkflowStore();
      vi.spyOn(projectStore, "ensureProjectForBrowserTab").mockResolvedValue(null);
      vi.spyOn(projectStore, "fetchProjects").mockResolvedValue(undefined);
      vi.spyOn(projectStore, "fetchArchivedProjects").mockResolvedValue([]);
      vi.spyOn(projectStore, "createProject").mockImplementation(async () => {
        const project = createdProject();
        projectStore.currentProjectId = project.id;
        return project;
      });
      vi.spyOn(projectStore, "fetchProject").mockResolvedValue(createdProject());
      vi.spyOn(workflowStore, "fetchTemplates").mockResolvedValue([]);
      vi.spyOn(workflowStore, "fetchCompatibilityMatrix").mockResolvedValue(null);
      vi.spyOn(workflowStore, "instantiateTemplate").mockResolvedValue({
        workflowId: 123,
        projectId: 99,
        slug: "pca",
      });
      workflowStore.compatibilityMatrix = {
        schema_version: "spectra-sherpa-reference-template-matrix/1",
        dataset_count: 4,
        template_count: 1,
        pair_count: 4,
        datasets: [
          {
            source: "builtin",
            name: "lavender-essential-oil-v1",
            dataset_id: "builtin:lavender-essential-oil-v1",
            label: "Lavender Essential Oil FTIR Corpus v1",
            technique: "FTIR",
          },
          {
            source: "synthetic",
            name: "Synthetic_atmospheric-6",
            dataset_id: "synthetic:Synthetic_atmospheric-6",
            label: "Synthetic atmospheric mixture",
          },
          {
            source: "sklearn",
            name: "iris",
            dataset_id: "sklearn:iris",
            label: "Iris",
          },
          {
            source: "registered",
            name: "public-corn-m5-moisture-v1",
            dataset_id: "registered:public-corn-m5-moisture-v1",
            label: "Eigenvector Corn M5",
            availability: "exact_user_acquisition_required",
          },
        ],
        matrix: [],
      };

      const wrapper = mount(SimplifiedDashboard, {
        global: {
          plugins: [PrimeVue],
          stubs: {
            Button: {
              props: ["label", "disabled", "loading"],
              emits: ["click"],
              template:
                '<button :disabled="disabled" @click="$emit(\'click\', $event)">{{ label }}</button>',
            },
            Dialog: {
              props: ["visible"],
              template: '<div v-if="visible"><slot /></div>',
            },
            Dropdown: {
              props: ["modelValue", "options", "optionLabel", "optionValue", "placeholder"],
              emits: ["update:modelValue"],
              methods: {
                updateValue(event: Event) {
                  this.$emit("update:modelValue", (event.target as HTMLSelectElement).value);
                },
              },
              template:
                '<select data-test="dataset-dropdown" :value="modelValue || \'\'" @change="updateValue"><option value="">{{ placeholder }}</option><option v-for="option in options" :key="option.value" :value="option.value">{{ option.label }}</option></select>',
            },
            InputText: true,
            Tag: true,
          },
        },
      });
      await flushPromises();
      const tabs = wrapper.findAll('[role="tab"]');
      expect(tabs.map((tab) => tab.text())).toEqual(["Starter", "My Project", "Archive"]);
      expect(wrapper.findAll('.workspace-header .responsive-header-actions__primary button, .workspace-header .responsive-header-actions__full button').map(button => button.text())).toEqual(["New Analysis", "Import Project", "Inspect archive"]);
      const archiveChooser = wrapper.get('input[accept=".sherpa,.spectrapy,.zip"]');
      const openArchiveChooser = vi.spyOn(archiveChooser.element as HTMLInputElement, "click").mockImplementation(() => {});
      await wrapper.findAll('.workspace-header .responsive-header-actions__primary button, .workspace-header .responsive-header-actions__full button')[1].trigger("click");
      expect(openArchiveChooser).toHaveBeenCalledOnce();
      expect(wrapper.find('.current-strip__meta button').exists()).toBe(false);
      if (hash === "#storage") {
        expect(mocks.routerReplace).toHaveBeenCalledWith({ path: "/settings", query: { tab: "storage" }, hash: "" });
      } else if (hash === "#archive") {
        expect(tabs[2].attributes("aria-selected")).toBe("true");
      } else {
        expect(tabs[1].attributes("aria-selected")).toBe("true");
        expect(wrapper.findAll('[role="tabpanel"]')[2].attributes("style")).toContain("display: none");
      }
      expect(wrapper.find("#storage").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("Reclaim Storage");

      await wrapper
        .findAll("button")
        .find((button) => button.text() === "New Analysis")!
        .trigger("click");
      expect(wrapper.get('.starter-card button').attributes('disabled')).toBeUndefined();
      expect(wrapper.get('[data-test="template-start"]').attributes('disabled')).toBeDefined();
      await wrapper.get('.starter-card button').trigger('click');
      await flushPromises();
      expect(projectStore.createProject).toHaveBeenLastCalledWith(expect.objectContaining({
        name: 'Blank project', metadata: undefined,
      }));
      expect(mocks.routerPush).toHaveBeenLastCalledWith('/project');
      expect(window.sessionStorage.getItem('sherpa:data-entry-dataset-intent')).toBeNull();
      await wrapper.findAll('button').find(button => button.text() === 'New Analysis')!.trigger('click');
      expect(wrapper.text()).toContain("Synthetic atmospheric mixture · Spectra Scientific synthetic benchmarks");
      expect(wrapper.text()).toContain("Iris · scikit-learn datasets");
      expect(wrapper.text()).toContain("Eigenvector Corn M5 · User-acquired Eigenvector datasets · Needs file import");
      await wrapper.get('[data-test="dataset-dropdown"]').setValue("registered:public-corn-m5-moisture-v1");
      await wrapper.get('.starter-card button').trigger('click');
      await flushPromises();
      expect(projectStore.createProject).toHaveBeenLastCalledWith(expect.objectContaining({
        name: 'Blank project', metadata: undefined,
      }));
      await wrapper.findAll('button').find(button => button.text() === 'New Analysis')!.trigger('click');
      expect(wrapper.get('[data-test="template-start"]').attributes('disabled')).toBeDefined();
      await wrapper.get('[data-test="dataset-dropdown"]').setValue("registered:public-corn-m5-moisture-v1");
      expect(wrapper.get('.dataset-import-notice').text()).toContain("import the provider file before running");
      await wrapper.get('.dataset-import-notice button').trigger('click');
      await flushPromises();
      expect(mocks.routerPush).toHaveBeenLastCalledWith({ path: '/data', query: { tab: 'import' } });
      expect(projectStore.createProject).toHaveBeenLastCalledWith(expect.objectContaining({
        name: 'Eigenvector Corn M5 analysis',
      }));
      await wrapper.findAll('button').find(button => button.text() === 'New Analysis')!.trigger('click');
      await wrapper
        .get('[data-test="dataset-dropdown"]')
        .setValue("builtin:lavender-essential-oil-v1");
      await wrapper.get('[data-test="template-start"]').trigger("click");
      await flushPromises();

      expect(projectStore.createProject).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Lavender Essential Oil FTIR Corpus v1 PCA",
          metadata: {
            analysis_starter: expect.objectContaining({
              dataset_id: "builtin:lavender-essential-oil-v1",
              source: "builtin",
              name: "lavender-essential-oil-v1",
              template_slug: "pca",
            }),
          },
        }),
      );
      expect(workflowStore.instantiateTemplate).not.toHaveBeenCalled();
      expect(window.sessionStorage.getItem("sherpa:data-entry-mode")).toBe("analysis-starter");
      expect(mocks.routerPush).toHaveBeenCalledWith({ path: "/data", query: { tab: "import" } });

      await tabs[2].trigger("click");
      await tabs[1].trigger("click");
      expect(mocks.routerReplace).toHaveBeenLastCalledWith({ hash: "" });
      projectStore.projectListLoading = true;
      await flushPromises();
      expect(wrapper.text()).toContain("Loading projects");
      expect(wrapper.text()).not.toContain("0 projects");
      projectStore.projectListLoading = false;
      projectStore.projectListError = "Access expired";
      await flushPromises();
      expect(wrapper.text()).toContain("Access expired");
      expect(wrapper.text()).not.toContain("No projects yet.");
      projectStore.projectListError = null;
      projectStore.projects = [{ ...createdProject(), version_count: 0 }];
      projectStore.currentProjectId = 99;
      await flushPromises();
      expect(wrapper.find('.project-card[role="button"]').exists()).toBe(false);
      await wrapper.get('[aria-label="Open project Lavender Essential Oil FTIR Corpus v1 PCA"]').trigger('click');
      expect(mocks.routerPush).toHaveBeenLastCalledWith('/project');
      const select = vi.spyOn(projectStore, 'selectProject').mockResolvedValue(undefined);
      projectStore.currentProjectId = null;
      await flushPromises();
      await wrapper.get('.project-open').trigger('click');
      expect(select).toHaveBeenCalledWith(99);
      await wrapper.get('[aria-label="Archive project"]').trigger("click");
      expect(wrapper.text()).toContain("You can restore it from Archive");

      projectStore.archivedProjects = [{ ...createdProject(), version_count: 0 }];
      await flushPromises();
      await tabs[2].trigger("click");
      expect(mocks.routerReplace).toHaveBeenLastCalledWith({ hash: "#archive" });
      await wrapper
        .findAll("button")
        .find((button) => button.text() === "Permanently delete")!
        .trigger("click");
      expect(wrapper.text()).toContain("internal read-only provenance record");
    },
  );
});

describe("SimplifiedDashboard publication starters", () => {
  const publicationStarter = (extra: Record<string, unknown> = {}) => ({
    id: 41,
    slug: "pub-klaverdijk-2025-yeast-ethanol",
    name: "Klaverdijk 2025 Yeast",
    description: "Re-run",
    category: "calibration",
    status: "ready",
    status_detail: null,
    template_data: {
      nodes: [],
      edges: [],
      status: "ready",
      publication: {
        status: "reproduced",
        citation: "Klaverdijk et al. (2025)",
        doi: "10.1007/s00216-025-05768-5",
        dataset_id: "prepared-yeast-bioreactor-fermentation",
        protocol: "p",
        result: "r",
        comparisons: [{ metric: "RMSECV", paper: "4.34", sherpa: "4.15" }],
      },
    },
    is_active: true,
    created_at: "2026-12-10T00:00:00Z",
    updated_at: "2026-12-10T00:00:00Z",
    ...extra,
  });

  async function mountDashboard() {
    setActivePinia(createPinia());
    vi.clearAllMocks();
    mocks.route.hash = "";
    const projectStore = useProjectStore();
    const workflowStore = useWorkflowStore();
    vi.spyOn(projectStore, "ensureProjectForBrowserTab").mockResolvedValue(null);
    vi.spyOn(projectStore, "fetchProjects").mockResolvedValue(undefined);
    vi.spyOn(projectStore, "fetchArchivedProjects").mockResolvedValue([]);
    vi.spyOn(projectStore, "createProject").mockResolvedValue(createdProject());
    vi.spyOn(projectStore, "fetchProject").mockResolvedValue(createdProject());
    projectStore.currentProjectId = 99;
    vi.spyOn(workflowStore, "fetchTemplates").mockResolvedValue([]);
    vi.spyOn(workflowStore, "fetchCompatibilityMatrix").mockResolvedValue(null);
    const wrapper = mount(SimplifiedDashboard, {
      global: {
        plugins: [PrimeVue],
        stubs: {
          Button: {
            props: ["label", "disabled", "loading"],
            emits: ["click"],
            template: '<button :disabled="disabled" @click="$emit(\'click\', $event)">{{ label }}</button>',
          },
          Dialog: { props: ["visible"], template: '<div v-if="visible"><slot /></div>' },
          Dropdown: true,
          InputText: true,
          Tag: true,
        },
      },
    });
    await flushPromises();
    await wrapper.findAll("button").find((button) => button.text() === "New Analysis")!.trigger("click");
    return { wrapper, projectStore };
  }

  it.each([false, true])("reports an owned detail failure after creation (publication %s)", async (publication) => {
    const { wrapper, projectStore } = await mountDashboard();
    const api = (await import("@/api/client")).default;
    const get = vi.spyOn(api, "get").mockResolvedValue({ data: { ...createdProject(), version_count: 0 } });
    const archive = vi.spyOn(projectStore, "archiveProject").mockResolvedValue(true);
    vi.mocked(projectStore.fetchProject).mockResolvedValueOnce(null);
    projectStore.error = "Detail unavailable";
    if (publication) wrapper.getComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    else await wrapper.get(".starter-card button").trigger("click");
    await flushPromises();
    expect(projectStore.createProject).toHaveBeenCalledOnce();
    expect(wrapper.findComponent({ name: "TemplateGallery" }).exists()).toBe(false);
    expect(mocks.toastAdd).toHaveBeenCalledWith(expect.objectContaining({
      summary: "Analysis Not Started", detail: expect.stringContaining("Detail unavailable"),
    }));
    expect(archive).toHaveBeenCalledTimes(publication ? 1 : 0);
    expect(mocks.routerPush).not.toHaveBeenCalled();
    get.mockRestore();
    wrapper.unmount();
  });

  it("hides unrelated data and blank actions during publication launch and ignores duplicate starts", async () => {
    const { wrapper, projectStore } = await mountDashboard();
    const workbook = (await import("@/stores/workbook")).useWorkbookStore();
    vi.spyOn(workbook, "loadSheets").mockResolvedValue(undefined);
    const instantiate = vi.spyOn(workbook, "openTemplateAsSheet").mockResolvedValue(undefined as never);
    const gallery = wrapper.getComponent({ name: "TemplateGallery" });
    gallery.vm.$emit("publicationView", true);
    await flushPromises();
    expect(wrapper.find("#analysis-dataset").exists()).toBe(false);
    expect(wrapper.find(".starter-card").exists()).toBe(false);
    gallery.vm.$emit("select", publicationStarter());
    gallery.vm.$emit("select", publicationStarter());
    await flushPromises();
    expect(projectStore.createProject).toHaveBeenCalledOnce();
    expect(instantiate).toHaveBeenCalledOnce();
    wrapper.unmount();
  });

  it("does not reclaim selection after a delayed project creation", async () => {
    const { wrapper, projectStore } = await mountDashboard();
    let finish!: (value: ProjectDetail) => void;
    vi.mocked(projectStore.createProject).mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    wrapper.getComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    await flushPromises();
    projectStore.currentProjectId = 100;
    finish(createdProject());
    await flushPromises();
    expect(projectStore.fetchProject).not.toHaveBeenCalledWith(99);
    expect(projectStore.currentProjectId).toBe(100);
    expect(mocks.routerPush).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("does not launch into the next project after a workspace switch", async () => {
    const { wrapper, projectStore } = await mountDashboard();
    const workbook = (await import("@/stores/workbook")).useWorkbookStore();
    vi.spyOn(workbook, "loadSheets").mockImplementation(async () => { projectStore.currentProjectId = 100; });
    const instantiate = vi.spyOn(workbook, "openTemplateAsSheet").mockResolvedValue(undefined as never);
    wrapper.getComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    await flushPromises();
    expect(workbook.loadSheets).toHaveBeenCalledWith(99);
    expect(instantiate).not.toHaveBeenCalled();
    expect(mocks.routerPush).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("never creates a project for a publication starter this site cannot launch", async () => {
    const { wrapper, projectStore } = await mountDashboard();
    wrapper
      .findComponent({ name: "TemplateGallery" })
      .vm.$emit("select", publicationStarter({ example_unavailable_reason: "Example import is unavailable on the demo." }));
    await flushPromises();
    expect(projectStore.createProject).not.toHaveBeenCalled();
    expect(mocks.toastAdd).toHaveBeenCalledWith(
      expect.objectContaining({ summary: "Starter Unavailable", detail: "Example import is unavailable on the demo." }),
    );
  });

  it.each([
    ["  Öland field study  ", "Öland field study"],
    ["  ", "Klaverdijk 2025 Yeast"],
  ])("uses the entered project name or falls back to the publication starter name", async (input, expected) => {
    const { wrapper, projectStore } = await mountDashboard();
    const { useWorkbookStore } = await import("@/stores/workbook");
    const workbook = useWorkbookStore();
    vi.spyOn(workbook, "loadSheets").mockResolvedValue(undefined as never);
    vi.spyOn(workbook, "openTemplateAsSheet").mockResolvedValue(undefined as never);
    wrapper.findComponent("#new-analysis-project-name").vm.$emit("update:modelValue", input);
    wrapper.findComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    await flushPromises();
    expect(projectStore.createProject).toHaveBeenCalledWith(expect.objectContaining({ name: expected }));
  });

  it("keeps a committed starter active when both workbook reads fail", async () => {
    const { wrapper, projectStore } = await mountDashboard();
    const api = (await import("@/api/client")).default;
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: { id: 108, name: "Example" } });
    const get = vi.spyOn(api, "get").mockResolvedValueOnce({ data: [] })
      .mockRejectedValue(new Error("workbook reload failed"));
    const archive = vi.spyOn(projectStore, "archiveProject").mockResolvedValue(true);
    wrapper.findComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    await flushPromises();
    expect(post).toHaveBeenCalledOnce();
    expect(get.mock.calls.filter(([path]) => path === "/workflows")).toHaveLength(3);
    expect(archive).not.toHaveBeenCalled();
    expect(mocks.toastAdd).toHaveBeenCalledWith(expect.objectContaining({ detail: "workbook reload failed" }));
    post.mockRestore();
    get.mockRestore();
    wrapper.unmount();
  });

  it.each([0, 1, undefined])("archives only a verified empty starter (workflows %s)", async (count) => {
    const { useWorkbookStore } = await import("@/stores/workbook");
    const { wrapper, projectStore } = await mountDashboard();
    const api = (await import("@/api/client")).default;
    const get = vi.spyOn(api, "get").mockResolvedValue({
      data: { ...createdProject(), workflow_count: count, version_count: 0 },
    });
    const workbook = useWorkbookStore();
    vi.spyOn(workbook, "loadSheets").mockResolvedValue(undefined as never);
    vi.spyOn(workbook, "openTemplateAsSheet").mockRejectedValue(new Error("Example import failed"));
    const archive = vi.spyOn(projectStore, "archiveProject").mockResolvedValue(true);
    wrapper.findComponent({ name: "TemplateGallery" }).vm.$emit("select", publicationStarter());
    await flushPromises();
    expect(projectStore.createProject).toHaveBeenCalledOnce();
    if (count === 0) expect(archive).toHaveBeenCalledWith(99);
    else expect(archive).not.toHaveBeenCalled();
    get.mockRestore();
    expect(mocks.routerPush).not.toHaveBeenCalledWith("/workflow");
    expect(mocks.toastAdd).toHaveBeenCalledWith(
      expect.objectContaining({ summary: "Analysis Not Started", detail: count === 0 ? "Example import failed The empty project was archived." : "Example import failed" }),
    );
  });
});
