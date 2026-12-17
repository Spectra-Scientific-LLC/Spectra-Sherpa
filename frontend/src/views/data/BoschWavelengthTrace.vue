<template>
  <section class="wavelength-trace" aria-label="Selected wavelength trace">
    <div class="trace-heading">
      <label for="trace-wavelength">Wavelength (nm)</label>
      <div class="wavelength-control">
        <button type="button" aria-label="Previous wavelength channel" title="Previous measured wavelength" :disabled="channelIndex <= 0" @click="stepChannel(-1)">←</button>
        <input id="trace-wavelength" v-model.number="requested" type="number" step="any" aria-label="Trace wavelength (nm)" />
        <button type="button" aria-label="Next wavelength channel" title="Next measured wavelength" :disabled="channelIndex < 0 || channelIndex >= wavelengthGrid.length - 1" @click="stepChannel(1)">→</button>
      </div>
    </div>
    <p v-if="loading" role="status">Updating selected spectra…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="traces.length">
      <p class="trace-summary">The same {{ pointCount }} spectra shown above · channel {{ channels }} nm. Time zero is the first displayed acquisition in each group.</p>
      <PlotlyChart :data="traces" :layout="layout" :config="{displayModeBar:true,displaylogo:false,scrollZoom:true}" />
    </template>
    <p v-else>Select spectra above, then click a peak or enter a wavelength.</p>
  </section>
</template>
<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import PlotlyChart from '@/components/PlotlyChart.vue';
import {seriesPalette} from '@/utils/colors';
import {narrowHoverText} from '@/utils/hoverText';
import {phaseTitle} from '@/utils/boschPhaseTitles';
import type {DatasetPlotSource} from '@/types';
const props=defineProps<{sources:DatasetPlotSource[];wavelength:number|null;loading?:boolean}>();
const emit=defineEmits<{wavelengthSelected:[value:number]}>();
const requested=ref(props.wavelength??684.387);
watch(()=>props.wavelength,w=>{if(w!=null)requested.value=w;});
watch(requested,w=>{if(typeof w==='number'&&Number.isFinite(w)&&w!==props.wavelength)emit('wavelengthSelected',w);});
const wavelengthGrid=computed(()=>[...new Set(props.sources[0]?.members[0]?.dataset.x_axis?.data??[])].filter(Number.isFinite).sort((a,b)=>a-b));
const channelIndex=computed(()=>{
 if(!wavelengthGrid.value.length||!Number.isFinite(requested.value))return -1;
 let nearest=0;
 for(let i=1;i<wavelengthGrid.value.length;i++)if(Math.abs(wavelengthGrid.value[i]-requested.value)<Math.abs(wavelengthGrid.value[nearest]-requested.value))nearest=i;
 return nearest;
});
function stepChannel(direction:-1|1){
 const index=channelIndex.value+direction;
 if(channelIndex.value>=0&&index>=0&&index<wavelengthGrid.value.length)requested.value=wavelengthGrid.value[index];
}
type Point={time:number;intensity:number|null;acquisition:number;label:string;phase:string};
const projected=computed(()=>{
 const groups=new Map<string,{name:string;color:string;channel:number;points:Point[]}>();
 let error:string|null=null;
 for(const source of props.sources)for(const member of source.members){
  const d=member.dataset,waves=d.x_axis?.data,times=d.y_axis?.data;
  if(!waves?.length||!times||times.length!==d.data.length){error='Selected spectra do not have matching wavelength and acquisition-time axes.';continue;}
  if(!Number.isFinite(requested.value))continue;
  let channel=0;for(let i=1;i<waves.length;i++)if(Math.abs(waves[i]-requested.value)<Math.abs(waves[channel]-requested.value))channel=i;
  const name=member.curveGroupLabel??member.fileName,key=`${source.experimentId}:${member.fileId}:${name}`;
  if(!groups.has(key))groups.set(key,{name,color:member.curveGroupColor??seriesPalette('source')[groups.size%seriesPalette('source').length],channel:waves[channel],points:[]});
  const group=groups.get(key)!;
  const table=d.y_axis?.sample_table as Record<string,unknown[]>|undefined;
  d.data.forEach((row:number[],i:number)=>group.points.push({time:times[i],intensity:row[channel]??null,acquisition:Number(table?.acquisition_number?.[i]??i+1),label:d.y_axis?.labels?.[i]??`Acquisition ${i+1}`,phase:String(table?.processing_step?.[i]??'')}));
 }
 for(const group of groups.values())group.points.sort((a,b)=>a.time-b.time);
 return {groups:[...groups.values()],error};
});
const error=computed(()=>projected.value.error);
const pointCount=computed(()=>projected.value.groups.reduce((n,g)=>n+g.points.length,0));
const channels=computed(()=>[...new Set(projected.value.groups.map(g=>g.channel.toFixed(3)))].join(', '));
const traces=computed(()=>error.value?[]:projected.value.groups.map(g=>({type:'scatter',mode:'lines+markers',name:g.name,
 x:g.points.map(p=>p.time-g.points[0].time),y:g.points.map(p=>p.intensity),
 customdata:g.points.map(p=>[p.acquisition,new Date(p.time*1000).toISOString(),narrowHoverText(p.label),narrowHoverText(phaseTitle(p.phase))]),
 line:{color:g.color,width:1.5},marker:{color:g.color,size:g.points.length>100?3:7},
 hoverlabel:{align:'left'},hovertemplate:`<b>${narrowHoverText(g.name)}</b><br>%{customdata[2]}<br>UTC: %{customdata[1]}<br>Acquisition: %{customdata[0]}<br>Step: %{customdata[3]}<br>Elapsed: %{x:.4f} s<br>Intensity: %{y:.6g}<br>Channel: ${g.channel.toFixed(3)} nm<extra></extra>`})));
const layout=computed(()=>({height:360,margin:{t:20,l:75,r:25,b:60},xaxis:{title:{text:'Elapsed time from first displayed acquisition (s)'}},yaxis:{title:{text:'Intensity (source units)'}},showlegend:true,legend:{orientation:'h',y:-.2},hovermode:'closest',uirevision:`${requested.value}:${props.sources.map(s=>s.members.map(m=>m.curveGroupLabel)).join('|')}`}));
</script>
<style scoped>
.wavelength-trace{margin-top:1rem;padding-top:1rem;border-top:1px solid var(--ss-border-strong)}.trace-heading{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}.wavelength-control{display:flex;align-items:center;gap:.25rem}input{width:10rem;padding:.4rem;border:1px solid var(--ss-border-strong);border-radius:4px;background:var(--ss-surface);color:var(--ss-text);appearance:textfield}input::-webkit-inner-spin-button,input::-webkit-outer-spin-button{appearance:none;margin:0}button{padding:.4rem .65rem;border:1px solid var(--ss-border-strong);border-radius:4px;background:var(--ss-surface);color:var(--ss-text);cursor:pointer}button:disabled{opacity:.4;cursor:default}p{color:var(--ss-text-muted)}
</style>
