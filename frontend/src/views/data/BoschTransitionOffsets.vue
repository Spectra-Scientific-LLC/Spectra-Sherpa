<template>
  <section v-if="rows.length" class="transition-offsets" aria-label="Plotted transition frame shifts">
    <div class="offset-heading"><strong>Plotted transitions</strong><small>Enter ± frames, then press Enter.</small></div>
    <div class="offset-table"><table><thead><tr><th>Recording</th><th>Transition</th><th>Frames</th><th>Start ± frames</th><th>End ± frames</th></tr></thead>
      <tbody><tr v-for="row in rows" :key="row.key"><td>{{ row.entry.catalog.date }} · {{ row.asset }}</td><td>{{ transitionTitle(row.before,row.after) }} #{{ row.occurrence }}</td><td>{{ row.first_acquisition }}–{{ row.last_acquisition }}</td>
        <td><input type="number" step="1" :aria-label="`${row.entry.catalog.date} ${row.asset} ${row.first_acquisition} start frame shift`" v-model.number="shifts[`${row.key}:start`]" :disabled="busy" @keyup.enter="save(row,'start')" /></td>
        <td><input type="number" step="1" :aria-label="`${row.entry.catalog.date} ${row.asset} ${row.first_acquisition} end frame shift`" v-model.number="shifts[`${row.key}:end`]" :disabled="busy" @keyup.enter="save(row,'end')" /></td>
      </tr></tbody></table></div>
    <small v-if="busy" role="status">Saving and updating both plots…</small><small v-if="saved" role="status">{{ saved }}</small><p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>
<script setup lang="ts">
import {computed,reactive,ref,watch} from 'vue';
import api from '@/api/client';
import {transitionOccurrences,transitionTitle} from '@/utils/boschPhaseTitles';
import {useScopedRequest} from '@/composables/useScopedRequest';
import {getErrorMessage} from '@/utils/errors';
import type {DatasetPlotSource} from '@/types';
import type {StepEntry} from './composables/useProcessingStepSelection';
const props=defineProps<{entries:StepEntry[];sources:DatasetPlotSource[];scopeKey:string}>();
const emit=defineEmits<{corrected:[entry:StepEntry]}>();
const shifts=reactive<Record<string,number>>({}),busy=ref(false),saved=ref(''),error=ref<string|null>(null);
const rows=computed(()=>{
 const found=new Map<string,ReturnType<typeof transitionOccurrences>[number]&{entry:StepEntry;asset:string;key:string}>();
 for(const source of props.sources)for(const member of source.members){
  const entry=props.entries.find(e=>e.experimentId===source.experimentId&&e.file.id===member.fileId);
  const asset=String(member.dataset.source_identity?.object_name??'');
  const wafer=entry?.catalog.wafers.find(w=>w.asset_id===asset);if(!entry||!wafer)continue;
  const table=member.dataset.y_axis?.sample_table as Record<string,unknown[]>|undefined;
  const acquisitions=(table?.acquisition_number??[]).map(Number);
  const steps=table?.processing_step;
  for(const interval of transitionOccurrences(wafer))if(acquisitions.some((a,i)=>steps?.[i]==='transition'&&a>=interval.first_acquisition&&a<=interval.last_acquisition)){
   const key=`${entry.experimentId}:${entry.file.id}:${asset}:${interval.first_acquisition}`;
   found.set(key,{...interval,entry,asset,key});
  }
 }
 return [...found.values()];
});
watch(rows,rs=>{for(const r of rs)for(const edge of ['start','end'])shifts[`${r.key}:${edge}`]??=0;},{immediate:true});
const requests=useScopedRequest(()=>[props.scopeKey,props.sources.map(s=>s.members.map(m=>m.curveGroupLabel).join('|')).join('|')],()=>{busy.value=false;saved.value='';error.value=null;});
async function save(row:typeof rows.value[number],edge:'start'|'end'){
 const delta=shifts[`${row.key}:${edge}`];if(busy.value||!Number.isInteger(delta)||delta===0)return;
 const ticket=requests.begin();busy.value=true;saved.value='';error.value=null;
 const boundary=edge==='start'?row.first_acquisition:row.last_acquisition+1;
 try{const response=await api.post<StepEntry['catalog']>(`/experiments/${row.entry.experimentId}/files/${row.entry.file.id}/bosch-boundary-shift`,null,{params:{asset_id:row.asset,boundary,frame_shift:delta,reason:`User override of plotted transition ${row.before} → ${row.after} #${row.occurrence}, ${edge}: ${delta>0?'+':''}${delta} acquisition frames.`},signal:ticket.signal,timeout:180000});
 if(ticket.isCurrent()){shifts[`${row.key}:${edge}`]=0;saved.value=`${row.asset} ${edge}: ${delta>0?'+':''}${delta} frames saved`;emit('corrected',{...row.entry,catalog:response.data});}}
 catch(err){if(ticket.isCurrent())error.value=getErrorMessage(err,'Could not shift this transition');}
 finally{if(ticket.isCurrent())busy.value=false;}
}
</script>
<style scoped>
.transition-offsets{margin:.7rem 0}.offset-heading{display:flex;align-items:center;gap:1rem}.offset-heading small{color:var(--ss-text-muted)}.offset-table{max-height:13rem;overflow:auto}table{width:100%;text-align:left;font-size:.82rem;border-collapse:collapse}td,th{padding:.35rem;border-bottom:1px solid var(--ss-border-strong)}input{width:5rem;padding:.25rem;background:var(--ss-surface);color:var(--ss-text);border:1px solid var(--ss-border-strong);border-radius:4px}
</style>
