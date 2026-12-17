<template>
  <div aria-label="Processing step selection">
    <div class="matrix" @scroll="hover?.hide()">
      <table>
        <thead>
          <tr>
            <th>Day</th>
            <th v-for="column in columns" :key="column.id">{{ column.label }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="entry in entries" :key="entry.file.id">
            <th>
              {{ entry.catalog.date }}<small>{{ entry.file.file_path.split("/").pop() }}</small>
              <small v-if="entry.catalog.lot">{{ entry.catalog.lot.conditioning_surface }} · {{ entry.catalog.lot.conditioning_repetitions }} conditioning repetition(s)</small>
            </th>
            <td v-for="column in columns" :key="column.id">
              <section
                v-if="available(entry, column).length"
                class="step-box"
                :class="[
                  ['etch','passivation'].includes(column.id) ? 'bosch' : 'clean',
                  {
                    selected: available(entry, column).some((w) => isChosen(entry, w, column)),
                  },
                ]"
              >
                <div class="wafers">
                  <div v-for="wafer in available(entry, column)" :key="wafer.asset_id" class="wafer-cell">
                  <button
                    :aria-label="`${entry.catalog.date}, ${column.label}, ${wafer.asset_id}`"
                    :aria-pressed="isChosen(entry, wafer, column)"
                    :class="{ picked: isChosen(entry, wafer, column) }"
                    :style="isChosen(entry, wafer, column) ? { backgroundColor: groupColors?.[stepSelectionKey({experiment_id: entry.experimentId, file_id: entry.file.id, asset_id: wafer.asset_id, step_id: column.id as StepSelection['step_id']})] } : undefined"
                    @click="toggle(entry, wafer, column)"
                    @mouseenter="show(entry, wafer, column, $event)"
                    @mousemove="show(entry, wafer, column, $event, true)"
                    @mouseleave="hover?.hidePointer()"
                    @focus="show(entry, wafer, column, $event)"
                    @blur="hover?.hide()"
                  >
                    {{ wafer.asset_id.replace("Wafer_", "") }}
                  </button>
                  </div>
                </div>
              </section>
              <span v-else>Not recorded</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <PlateWellHoverCard ref="hover" />
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from "vue";
import PlateWellHoverCard from "@/components/PlateWellHoverCard.vue";
import { stepSelectionKey } from "./composables/useProcessingStepSelection";
import type { StepEntry, StepSelection } from "./composables/useProcessingStepSelection";
import { matchesPhaseView, type PhaseView, type RecordingFocus } from '@/utils/boschPhaseTitles';
type Entry = StepEntry;
type Wafer = Entry["catalog"]["wafers"][number];
const props = defineProps<{ entries: Entry[]; modelValue: StepSelection[]; groupColors?: Record<string, string>; hideInstructions?: boolean; intervalView?: PhaseView; focus?: RecordingFocus|null }>();
const emit = defineEmits<{ "update:modelValue": [value: StepSelection[]]; focusRecording: [focus:RecordingFocus] }>();
const hover = ref<InstanceType<typeof PlateWellHoverCard> | null>(null);
const plasmaColumns = [
 {id:'etch',label:'Etch',recipe:'Etch',note:'Plasma emission',phases:['etch']},
 {id:'passivation',label:'Passivation',recipe:'Passivation',note:'Plasma emission',phases:['passivation']},
 {id:'gas1',label:'Gas1 plasma',recipe:'Gas1 plasma',note:'Plasma emission',phases:['gas1_plasma']},
 {id:'mixed',label:'Mixed-gas transition',recipe:'Mixed-gas transition',note:'Overlapping gas phases',phases:['mixed_plasma']},
];
const otherColumns = [
 {id:'stabilization',label:'Gas stabilization (RF off)',recipe:'Gas stabilization',note:'No emission · RF off',phases:['stabilization']},
 {id:'break',label:'No active plasma',recipe:'No active plasma',note:'No emission',phases:['break']},
 {id:'transition',label:'Transitions between steps',recipe:'Transitions',note:'Named in acquisition sequence below',phases:['transition']},
 {id:'unmapped',label:'Unassigned',recipe:'Unassigned',note:'Recorded outside process coverage',phases:['unmapped']},
];
const columns = computed(() => {
 const list=[...plasmaColumns,...otherColumns].filter(c=>c.phases.some(p=>matchesPhaseView(p,props.intervalView??'all')));
 const first=(c:Column)=>Math.min(Infinity,...props.entries.flatMap(e=>e.catalog.wafers.flatMap(w=>w.steps.filter(s=>c.phases.includes(s.step_id)).flatMap(s=>s.intervals.map(i=>i.start_time)))));
 return list.filter(c=>props.entries.some(e=>available(e,c).length)).sort((a,b)=>first(a)-first(b));
});
type Column = (typeof plasmaColumns)[number];

const steps = (wafer: Wafer, column: Column) =>
  wafer.steps.filter((s) => column.phases.includes(s.step_id));
const available = (entry: Entry, column: Column) =>
  entry.catalog.wafers.filter((w) => !w.refusal && steps(w, column).length);
