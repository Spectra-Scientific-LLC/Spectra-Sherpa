import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { describe, expect, it, vi } from "vitest";

import {
  templateProvenance,
  templatePublication,
  useTemplateProvenanceFilter,
} from "@/composables/useTemplateProvenanceFilter";
import { useWorkflowStore } from "@/stores/workflow";
import type { WorkflowTemplate } from "@/stores/workflow-types";
import TemplateGallery from "@/views/workflow-builder/TemplateGallery.vue";

vi.mock("@/composables/useAppConfig", () => ({ useAppConfig: () => ({ isFeatureEnabled: () => false }) }));

const publication = (status: "reproduced" | "not_reproduced") => ({
  status,
  citation: status === "reproduced" ? "Klaverdijk et al. (2025) Anal Bioanal Chem" : "Agussabti et al. (2020) Data in Brief",
  doi: status === "reproduced" ? "10.1007/s00216-025-05768-5" : "10.1016/j.dib.2020.105251",
  dataset_id: "prepared-example",
  protocol: "Published protocol.",
  result: status === "reproduced" ? "Matches the paper." : "Does not match the paper.",
  comparisons: [{ metric: "RMSECV", paper: "4.34 mM", sherpa: "4.15 mM" }],
  ...(status === "not_reproduced" ? { reason: "Outliers removed without listing them." } : {}),
});

const starter = (id: number, name: string, block?: ReturnType<typeof publication>): WorkflowTemplate =>
  ({
    id,
    slug: name.toLowerCase().replace(/ /g, "-"),
    name,
    description: `${name} description`,
    category: "calibration",
    status: "ready",
    status_detail: null,
    data_modalities: ["spectra"],
    template_data: { nodes: [], edges: [], status: "ready", ...(block ? { publication: block } : {}) },
    is_active: true,
    created_at: "2026-12-10T00:00:00Z",
    updated_at: "2026-12-10T00:00:00Z",
  }) as WorkflowTemplate;

const GENERIC = starter(1, "PLS Calibration");
const REPRODUCED = starter(2, "Klaverdijk 2025 Yeast", publication("reproduced"));
const NOT_REPRODUCED = starter(3, "Agussabti 2020 Cocoa", publication("not_reproduced"));

describe("template provenance", () => {
  it("classifies generic, reproduced and not-reproduced starters", () => {
    expect(templateProvenance(GENERIC)).toBe("generic");
    expect(templateProvenance(REPRODUCED)).toBe("reproduced");
    expect(templateProvenance(NOT_REPRODUCED)).toBe("not_reproduced");
    expect(templatePublication(NOT_REPRODUCED)?.reason).toContain("Outliers");
    expect(templatePublication({ template_data: { publication: { status: "maybe" } } })).toBeNull();
    expect(templatePublication(REPRODUCED)?.launch_note).toBeNull();
    const note = "The worksheet fits all 120 spectra. See the study card for the separate validation results.";
    const block = { ...publication("not_reproduced"), launch_note: note };
    expect(templatePublication(starter(4, "Tapp 2003", block))?.launch_note).toBe(note);
  });

  it("counts every view and defaults to generic", () => {
    const filter = useTemplateProvenanceFilter();
    expect(filter.provenance.value).toBe("generic");
    expect(filter.counts([GENERIC, REPRODUCED, NOT_REPRODUCED])).toEqual({
      generic: 1,
      reproduced: 1,
      partly_reproduced: 0,
      not_reproduced: 1,
    });
  });
});

