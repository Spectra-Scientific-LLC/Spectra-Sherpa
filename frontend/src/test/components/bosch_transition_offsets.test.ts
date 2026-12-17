import {mount,flushPromises} from '@vue/test-utils';
import {it,expect,vi} from 'vitest';
import Offsets from '@/views/data/BoschTransitionOffsets.vue';
const api=vi.hoisted(()=>({post:vi.fn()}));
vi.mock('@/api/client',()=>({default:api}));
it('offers independent start and end offsets only for plotted transition occurrences',async()=>{
 const entries=[{experimentId:2,file:{id:4},catalog:{date:'2024-07-05',wafers:[{asset_id:'Wafer_01',steps:[{step_id:'passivation',intervals:[{first_acquisition:1,last_acquisition:3}]},{step_id:'transition',intervals:[{first_acquisition:4,last_acquisition:9}]},{step_id:'etch',intervals:[{first_acquisition:10,last_acquisition:12}]}]}]}}] as never;
 const sources=[{experimentId:2,members:[{fileId:4,dataset:{source_identity:{object_name:'Wafer_01'},y_axis:{sample_table:{acquisition_number:[4,6,9],processing_step:['transition','transition','transition']}}}}]}] as never;
 api.post.mockResolvedValue({data:(entries as any[])[0].catalog});
 const wrapper=mount(Offsets,{props:{entries,sources,scopeKey:'local'}});
 const inputs=wrapper.findAll('input');expect(inputs).toHaveLength(2);
 await inputs[0].setValue(1);await inputs[0].trigger('keyup.enter');await flushPromises();
 expect(api.post.mock.calls[0][2].params).toMatchObject({asset_id:'Wafer_01',boundary:4,frame_shift:1});
 await inputs[1].setValue(-1);await inputs[1].trigger('keyup.enter');await flushPromises();
 expect(api.post.mock.calls[1][2].params).toMatchObject({asset_id:'Wafer_01',boundary:10,frame_shift:-1});
 expect(wrapper.emitted('corrected')).toHaveLength(2);
 await wrapper.setProps({sources:[]});expect(wrapper.findAll('input')).toHaveLength(0);
 wrapper.unmount();
});
