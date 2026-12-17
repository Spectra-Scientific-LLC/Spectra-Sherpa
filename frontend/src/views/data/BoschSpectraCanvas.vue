<template>
  <section aria-label="Full acquisition spectra" class="canvas-spectra">
    <div class="canvas-toolbar"><span role="status">{{ status }}</span><span>Drag to zoom · double-click to reset</span><button @click="reset">Reset zoom</button><button @click="download">Download PNG</button></div>
    <div ref="host" class="canvas-host" @pointermove="point" @pointerleave="hover=null" @pointerdown="begin" @pointerup="finish" @dblclick="reset">
      <canvas ref="canvas" aria-label="All selected spectra without averaging" />
      <div v-if="markerX!=null" class="channel-marker" :style="{left:`${markerX}px`}" />
      <div v-if="hover" class="cursor-marker" :style="{left:`${hover.x}px`}" />
      <div v-if="hover" class="spectrum-hover" :style="{left:`${Math.min(hover.x+12,width-265)}px`}">{{ hover.text }}</div>
    </div>
  </section>
</template>
<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import type {DatasetPlotSource} from '@/types';
import {SCIENTIFIC_COLORS} from '@/theme/plotTheme';
const props=defineProps<{sources:DatasetPlotSource[];wavelength:number|null}>();
const emit=defineEmits<{wavelengthSelected:[value:number]}>();
const canvas=ref<HTMLCanvasElement|null>(null),host=ref<HTMLElement|null>(null),width=ref(800),status=ref('');
const height=480,left=66,right=20,top=20,bottom=58;
const members=computed(()=>props.sources.flatMap(s=>s.members));
const count=computed(()=>members.value.reduce((n,m)=>n+m.dataset.data.length,0));
const range=ref<[number,number]>([0,1]),fullRange=ref<[number,number]>([0,1]);
let yMin=0,yMax=1,revision=0,frame=0,observer:ResizeObserver|undefined,down:number|null=null;
const hover=ref<{x:number;text:string}|null>(null);
const xPixel=(x:number)=>left+(x-range.value[0])/(range.value[1]-range.value[0])*(width.value-left-right);
const markerX=computed(()=>{
 const waves=members.value[0]?.dataset.x_axis?.data;if(!waves?.length||props.wavelength==null)return null;
 const wave=waves.reduce((a,b)=>Math.abs(b-props.wavelength!)<Math.abs(a-props.wavelength!)?b:a,waves[0]);
 const x=xPixel(wave);return x>=left&&x<=width.value-right?x:null;
});
function axes(ctx:CanvasRenderingContext2D){
 ctx.clearRect(0,0,width.value,height);ctx.fillStyle=SCIENTIFIC_COLORS.paper;ctx.fillRect(0,0,width.value,height);
 ctx.font='12px sans-serif';ctx.strokeStyle=SCIENTIFIC_COLORS.reference;ctx.fillStyle=SCIENTIFIC_COLORS.referenceStrong;
 for(let i=0;i<=6;i++){
  const x=left+(width.value-left-right)*i/6,y=top+(height-top-bottom)*i/6;
  ctx.globalAlpha=.2;ctx.beginPath();ctx.moveTo(x,top);ctx.lineTo(x,height-bottom);ctx.moveTo(left,y);ctx.lineTo(width.value-right,y);ctx.stroke();ctx.globalAlpha=1;
  ctx.textAlign='center';ctx.fillText((range.value[0]+(range.value[1]-range.value[0])*i/6).toFixed(1),x,height-bottom+20);
  ctx.textAlign='right';ctx.fillText((yMax-(yMax-yMin)*i/6).toPrecision(3),left-7,y+4);
 }
 ctx.textAlign='center';ctx.fillText('Wavelength (nm)',width.value/2,height-10);
 ctx.save();ctx.translate(15,height/2);ctx.rotate(-Math.PI/2);ctx.fillText('Intensity (source units)',0,0);ctx.restore();
}
function draw(){
 const token=++revision;cancelAnimationFrame(frame);const ctx=canvas.value?.getContext('2d');if(!ctx)return;
 axes(ctx);let member=0,row=0,done=0;
 const batch=()=>{
  if(token!==revision)return;const deadline=performance.now()+12;
  ctx.save();ctx.beginPath();ctx.rect(left,top,width.value-left-right,height-top-bottom);ctx.clip();
  while(member<members.value.length&&performance.now()<deadline){
   const m=members.value[member],waves=m.dataset.x_axis?.data??[];
   if(row>=m.dataset.data.length){member++;row=0;continue;}
   const values=m.dataset.data[row++];ctx.strokeStyle=m.curveGroupColor??SCIENTIFIC_COLORS.observation;ctx.lineWidth=1;ctx.globalAlpha=.6;ctx.beginPath();let connected=false;
   for(let i=0;i<waves.length;i++){
    const value=values[i];if(value==null||!Number.isFinite(value)){connected=false;continue;}
    const x=xPixel(waves[i]),y=top+(yMax-value)/(yMax-yMin)*(height-top-bottom);
    if(connected)ctx.lineTo(x,y);else ctx.moveTo(x,y);connected=true;
   }
   ctx.stroke();done++;
  }
  ctx.restore();status.value=`${done.toLocaleString()} / ${count.value.toLocaleString()} spectra drawn · every wavelength channel`;
  if(member<members.value.length)frame=requestAnimationFrame(batch);
 };
 frame=requestAnimationFrame(batch);
}
function load(){
 const token=++revision;cancelAnimationFrame(frame);hover.value=null;
 const waves=members.value[0]?.dataset.x_axis?.data??[];
 if(!waves.length){status.value='No spectra selected';return;}
 fullRange.value=[Math.min(...waves),Math.max(...waves)];range.value=[...fullRange.value];
 let member=0,row=0,done=0,min=Infinity,max=-Infinity;
 const scan=()=>{
  if(token!==revision)return;const deadline=performance.now()+12;
  while(member<members.value.length&&performance.now()<deadline){
   const data=members.value[member].dataset.data;
   if(row>=data.length){member++;row=0;continue;}
   for(const value of data[row++])if(value!=null&&Number.isFinite(value)){if(value<min)min=value;if(value>max)max=value;}
   done++;
  }
  status.value=`Preparing ${done.toLocaleString()} / ${count.value.toLocaleString()} spectra…`;
  if(member<members.value.length)frame=requestAnimationFrame(scan);
  else{const pad=(max-min||1)*.05;yMin=min-pad;yMax=max+pad;draw();}
 };frame=requestAnimationFrame(scan);
}
function localX(e:PointerEvent){return e.clientX-(host.value?.getBoundingClientRect().left??0);}
function valueAt(x:number){return range.value[0]+(x-left)/(width.value-left-right)*(range.value[1]-range.value[0]);}
function point(e:PointerEvent){
 const x=localX(e);if(x<left||x>width.value-right){hover.value=null;return;}
 const wave=valueAt(x),y=e.clientY-(host.value?.getBoundingClientRect().top??0);
 const target=yMax-(y-top)/(height-top-bottom)*(yMax-yMin);let distance=Infinity,text='';
 for(const m of members.value){const waves=m.dataset.x_axis?.data??[];if(!waves.length)continue;
  let channel=0;for(let i=1;i<waves.length;i++)if(Math.abs(waves[i]-wave)<Math.abs(waves[channel]-wave))channel=i;
  for(let r=0;r<m.dataset.data.length;r++){const intensity=m.dataset.data[r][channel];if(intensity==null)continue;const delta=Math.abs(intensity-target);if(delta<distance){distance=delta;text=`${m.curveGroupLabel??m.fileName}\n${m.dataset.y_axis?.labels?.[r]??`Spectrum ${r+1}`}\n${waves[channel].toFixed(3)} nm · ${intensity.toPrecision(6)}`;}}
 }hover.value={x,text};
}
function begin(e:PointerEvent){down=localX(e);host.value?.setPointerCapture(e.pointerId);}
function finish(e:PointerEvent){
 const end=localX(e),start=down;down=null;if(start==null||start<left||start>width.value-right)return;
 if(Math.abs(end-start)>8){const low=valueAt(Math.max(left,Math.min(start,end))),high=valueAt(Math.min(width.value-right,Math.max(start,end)));if(high>low){range.value=[low,high];draw();}}
 else{const waves=members.value[0]?.dataset.x_axis?.data??[];if(waves.length){const wave=valueAt(end);emit('wavelengthSelected',waves.reduce((a,b)=>Math.abs(b-wave)<Math.abs(a-wave)?b:a,waves[0]));}}
}
function reset(){range.value=[...fullRange.value];draw();}
function download(){const a=document.createElement('a');a.download='selected-spectra.png';a.href=canvas.value?.toDataURL('image/png')??'';a.click();}
function size(){if(!canvas.value||!host.value)return;width.value=host.value.clientWidth;const ratio=window.devicePixelRatio||1;canvas.value.width=width.value*ratio;canvas.value.height=height*ratio;canvas.value.getContext('2d')?.scale(ratio,ratio);load();}
watch(()=>props.sources,load);
onMounted(()=>{observer=new ResizeObserver(size);if(host.value)observer.observe(host.value);size();});
onBeforeUnmount(()=>{revision++;cancelAnimationFrame(frame);observer?.disconnect();});
</script>
<style scoped>
.canvas-toolbar{display:flex;gap:.7rem;align-items:center;font-size:.78rem;color:var(--ss-text-muted);margin:.5rem 0;flex-wrap:wrap}.canvas-toolbar [role=status]{margin-right:auto}.canvas-toolbar button{background:var(--ss-surface);color:var(--ss-text);border:1px solid var(--ss-border-strong);border-radius:4px;padding:.3rem .5rem}.canvas-host{position:relative;height:480px;touch-action:none;cursor:crosshair}canvas{width:100%;height:480px}.channel-marker,.cursor-marker{position:absolute;top:20px;bottom:58px;border-left:2px dashed var(--ss-text-muted);pointer-events:none}.cursor-marker{border-left:1px solid var(--ss-text-muted)}.spectrum-hover{position:absolute;top:25px;white-space:pre-wrap;overflow-wrap:anywhere;width:240px;background:var(--ss-surface);border:1px solid var(--ss-border-strong);padding:.5rem;font-size:.75rem;pointer-events:none}
</style>
