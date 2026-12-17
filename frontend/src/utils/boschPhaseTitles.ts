/** Contextual display names; source phase codes and observations stay unchanged. */
export const phaseTitle = (phase:string):string => ({etch:'Etch',passivation:'Passivation',gas1_plasma:'Gas1 plasma',mixed_plasma:'Mixed-gas plasma',stabilization:'Gas stabilization (RF off)',break:'No active plasma',transition:'Transition',unmapped:'Unassigned',background_like:'Reviewed background-like'} as Record<string,string>)[phase] ?? phase;
export function transitionTitle(before?:string,after?:string):string {
 return `Transition: ${before?phaseTitle(before):'unknown preceding step'} → ${after?phaseTitle(after):'unknown following step'}`;
}

export type PhaseView = 'all' | 'stable' | 'transient' | 'no-emission';
export function matchesPhaseView(phase:string, view:PhaseView):boolean {
 if(view==='all')return true;
 return (view==='stable'?['etch','passivation','gas1_plasma']:view==='transient'?['transition','mixed_plasma']:['stabilization','break','background_like']).includes(phase);
}
export type RecordingFocus = {entryKey:string;assetId:string;stepId:string};

export type TransitionMatch={before:string;after:string;occurrence:number};
export function transitionOccurrences(wafer:{steps:{step_id:string;intervals:{first_acquisition:number;last_acquisition:number}[]}[]}) {
 const intervals=wafer.steps.flatMap(s=>s.intervals.map(i=>({...i,phase:s.step_id}))).sort((a,b)=>a.first_acquisition-b.first_acquisition);
 const counts:Record<string,number>={};
 return intervals.flatMap((r,i)=>{
  if(r.phase!=='transition'||!intervals[i-1]||!intervals[i+1])return [];
  const before=intervals[i-1].phase,after=intervals[i+1].phase,key=`${before}:${after}`;
  counts[key]=(counts[key]??0)+1;
  return [{...r,before,after,occurrence:counts[key]}];
 });
}
