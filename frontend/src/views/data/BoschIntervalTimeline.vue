<template>
  <details class="interval-timeline" open>
    <summary>Phases in acquisition sequence <span v-if="entry">· {{ entry.catalog.date }} · {{ focus?.assetId.replace('Wafer_', 'Wafer ') }}</span></summary>
    <p v-if="!recording" class="empty">Select a wafer in the day phase table to see its sequence.</p>
    <template v-else>
      <div ref="scroller" class="timeline-table"><table aria-label="Chronological recorded interval table">
        <thead><tr><th>Start (UTC)</th><th>End (UTC)</th><th>Phase</th><th>Compare</th><th>Acquisitions</th><th>Count</th></tr></thead>
        <tbody><tr v-for="row in rows" :key="`${row.phase}:${row.first}:${row.start}`" :class="{gap:row.phase==='gap', selected:boundary===row.first, related:focus?.stepId===row.phase}">
          <td>{{ utc(row.start) }}</td><td>{{ utc(row.end) }}</td>
          <td><button v-if="row.phase!=='gap'" class="phase-row" title="Inspect this phase" :aria-pressed="boundary===row.first" @click="boundary=row.first">{{ row.label }}</button><span v-else>{{ row.label }}</span></td>
          <td><input v-if="row.match" type="radio" name="matched-transition-row" :aria-label="`Compare ${row.label} occurrence ${row.match.occurrence}`" :checked="isMatched(row.match)" @change="emit('matchTransition',row.match)" /></td>
          <td>{{ row.phase==='gap' ? 'No spectra' : `${row.first}–${row.last}` }}</td><td>{{ row.count }}</td>
        </tr></tbody>
      </table></div>
    </template>
  </details>
</template>
<script setup lang="ts">
import {computed,ref,watch,nextTick} from 'vue';
import {matchesPhaseView,transitionTitle,phaseTitle,transitionOccurrences,type TransitionMatch,type RecordingFocus,type PhaseView} from '@/utils/boschPhaseTitles';
import type {StepEntry} from './composables/useProcessingStepSelection';
const props=defineProps<{entries:StepEntry[];focus?:RecordingFocus|null;intervalView?:PhaseView;transitionMatch?:TransitionMatch|null}>();
const emit=defineEmits<{corrected:[entry:StepEntry];matchTransition:[match:TransitionMatch]}>();
const scroller=ref<HTMLElement|null>(null);
const boundary=ref(0);
const entry=computed(()=>props.entries.find(e=>`${e.experimentId}:${e.file.id}`===props.focus?.entryKey));
const recording=computed(()=>entry.value?.catalog.wafers.find(w=>w.asset_id===props.focus?.assetId));
type Row={phase:string;label:string;first:number;last:number;start:number;end:number;count:number;match?:TransitionMatch};
const rows=computed(()=>{
 const all:Row[]=(recording.value?.steps??[]).flatMap(s=>s.intervals.map(r=>({phase:s.step_id,label:phaseTitle(s.step_id),first:r.first_acquisition,last:r.last_acquisition,start:r.start_time,end:r.end_time,count:r.acquisition_count}))).sort((a,b)=>a.first-b.first);
 for(let i=0;i<all.length;i++)if(all[i].phase==='transition')all[i].label=transitionTitle(all[i-1]?.phase,all[i+1]?.phase);
 const matches=recording.value?transitionOccurrences(recording.value):[];
 for(const row of all){const match=matches.find(r=>r.first_acquisition===row.first);if(match){row.match={before:match.before,after:match.after,occurrence:match.occurrence};row.label+=` · #${match.occurrence}`;}}
 const withGaps:Row[]=[];
 for(let i=0;i<all.length;i++){
  const r=all[i],previous=all[i-1];
  if(previous&&r.start-previous.end>1)withGaps.push({phase:'gap',label:'Unrecorded time gap',first:previous.last,last:r.first,start:previous.end,end:r.start,count:0});
  withGaps.push(r);
 }
 return withGaps.filter(r=>matchesPhaseView(r.phase,props.intervalView??'all'));
});
watch(()=>[props.focus,props.intervalView],async()=>{
 const row=rows.value.find(r=>r.phase===props.focus?.stepId);boundary.value=row?.first??0;
 await nextTick();const selected=scroller.value?.querySelector<HTMLElement>('tr.related');
 if(selected&&scroller.value)scroller.value.scrollTop=selected.offsetTop-scroller.value.offsetTop-35;
},{immediate:true});
const isMatched=(m:TransitionMatch)=>!!props.transitionMatch&&m.before===props.transitionMatch.before&&m.after===props.transitionMatch.after&&m.occurrence===props.transitionMatch.occurrence;
const utc=(t:number)=>new Date(t*1000).toISOString().slice(11,23);
</script>
<style scoped>
.interval-timeline{margin-top:1rem;border-top:1px solid var(--ss-border-strong);padding-top:.8rem}summary{cursor:pointer;font-weight:600}summary span,small,.empty{font-weight:normal;color:var(--ss-text-muted)}.timeline-table{max-height:22rem;overflow:auto;margin-top:.7rem}table{width:100%;text-align:left;border-collapse:collapse;font-size:.85rem}td,th{padding:.45rem;border-bottom:1px solid var(--ss-border-strong)}th{position:sticky;top:0;background:var(--ss-surface);z-index:1}.gap{font-style:italic;color:var(--ss-text-muted)}.phase-row{border:0;padding:0;background:none;color:inherit;text-align:left;cursor:pointer}.related{background:var(--ss-info-surface)}.selected{outline:1px solid var(--ss-info-strong);outline-offset:-1px}.override{display:flex;align-items:center;gap:1rem;margin-top:.7rem}.override label{display:flex;align-items:center;gap:.5rem}.override input{width:5rem;padding:.4rem;background:var(--ss-surface);color:var(--ss-text);border:1px solid var(--ss-border-strong);border-radius:4px}
</style>
