import {it,expect} from 'vitest';
import {isReactive,ref} from 'vue';
import {compactBoschPreview} from '@/utils/compactBoschPreview';
import type {SherpaDatasetDict} from '@/types';
it('compacts exact float32 observations without altering precision, missing values or identity',()=>{
 const input={data:[[1,2.5,3],[.1,null,2]],y_axis:{sample_table:{sample_id:['a','b']}}} as unknown as SherpaDatasetDict;
 const output=compactBoschPreview(input);
 expect(output.data[0]).toBeInstanceOf(Float32Array);
 expect(Array.from(output.data[0])).toEqual(input.data[0]);
 expect(output.data[1]).toBe(input.data[1]);
 expect(output.y_axis).toBe(input.y_axis);
 expect(isReactive(ref(output).value)).toBe(false);
 expect(Array.isArray(input.data[0])).toBe(true);
});
