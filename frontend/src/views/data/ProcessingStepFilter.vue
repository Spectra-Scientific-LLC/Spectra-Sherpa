<template>
  <details class="processing-step-filter" open>
    <summary>Steps Selection <span>{{ state.selections.value.length }} selected</span>
    </summary>
    <p v-if="state.loading.value" role="status">Loading processing steps…</p>
    <p v-if="state.error.value" role="alert">{{ state.error.value }}</p>
    <p v-if="state.previewLoading.value" role="status">{{ state.previewProgress.value }}</p>
    <div class="selection-controls">
      <label>Steps<select v-model="phaseView" aria-label="Recorded interval view"><option value="all">All recorded intervals</option><option value="stable">Stable steps</option><option value="transient">Transient steps</option><option value="no-emission">No-emission steps</option></select></label>
      <fieldset><legend>Spectra to compare</legend><label><input type="radio" v-model="state.allSpectra.value" :value="false" name="comparison-acquisitions" />3 per group — begin, middle, end</label><label><input type="radio" v-model="state.allSpectra.value" :value="true" name="comparison-acquisitions" />All spectra</label></fieldset>
    </div>
    <div v-if="state.transitionMatch.value" class="matched-transition" role="status">
      Comparing {{ transitionTitle(state.transitionMatch.value.before,state.transitionMatch.value.after) }} · occurrence #{{ state.transitionMatch.value.occurrence }} in each selected wafer.
      <button @click="state.transitionMatch.value=null">All transitions</button>
    </div>
    <BoschStepMatrix hide-instructions :entries="state.entries.value" v-model="state.selections.value"
      :group-colors="state.groupColors.value" :interval-view="phaseView" :focus="focus" @focus-recording="focus = $event" />
    <BoschIntervalTimeline :entries="state.entries.value" :focus="focus" :interval-view="phaseView" :transition-match="state.transitionMatch.value" @match-transition="matchTransition" @corrected="boundaryCorrected" />
  </details>
</template>
<script setup lang="ts">
import { ref, watch } from "vue";
import type { DatasetPlotSource, ExperimentFile } from "@/types";
import BoschStepMatrix from "./BoschStepMatrix.vue";
import BoschIntervalTimeline from './BoschIntervalTimeline.vue';
import type { StepEntry } from "./composables/useProcessingStepSelection";
import { useProcessingStepSelection } from "./composables/useProcessingStepSelection";
import { transitionTitle, type TransitionMatch, type PhaseView, type RecordingFocus } from '@/utils/boschPhaseTitles';
const phaseView=ref<PhaseView>('all');
const focus=ref<RecordingFocus|null>(null);
const props = defineProps<{ experimentId: number; projectId: number | null; files: ExperimentFile[]; scopeKey: string; fileSelections: Record<number, readonly {id: number}[] | null> }>();
const emit = defineEmits<{ preview: [sources: DatasetPlotSource[]]; loading: [value: boolean]; error: [value: string | null]; sources: [ids: number[]]; boundariesCorrected: [] }>();
const state = useProcessingStepSelection(
  () => [props.scopeKey, props.experimentId, JSON.stringify(props.fileSelections)],
  () => props.projectId,
);
watch(() => [props.scopeKey, props.experimentId, props.files, props.fileSelections] as const,
  async () => { await state.load(Object.keys(props.fileSelections ?? {}).map(Number), props.files, props.experimentId, props.fileSelections); emit("sources", state.sourceExperimentIds.value); }, { immediate: true });
function matchTransition(match:TransitionMatch){
 state.transitionMatch.value=match;
 if(focus.value){const [experimentId,fileId]=focus.value.entryKey.split(':').map(Number);const entry=state.entries.value.find(e=>e.experimentId===experimentId&&e.file.id===fileId);
 if(entry&&!state.selections.value.some(s=>s.experiment_id===experimentId&&s.file_id===fileId&&s.asset_id===focus.value?.assetId&&s.step_id==='transition'))state.selections.value=[...state.selections.value,{experiment_id:experimentId,file_id:fileId,process_file_id:entry.catalog.process_file_id!,asset_id:focus.value.assetId,step_id:'transition'}];}
}
function boundaryCorrected(entry: StepEntry) {
  state.entries.value = state.entries.value.map(e => e.experimentId===entry.experimentId && e.file.id===entry.file.id ? entry : e);
  void state.compare();
  emit('boundariesCorrected');
}
watch(state.entries,entries=>{if(focus.value&&!entries.some(e=>`${e.experimentId}:${e.file.id}`===focus.value?.entryKey))focus.value=null;});
defineExpose({...state,boundaryCorrected});
watch(state.selections, () => { void state.compare(); });
watch(state.allSpectra, () => { void state.compare(); });
watch(state.transitionMatch, () => { void state.compare(); });
watch([state.preview, state.groupColors], () => emit('preview', state.preview.value), { immediate: true });
watch(state.previewLoading, value => emit('loading', value), { immediate: true });
watch(state.previewError, value => emit('error', value), { immediate: true });
</script>
<style scoped>
.processing-step-filter { margin-bottom: 1rem; padding: 1rem; border: 1px solid var(--ss-border-strong); border-radius: 8px; background: var(--ss-surface); }
.selection-controls { display:flex;align-items:end;gap:2rem;flex-wrap:wrap;margin-bottom:1rem; }
.selection-controls > label { display:flex;flex-direction:column;gap:.4rem; }
select { padding:.5rem;background:var(--ss-surface);color:var(--ss-text);border:1px solid var(--ss-border-strong);border-radius:4px; }
fieldset { display:flex;gap:1.3rem;border:0;padding:0;margin:0; }
legend { margin-bottom:.5rem; }
fieldset label { display:flex;align-items:center;gap:.4rem; }
.matched-transition{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;margin-bottom:.7rem;color:var(--ss-text-muted)}.matched-transition button{padding:.3rem .6rem;border:1px solid var(--ss-border-strong);border-radius:4px;background:var(--ss-surface);color:var(--ss-text)}
summary { cursor: pointer; font-weight: 600; }
.step-help { margin-left: 0.5rem; border: 1px solid var(--ss-border-strong); border-radius: 50%; background: var(--ss-surface); color: var(--ss-text); cursor: help; }
summary span { margin-left: 1rem; color: var(--ss-text-muted); font-weight: normal; }
.filter-note { color: var(--ss-text-muted); font-size: 0.85rem; }
</style>
