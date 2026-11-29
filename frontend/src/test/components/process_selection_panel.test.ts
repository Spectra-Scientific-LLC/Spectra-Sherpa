import { mount, flushPromises } from "@vue/test-utils";
import { describe, expect, it, vi, beforeEach } from "vitest";
import ProcessSelectionPanel from "@/views/data/ProcessSelectionPanel.vue";
const mocks = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/stores/data", () => ({ useDataStore: () => ({ fetchDataMatrix: mocks.fetch }) }));
const matrix = {
  total_rows: 4,
  sample_axis: {
    axis_class: "SampleAxis",
    sample_table: {
      sample_id: ["a", "b", "c", "d"],
      material: ["wafer", "wafer", "wafer", "wafer"],
      wafer_id: ["w1", "w1", "w2", "w2"],
      measurement_step: [2, 6, 2, 6],
      metrology_tool: ["A", "A", "B", "B"],
      timestamp_utc: [
        "2026-01-01T00:00:00Z",
        "2026-01-01T01:00:00Z",
        "2026-01-02T00:00:00Z",
        "2026-01-02T01:00:00Z",
      ],
    },
  },
};
const sources = [
  { key: "one", label: "real-spectra.csv", ref: { kind: "staged" as const, staging_id: "one" } },
];
beforeEach(() => {
  mocks.fetch.mockReset();
  mocks.fetch.mockResolvedValue(matrix);
});
describe("process selection panel", () => {
  it("shows metadata matrix, requests native selected previews and can clear selection", async () => {
    const wrapper = mount(ProcessSelectionPanel, { props: { sources, scopeKey: "project:1" } });
    await flushPromises();
    expect(wrapper.get('section[aria-label="Process group selection"]').text()).toContain(
      "4 / 4 spectra",
    );
    await wrapper.get('button[aria-label="wafer · w1 · step 6 · A"]').trigger("click");
    await flushPromises();
    expect(wrapper.emitted("selection")!.at(-1)![0]).toEqual({ one: ["a", "c", "d"] });
    expect(mocks.fetch).toHaveBeenLastCalledWith(
      expect.objectContaining({ sample_ids: ["a", "c", "d"] }),
    );
    await wrapper
      .findAll("button")
      .find((b) => b.text() === "Clear")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("No spectra selected.");
    expect(wrapper.emitted("selection")!.at(-1)![0]).toEqual({ one: [] });
  });
  it("filters recorded batch, tool and UTC time without changing source IDs", async () => {
    const wrapper = mount(ProcessSelectionPanel, { props: { sources, scopeKey: "project:1" } });
    await flushPromises();
    await wrapper.get('select[aria-label="Filter batch"]').setValue("w2");
    await wrapper.get('input[aria-label="Process time from UTC"]').setValue("2026-01-02T01:00");
    await flushPromises();
    expect(wrapper.emitted("selection")!.at(-1)![0]).toEqual({ one: ["d"] });
  });
  it("does not activate on one step and one tool, or accept a partial metadata catalogue", async () => {
    mocks.fetch.mockResolvedValue({
      ...matrix,
      sample_axis: {
        sample_table: {
          sample_id: ["a", "b", "c", "d"],
          measurement_step: [2, 2, 2, 2],
          instrument: ["M5", "M5", "M5", "M5"],
        },
      },
    });
    const wrapper = mount(ProcessSelectionPanel, { props: { sources, scopeKey: "project:1" } });
    await flushPromises();
    expect(wrapper.find("details").exists()).toBe(false);
    mocks.fetch.mockResolvedValue({ total_rows: 4 });
    await wrapper.setProps({ scopeKey: "project:2" });
    await flushPromises();
    expect(wrapper.find("details").exists()).toBe(false);
    expect(wrapper.emitted("selection")!.at(-1)![0]).toBeNull();
  });
  it("ignores delayed catalogues from another project", async () => {
    let resolveOld!: (value: unknown) => void;
    mocks.fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOld = resolve;
        }),
    );
    const wrapper = mount(ProcessSelectionPanel, { props: { sources, scopeKey: "project:1" } });
    mocks.fetch.mockResolvedValue({
      total_rows: 1,
      sample_axis: { sample_table: { sample_id: ["new"], instrument: ["one"] } },
    });
    await wrapper.setProps({ scopeKey: "project:2" });
    await flushPromises();
    resolveOld(matrix);
    await flushPromises();
    expect(wrapper.find("details").exists()).toBe(false);
  });
});

it("a saved portfolio never reintroduces excluded source spectra in process previews", async () => {
  const wrapper = mount(ProcessSelectionPanel, {
    props: { sources, scopeKey: "saved-portfolio", allowedSampleIds: ["a", "c"] },
  });
  await flushPromises();
  expect(wrapper.text()).toContain("2 / 2 spectra");
  expect(wrapper.emitted("selection")!.at(-1)![0]).toEqual({ one: ["a", "c"] });
  const selectedRequests = mocks.fetch.mock.calls.map((call) => call[0].sample_ids).filter(Boolean);
  expect(selectedRequests.length).toBeGreaterThan(0);
  expect(selectedRequests.every((ids) => ids.every((id: string) => ["a", "c"].includes(id)))).toBe(
    true,
  );
});
