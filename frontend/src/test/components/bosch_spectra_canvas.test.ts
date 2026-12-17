import {mount} from '@vue/test-utils';
import {nextTick} from 'vue';
import {it,expect,vi} from 'vitest';
import Canvas from '@/views/data/BoschSpectraCanvas.vue';
it('draws every acquisition and channel, while wavelength edits only move the marker',async()=>{
 const callbacks=new Map<number,FrameRequestCallback>();let id=0;
 vi.stubGlobal('requestAnimationFrame',(fn:FrameRequestCallback)=>{callbacks.set(++id,fn);return id;});
 vi.stubGlobal('cancelAnimationFrame',(key:number)=>callbacks.delete(key));
 vi.stubGlobal('ResizeObserver',class{observe(){}disconnect(){}});
 const coordinates:number[][]=[];
 const ctx=new Proxy({lineTo:(x:number,y:number)=>coordinates.push([x,y])},{get:(o,k)=>k in o?o[k as keyof typeof o]:()=>{}});
 const mock=vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(ctx as never);
 const data=Array.from({length:205},(_,i)=>[i,i+1,i+2]);
 const sources=[{experimentId:1,members:[{fileId:1,fileName:'Day.nc',dataset:{data,x_axis:{data:[200,300,400]}}}]}];
 const wrapper=mount(Canvas,{props:{sources:sources as never,wavelength:300}});
 for(let pass=0;callbacks.size&&pass<100;pass++){const pending=[...callbacks.values()];callbacks.clear();pending.forEach(fn=>fn(0));}
 await nextTick();
 expect(wrapper.text()).toContain('205 / 205 spectra drawn');
 // Seven horizontal and seven vertical grid lines, then two segments per spectrum.
 expect(coordinates).toHaveLength(14+205*2);
 const before=coordinates.length;
 await wrapper.setProps({wavelength:400});
 expect(coordinates).toHaveLength(before);
 expect(callbacks.size).toBe(0);
 expect(data[204]).toEqual([204,205,206]);
 wrapper.unmount();mock.mockRestore();vi.unstubAllGlobals();
});
