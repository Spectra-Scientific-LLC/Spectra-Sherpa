import { nextTick, ref } from "vue";
import { expect, it } from "vitest";
import { useLibraryOverlay } from "@/composables/useLibraryOverlay";

it("keeps overlay choices local and changes sample, grid warning and retained traces together", async () => {
  const payload = ref({
    data: [
      { sample: "A", sample_index: 0, library_index: 1, library: "One", hqi: 91 },
      { sample: "A", sample_index: 0, library_index: 2, library: "Two", hqi: 78 },
      { sample: "B", sample_index: 1, library_index: 2, library: "Two", hqi: 83, grid_aligned: false },
    ],
    samples: [
      { sample_index: 0, x: [1, 2], y: [1, 2] },
      { sample_index: 1, x: [1, 2], y: [3, 4] },
    ],
    libraries: [
      { library_index: 1, x: [1, 2], y: [1, 2] },
      { library_index: 2, x: [1, 2], y: [2, 1] },
    ],
  });
  const view = () => useLibraryOverlay(() => payload.value, String, () => "");
  const panel = view();
  const modal = view();
  panel.toggleLibraryCandidate(payload.value.data[1]);
  expect(panel.tracesForSelection.value.map(t => t.name)).toEqual(["A", "One (HQI 91)", "Two (HQI 78)"]);
  expect(modal.tracesForSelection.value).toHaveLength(2);
  panel.selectedLibrarySample.value = "B";
  await nextTick();
  expect(panel.tracesForSelection.value.map(t => t.name)).toEqual(["B", "Two (HQI 83)"]);
  expect(panel.tracesForSelection.value[0].y).toEqual([3, 4]);
  expect(panel.selectedLibraryAlignmentStatus.value?.aligned).toBe(false);
  expect(modal.selectedLibrarySample.value).toBe("A");
  payload.value.data = [];
  await nextTick();
  expect(panel.tracesForSelection.value).toEqual([]);
  expect(modal.selectedLibrarySample.value).toBeNull();
});

it("uses embedded coordinates and leaves fallback to the host when the sample trace is missing", () => {
  const sample = { sample: "A", sample_index: 0, library_index: 1 };
  const overlay = (record: typeof sample) => useLibraryOverlay(() => ({ data: [record] }), String, () => "");
  expect(overlay(sample).tracesForSelection.value).toEqual([]);
  const embedded = { ...sample, sample_x: [1, 2], sample_y: [3, 4] };
  expect(overlay(embedded).tracesForSelection.value[0].x).toEqual([1, 2]);
});
