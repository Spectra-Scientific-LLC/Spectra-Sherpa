<template>
  <section aria-label="Reviewed frame labels">
    <h3>Reviewed frame labels</h3>
    <p>Correct a spectrum's analysis label by its acquisition number. Original source and recipe labels remain preserved.</p>
    <div class="fields">
      <label>Recording<select v-model="asset" aria-label="Correction recording"><option v-for="w in entry?.catalog.wafers ?? []" :key="w.asset_id">{{ w.asset_id }}</option></select></label>
      <label>Acquisition<input v-model.number="acquisition" type="number" min="1" aria-label="Correction acquisition" /></label>
      <label>Spectral label<select v-model="label" aria-label="Corrected spectral label"><option value="background_like">Background-like</option><option value="etch">Etch-like</option><option value="passivation">Passivation-like</option><option value="gas1_plasma">Gas1 plasma-like</option><option value="transition">Uncertain / transition</option></select></label>
      <label>Reason<input v-model="reason" aria-label="Correction reason" /></label>
      <button :disabled="busy || !entry || !reason.trim()" @click="save">Save reviewed label</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="saved" role="status">Reviewed label saved; comparison and time plot refreshed.</p>
    <table v-if="rows.length"><thead><tr><th>Recording</th><th>Acquisition</th><th>UTC timestamp</th><th>Original → reviewed</th><th>Reason</th></tr></thead><tbody><tr v-for="(r,i) in rows" :key="i"><td>{{ r.asset_id }}</td><td>{{ r.acquisition }}{{ r.last_acquisition ? `–${r.last_acquisition}` : '' }}</td><td>{{ new Date(r.timestamp*1000).toISOString() }}</td><td>{{ r.original_label }} → {{ r.label }}</td><td>{{ r.frame_shift ? `${r.frame_shift > 0 ? '+' : ''}${r.frame_shift} frames · boundary ${r.boundary_before} → ${r.boundary_after} · ` : '' }}{{ r.reason }}</td></tr></tbody></table>
  </section>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue';
import api from '@/api/client';
import { useScopedRequest } from '@/composables/useScopedRequest';
import { getErrorMessage } from '@/utils/errors';
import type { StepEntry } from './composables/useProcessingStepSelection';
const props=defineProps<{entry?:StepEntry; scopeKey:string}>();
const emit=defineEmits<{corrected:[]}>();
type Row={asset_id:string;acquisition:number;last_acquisition?:number;frame_shift?:number;boundary_before?:number;boundary_after?:number;timestamp:number;original_label:string;label:string;reason:string};
const asset=ref('Wafer_01'),acquisition=ref(1),label=ref('background_like'),reason=ref('');
const rows=ref<Row[]>([]),busy=ref(false),error=ref<string|null>(null),saved=ref(false);
const requests=useScopedRequest(()=>[props.scopeKey,props.entry?.experimentId,props.entry?.file.id],()=>{rows.value=[];busy.value=false;error.value=null;saved.value=false;});
watch(()=>[props.scopeKey,props.entry?.experimentId,props.entry?.file.id],async()=>{
 const e=props.entry;if(!e)return;const t=requests.begin();
 try {const r=await api.get<Row[]>(`/experiments/${e.experimentId}/files/${e.file.id}/bosch-label-corrections`,{signal:t.signal});if(t.isCurrent())rows.value=r.data;}
 catch(err){if(t.isCurrent())error.value=getErrorMessage(err,'Could not read reviewed labels');}
},{immediate:true});
async function save(){const e=props.entry;if(!e)return;const t=requests.begin();busy.value=true;saved.value=false;
 try{const r=await api.post<Row[]>(`/experiments/${e.experimentId}/files/${e.file.id}/bosch-label-corrections`,null,{params:{asset_id:asset.value,acquisition:acquisition.value,label:label.value,reason:reason.value},signal:t.signal,timeout:180000});if(t.isCurrent()){rows.value=r.data;saved.value=true;emit('corrected');}}
 catch(err){if(t.isCurrent())error.value=getErrorMessage(err,'Could not save reviewed label');}
 finally{if(t.isCurrent())busy.value=false;}
}
</script>
<style scoped>
section{border-top:1px solid var(--ss-border-strong);margin-top:1rem;padding-top:1rem}.fields{display:flex;flex-wrap:wrap;gap:0.7rem;align-items:end}label{display:flex;flex-direction:column}input,select,button{padding:0.5rem;background:var(--ss-surface);color:var(--ss-text);border:1px solid var(--ss-border-strong);border-radius:4px}table{width:100%;text-align:left;margin-top:1rem}td,th{padding:0.4rem;border-bottom:1px solid var(--ss-border-strong)}
</style>
