import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, expect, it } from "vitest";
import Matrix from "@/views/data/BoschStepMatrix.vue";
import type { StepEntry } from "@/views/data/composables/useProcessingStepSelection";
enableAutoUnmount(afterEach);
const entry = {
  experimentId: 4,
  file: { id: 5, file_path: "raw/Day_2024_08_05.nc" },
  catalog: {
    date: "2024-08-05",
    process_file_id: 6,
    wafers: [
      {
        asset_id: "Wafer_01",
        steps: [
          { step_id: "etch", intervals: [], acquisition_count: 10 },
          { step_id: "break", intervals: [], acquisition_count: 2 },
        ],
      },
    ],
  },
} as StepEntry;
it("renders selections without its own workflow, upload, save or preview controls", async () => {
  const wrapper = mount(Matrix, { props: { entries: [entry], modelValue: [] } });
  expect(wrapper.findAll("button")).toHaveLength(2);
  expect(wrapper.find("input").exists()).toBe(false);
  expect(wrapper.find("h1,h2").exists()).toBe(false);
  expect(wrapper.find('[aria-pressed="true"]').exists()).toBe(false);
  await wrapper.findAll("button")[0].trigger("click");
  expect(wrapper.emitted("update:modelValue")![0][0]).toEqual([
    {
      experiment_id: 4,
      file_id: 5,
      process_file_id: 6,
      asset_id: "Wafer_01",
      step_id: "etch",
    },
  ]);
  expect(wrapper.find('[aria-pressed="true"]').exists()).toBe(false);
  await wrapper.setProps({ modelValue: wrapper.emitted("update:modelValue")![0][0] as never });
  expect(wrapper.find('[aria-pressed="true"]').exists()).toBe(true);
  await wrapper.findAll("button")[0].trigger("click");
  expect(wrapper.emitted("update:modelValue")![1][0]).toEqual([]);
});

it('filters phase categories and links a clicked wafer to its sequence',async()=>{
 const full=structuredClone(entry);
 full.catalog.wafers[0].steps.push({step_id:'passivation',intervals:[],acquisition_count:3} as never,{step_id:'transition',intervals:[],acquisition_count:2} as never);
 const wrapper=mount(Matrix,{props:{entries:[full],modelValue:[],intervalView:'stable'}});
 expect(wrapper.findAll('select')).toHaveLength(0);
 expect(wrapper.findAll('button')).toHaveLength(2);
 await wrapper.get('[aria-label="2024-08-05, Passivation, Wafer_01"]').trigger('click');
 expect(wrapper.emitted('focusRecording')![0][0]).toEqual({entryKey:'4:5',assetId:'Wafer_01',stepId:'passivation'});
 expect((wrapper.emitted('update:modelValue')![0][0] as any[])[0].step_id).toBe('passivation');
 await wrapper.setProps({intervalView:'transient'});
 expect(wrapper.findAll('button')).toHaveLength(1);
 expect(wrapper.text()).toContain('Transitions');
 await wrapper.setProps({intervalView:'no-emission'});
 expect(wrapper.findAll('button')).toHaveLength(1);
 expect(wrapper.text()).toContain('No active plasma');
});

it("keeps the other wafer and phase selected when one comparison cell is cleared", async () => {
  const day = structuredClone(entry);
  const first = day.catalog.wafers[0];
  first.steps.push({ step_id: "passivation", intervals: [], acquisition_count: 5 } as never);
  day.catalog.wafers.push({ ...structuredClone(first), asset_id: "Wafer_02" });
  const wrapper = mount(Matrix, { props: { entries: [day], modelValue: [] } });
  async function toggle(phase: string, wafer: string) {
    await wrapper.get(`[aria-label="2024-08-05, ${phase}, ${wafer}"]`).trigger("click");
    const next = wrapper.emitted("update:modelValue")!.at(-1)![0];
    await wrapper.setProps({ modelValue: next as never });
    return next;
  }
  await toggle("Etch", "Wafer_01");
  await toggle("Etch", "Wafer_02");
  await toggle("Passivation", "Wafer_01");
  expect(wrapper.findAll('[aria-pressed="true"]')).toHaveLength(3);
  expect(await toggle("Etch", "Wafer_01")).toEqual([
    { experiment_id: 4, file_id: 5, process_file_id: 6, asset_id: "Wafer_02", step_id: "etch" },
    { experiment_id: 4, file_id: 5, process_file_id: 6, asset_id: "Wafer_01", step_id: "passivation" },
  ]);
  expect(wrapper.findAll('[aria-pressed="true"]')).toHaveLength(2);
});
