import { shallowMount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import WorkflowInspector from "@/views/workflow-builder/WorkflowInspector.vue";

const metadata = {
  label: "Cross-Validated Calibration Curve",
  parameters: [
    { name: "preprocessing", label: "Preprocessing steps (refitted per fold)", param_type: "json", default: [] },
    { name: "windows", label: "Windows", param_type: "json", default: [[715, 750]], category: "advanced" },
  ],
};
vi.mock("primevue/usetoast", () => ({ useToast: () => ({ add: vi.fn() }) }));
vi.mock("@/stores/auth", () => ({ useAuthStore: () => ({ user: { id: 1 }, token: "local" }) }));
vi.mock("@/stores/workbook", () => ({ useWorkbookStore: () => ({ projectId: 1, activeSheet: { id: "sheet-1" } }) }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/stores/project", () => ({ useProjectStore: () => ({ currentProjectId: 1 }) }));
vi.mock("@/stores/workflow", () => ({ useWorkflowStore: () => ({
  nodes: [], edges: [], workflowId: 1,
  getNodeMetadata: () => metadata, validateNodeParams: () => [], fetchReferenceDatasets: vi.fn(),
}) }));

const TextareaStub = {
  name: "JsonTextareaStub",
  props: { modelValue: { type: String, default: "" } },
  emits: ["update:modelValue"],
  template: "<textarea :value=\"modelValue\" />",
};
const Slot = { template: "<div><slot /></div>" };
const Empty = { template: "<div />" };

describe("json parameters in the inspector", () => {
  const steps = [{ node_type: "preprocess.emsc", parameters: { polynomial_order: 2 } }];
  const node = {
    id: "cv_1", type: "diagnostics.calibration_cv", label: "CV", x: 0, y: 0,
    params: { preprocessing: steps, windows: [[715, 750]] },
  };
  const mountInspector = () => shallowMount(WorkflowInspector, {
    props: { selectedNode: null, nodeOutput: null, isOpen: true },
    global: {
      directives: { tooltip: () => undefined },
      stubs: {
        Textarea: TextareaStub,
        Accordion: Slot,
        AccordionTab: Slot,
        QuickPlotModal: Empty,
        DataTableModal: Empty,
      },
    },
  });

  it("shows structured values as JSON and saves only parsed JSON", async () => {
    const wrapper = mountInspector();
    await wrapper.setProps({ selectedNode: node });
    const editor = wrapper.findAllComponents({ name: "JsonTextareaStub" })[0];
    expect(editor.props("modelValue")).toBe(JSON.stringify(steps));
    expect(editor.html()).not.toContain("[object Object]");

    editor.vm.$emit("update:modelValue", "[{\"node_type\": \"preprocess.msc\"");
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain("Enter valid JSON");
    expect(wrapper.emitted("update-params")).toBeUndefined();

    editor.vm.$emit("update:modelValue", "[{\"node_type\": \"preprocess.msc\", \"parameters\": {}}]");
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).not.toContain("Enter valid JSON");
    expect(wrapper.emitted("update-params")!.at(-1)).toEqual([
      "cv_1",
      { preprocessing: [{ node_type: "preprocess.msc", parameters: {} }], windows: [[715, 750]] },
    ]);
    wrapper.unmount();
  });
});