describe("TemplateGallery provenance toggle", () => {
  async function mountGallery(requireDatasetSelection = false) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useWorkflowStore(pinia);
    store.templates = [GENERIC, REPRODUCED, NOT_REPRODUCED];
    vi.spyOn(store, "fetchTemplates").mockResolvedValue(store.templates);
    vi.spyOn(store, "fetchCompatibilityMatrix").mockResolvedValue(store.compatibilityMatrix);
    const wrapper = mount(TemplateGallery, {
      props: { requireDatasetSelection, showHeader: false },
      global: {
        plugins: [pinia],
        stubs: {
          Button: { props: ["label", "disabled"], template: '<button class="start" :disabled="disabled">{{ label }}</button>' },
          Message: true,
          ProgressSpinner: true,
        },
      },
    });
    await flushPromises();
    return wrapper;
  }

  it("shows the toggle even when the gallery header is hidden, and starts on generic starters", async () => {
    const wrapper = await mountGallery();
    expect(wrapper.find('[data-testid="provenance-generic"]').exists()).toBe(true);
    const names = wrapper.findAll(".template-card h5").map((node) => node.text());
    expect(names).toEqual(["PLS Calibration"]);
    expect(wrapper.find('[data-testid="publication-summary"]').exists()).toBe(false);
  });

  it("filters to each publication view and shows citation, numbers and reason", async () => {
    const wrapper = await mountGallery();
    await wrapper.get('[data-testid="provenance-reproduced"]').trigger("click");
    expect(wrapper.findAll(".template-card h5").map((node) => node.text())).toEqual(["Klaverdijk 2025 Yeast"]);
    const summary = wrapper.get('[data-testid="publication-summary"]');
    expect(summary.text()).toContain("Reference preview · Agrees with the reported result");
    expect(summary.get("thead").text()).toContain("Sherpa reference");
    expect(summary.text()).toContain("4.34 mM");
    expect(summary.get("a").attributes("href")).toBe("https://doi.org/10.1007/s00216-025-05768-5");

    await wrapper.get('[data-testid="provenance-not_reproduced"]').trigger("click");
    expect(wrapper.findAll(".template-card h5").map((node) => node.text())).toEqual(["Agussabti 2020 Cocoa"]);
    expect(wrapper.text()).toContain("Comparison differs");
    expect(wrapper.text()).toContain("Comparison notes");
    expect(wrapper.text()).toContain("Outliers removed without listing them.");
  });

  it("lets a publication starter start without a dataset choice", async () => {
    const wrapper = await mountGallery(true);
    expect(wrapper.get(".start").attributes("disabled")).toBeDefined();
    await wrapper.get('[data-testid="provenance-reproduced"]').trigger("click");
    expect(wrapper.get(".start").attributes("disabled")).toBeUndefined();
  });
});

describe("publication starter availability", () => {
  it("disables a publication starter whose example is unavailable and says why", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useWorkflowStore(pinia);
    store.templates = [
      { ...REPRODUCED, example_unavailable_reason: "Provider example import is unavailable in this deployment." },
    ] as WorkflowTemplate[];
    vi.spyOn(store, "fetchTemplates").mockResolvedValue(store.templates);
    vi.spyOn(store, "fetchCompatibilityMatrix").mockResolvedValue(store.compatibilityMatrix);
    const wrapper = mount(TemplateGallery, {
      props: { showHeader: false },
      global: {
        plugins: [pinia],
        stubs: {
          Button: { props: ["label", "disabled"], template: '<button class="start" :disabled="disabled">{{ label }}</button>' },
          Message: true,
          ProgressSpinner: true,
        },
      },
    });
    await flushPromises();
    await wrapper.get('[data-testid="provenance-reproduced"]').trigger("click");
    expect(wrapper.get(".start").attributes("disabled")).toBeDefined();
    expect(wrapper.get('[data-testid="publication-launch-blocker"]').text()).toContain("Provider example import");
  });
});

describe("template catalog paging", () => {
  it("reads every page until the reported total", async () => {
    const { fetchTemplateCatalog } = await import("@/composables/useTemplateProvenanceFilter");
    const all = Array.from({ length: 450 }, (_, index) => ({ id: index }));
    const calls: Array<{ limit: number; offset: number }> = [];
    const catalog = await fetchTemplateCatalog(async (page) => {
      calls.push(page);
      return { data: { templates: all.slice(page.offset, page.offset + page.limit), total: all.length } };
    });
    expect(catalog.templates).toHaveLength(450);
    expect(calls).toEqual([
      { limit: 200, offset: 0 },
      { limit: 200, offset: 200 },
      { limit: 200, offset: 400 },
    ]);
  });
});
