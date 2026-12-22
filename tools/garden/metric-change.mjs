// Pure, deterministic comparator for metrics; timestamps are not activities.
export function meaningfulState(s){
 const keys=['value','quality','by_repository','verified_count','partial_count','deploys','local_only','unresolved_excluded'];
 const metrics={};
 for(const id of Object.keys(s.metrics||{}).sort()){
  const item=s.metrics[id]||{},record={};
  for(const key of keys)if(item[key]!==undefined)record[key]=key==='by_repository'&&item[key]?
    Object.fromEntries(Object.entries(item[key]).sort(([a],[b])=>a.localeCompare(b))):item[key];
  metrics[id]=record;
 }
 return {metrics,active:{verified:s.active_event_counts?.verified,partial:s.active_event_counts?.partial},
  visibility:s.visibility,public_export_allowed:s.public_export_allowed};
}
export const meaningfulSnapshotChanged=(a,b)=>JSON.stringify(meaningfulState(a))!==JSON.stringify(meaningfulState(b));