const isChosen = (entry: Entry, wafer: Wafer, column: Column) =>
  props.modelValue.some(
    (s) =>
      s.experiment_id === entry.experimentId &&
      s.file_id === entry.file.id &&
      s.asset_id === wafer.asset_id &&
      (column.id === "production" ? ["production", "etch", "passivation"].includes(s.step_id) : s.step_id === column.id),
  );
function displayedSteps(entry:Entry,wafer:Wafer,column:Column){return steps(wafer,column);}
function toggle(entry: Entry, wafer: Wafer, column: Column) {
  emit('focusRecording',{entryKey:`${entry.experimentId}:${entry.file.id}`,assetId:wafer.asset_id,stepId:column.phases[0]});
  const selection: StepSelection = {
    experiment_id: entry.experimentId,
    file_id: entry.file.id,
    process_file_id: entry.catalog.process_file_id!,
    asset_id: wafer.asset_id,
    step_id: column.id as StepSelection["step_id"],
  };
  emit(
    "update:modelValue",
    isChosen(entry, wafer, column)
      ? props.modelValue.filter(
          (s) =>
            !(
              s.experiment_id === selection.experiment_id &&
              s.file_id === selection.file_id &&
              s.asset_id === selection.asset_id &&
              (column.id === "production" ? ["production", "etch", "passivation"].includes(s.step_id) : s.step_id === selection.step_id)
            ),
        )
      : [...props.modelValue, selection],
  );
}
function show(
  entry: Entry,
  wafer: Wafer,
  column: Column,
  event: MouseEvent | FocusEvent,
  moved = false,
) {
  const intervals = displayedSteps(entry, wafer, column)
    .flatMap((s) => s.intervals)
    .sort((a, b) => a.first_acquisition - b.first_acquisition);
  hover.value?.show(
    {
      well_position: entry.catalog.date,
      label: `${wafer.asset_id} · ${column.label}`,
      details: [
        {label:'Intervals',value:String(intervals.length)},
        {label:'Acquisitions',value:String(displayedSteps(entry,wafer,column).reduce((n,s)=>n+s.acquisition_count,0))},
        {label:'Start / end (UTC)',value:intervals.length?`${new Date(intervals[0].start_time*1000).toISOString()} / ${new Date(intervals[intervals.length-1].end_time*1000).toISOString()}`:'Not available'},

      ],
    },
    event,
    moved,
  );
}
</script>
<style scoped>
.interval-view { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.6rem; }
.interval-view select { background: var(--ss-surface); color: var(--ss-text); padding: 0.4rem; border: 1px solid var(--ss-border-strong); border-radius: 4px; }
.footnote,
.unavailable {
  color: var(--ss-text-muted);
}
small {
  display: block;
  font-weight: normal;
  margin-top: 0.4rem;
}
.matrix {
  max-height: 32rem;
  overflow: auto;
  padding: 0.5rem;
  border: 1px solid var(--ss-border-strong);
  border-radius: 8px;
  background: var(--ss-surface);
}
table {
  border-spacing: 12px;
  width: 100%;
}
th {
  text-align: left;
  background: var(--ss-surface);
}
thead th {
  position: sticky;
  top: 0;
  z-index: 2;
}
tbody th {
  position: sticky;
  left: 0;
  z-index: 1;
  min-width: 9rem;
}
td {
  text-align: center;
}
.step-box {
  border: 2px solid var(--ss-border-strong);
  border-radius: 8px;
  padding: 0.75rem;
  min-width: 150px;
  transition: transform 0.15s;
}
.step-box.selected {
  transform: scale(1.025);

}
.bosch {
  border-color: var(--ss-info-strong);
  --recipe-color: var(--ss-info-strong);
  background: var(--ss-info-surface);
  color: var(--ss-info-strong);
}
.clean {
  border-color: var(--ss-success-strong);
  --recipe-color: var(--ss-success-strong);
  background: var(--ss-success-surface);
  color: var(--ss-success-strong);
}
.wafers {
  display: grid;
  grid-template-columns: repeat(5, 2rem);
  gap: 6px;
  margin: 0.8rem 0;
}
button {
  height: 2rem;
  border: 2px solid var(--recipe-color);
  border-radius: 6px;
  background: var(--ss-surface);
  color: var(--ss-text);
  cursor: pointer;
}
button.picked {
  transform: scale(1.08);
  background: var(--ss-action);
  color: var(--ss-surface);
}
button:focus-visible {
  outline: 2px solid var(--ss-action);
  outline-offset: 2px;
}
</style>

<style scoped>
.bosch .wafers { grid-template-columns: repeat(5, 2rem); }
.wafer-cell { display: flex; flex-direction: column; align-items: center; gap: 0.3rem; }
.wafer-cell button { width: 2rem; }
.phase-choice { width: 5.2rem; font-size: 0.68rem; border: 1px solid var(--recipe-color); border-radius: 4px; background: var(--ss-surface); color: var(--ss-text); }
</style>
