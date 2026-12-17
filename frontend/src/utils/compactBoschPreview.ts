import {markRaw} from 'vue';
import type {SherpaDatasetDict} from '@/types';
/** Compact only values exactly representable as float32. Preserve every value,
 * including nulls and higher precision inputs, without rounding or averaging. */
export function compactBoschPreview(dataset:SherpaDatasetDict):SherpaDatasetDict {
 return markRaw({...dataset,data:dataset.data.map(row=>
  row.every((value:unknown)=>typeof value==='number'&&Math.fround(value)===value)
   ? new Float32Array(row as number[]) as unknown as number[] : row,
 )});
}
