// Private, deterministic temporal companion for DES Growth. No network or public writes.
import fs from 'node:fs';
import path from 'node:path';

export const TEMPORAL_SCHEMA='0.1.0';
const TYPES={
  'github.releases':'github.releases',
  'github.human_commits':'github.human_commits',
  'des.merged_prs':'des.merged_prs',
  'github.successful_deploys':'builds.total_visualized',
  'local.device_build':'builds.total_visualized',
  'collab.local_patch_revisions':'collab.local_patch_revisions',
  'collab.test_sessions':'collab.test_sessions'
};
const LOCAL_BUILD_SLUGS=new Set(['index-html-bridge','bridge','consequence-of-time']);
const MONTH=/^\d{4}-(0[1-9]|1[0-2])$/;
const ISO_DATE=/^\d{4}-\d{2}-\d{2}$/;
const ACTIVITY=/^## (?:Azione (?:immediata|in coda|in pausa)|Chiuso) — ([A-Z0-9]+-\d{3}) \/ (.+)$/gm;
const FIELD=/\*\*Stato:\*\*\s*([A-Z_]+)(?:\s*\(([^)]*)\))?/;

function dateOnly(value) {
  if(typeof value!=='string'||!value.trim())return null;
  const iso=value.slice(0,10);
  if(!ISO_DATE.test(iso))return null;
  const d=new Date(iso+'T00:00:00Z');
  return Number.isNaN(d.valueOf())||d.toISOString().slice(0,10)!==iso?null:iso;
}
export function monthOf(value){const d=dateOnly(value);return d?d.slice(0,7):null;}
function shiftMonth(month,delta){
  if(!MONTH.test(month))throw Error('Invalid calendar month: '+month);
  const [y,m]=month.split('-').map(Number);
  return new Date(Date.UTC(y,m-1+delta,1)).toISOString().slice(0,7);
}
export function calendarWindow(asOf){
  const anchor=monthOf(asOf);
  if(!anchor)throw Error('Invalid as_of');
  const months=[-2,-1,0].map(n=>shiftMonth(anchor,n));
  return {rule:'UTC_CURRENT_AND_TWO_PRECEDING_CALENDAR_MONTHS',
    months,start_inclusive:months[0]+'-01',
    end_exclusive:shiftMonth(anchor,1)+'-01'};
}
function event(metric,id,date,source,quality='DIRECT_VERIFIED'){
  if(!id)throw Error('Temporal event missing stable ID for '+metric);
  return {metric,id:String(id),occurred_at:dateOnly(date),
    time_quality:dateOnly(date)?quality:'MISSING_TIMESTAMP',source};
}
function unique(list,metric) {
  const found=new Map();
  for(const e of list){
    const key=e.metric+'|'+e.source+'|'+e.id;
    const old=found.get(key);
    if(!old){found.set(key,e);continue;}
    if(old.occurred_at&&e.occurred_at&&old.occurred_at!==e.occurred_at)
      throw Error('Conflicting timestamps for '+metric+': '+key);
    if(!old.occurred_at&&e.occurred_at)found.set(key,e);
  }
  return [...found.values()].sort((a,b)=>
    a.metric.localeCompare(b.metric)||a.source.localeCompare(b.source)||a.id.localeCompare(b.id));
}
export function githubEvents(inputs){
  const events=[];
  for(const r of inputs){
    const source='github:'+r.name;
    for(const x of r.timeline?.releases||[])events.push(event('github.releases',x.id,x.date,source));
    for(const x of r.timeline?.commits||[])events.push(event('github.human_commits',x.id,x.date,source));
    if(r.name==='Digital-EcoSystem')
      for(const x of r.timeline?.merges||[])events.push(event('des.merged_prs',x.id,x.date,source));
    else for(const x of r.timeline?.deploys||[])
      events.push(event('github.successful_deploys',x.id,x.date,source,'RUN_START_PROXY_NOT_COMPLETION'));
  }
  return unique(events,'github');
}
export function verifiedLocalEvents(registry){
  if(!registry||!Array.isArray(registry.events))throw Error('Missing verified event registry');
  const all=[];
  const map={local_patch_revision:'collab.local_patch_revisions',test_session:'collab.test_sessions'};
  const seen=new Set();
  for(const x of registry.events){
    if(x.evidence_state!=='VERIFIED')throw Error('Non-VERIFIED event in active register');
    if(!x.event_id||seen.has(x.event_id))throw Error('Invalid/duplicate VERIFIED event ID');
    seen.add(x.event_id);
    const metric=x.primary_type==='build_delivered'&&LOCAL_BUILD_SLUGS.has(x.project_slug)
      ?'local.device_build':map[x.primary_type];
    if(metric)all.push(event(metric,x.event_id,x.occurred_at,'METRIC-EVENTS.json','VERIFIED_DOCUMENTED_DATE'));
  }
  return unique(all,'local');
}
function extractActivities(root){
  const directory=path.join(root,'PROJECTS');
  const out=[];
  for(const folder of fs.readdirSync(directory).sort()){
    if(folder.startsWith('_'))continue;
    const filename=path.join(directory,folder,'NEXT-STEPS.md');
    if(!fs.existsSync(filename))continue;
    const text=fs.readFileSync(filename,'utf8');
    const found=[...text.matchAll(ACTIVITY)];
    for(let i=0;i<found.length;i++){
      const m=found[i],end=found[i+1]?.index??text.length;
      const part=text.slice(m.index+m[0].length,end);
      const status=part.match(FIELD);
      if(!status)continue;
      const rawDate=status[2]||'';
      const explicit=rawDate.match(/^(\d{4}-\d{2}-\d{2}|\d{2}\/\d{2}\/\d{4})/);
      let documentedDate=null;
      if(explicit){
        const v=explicit[1];
        documentedDate=dateOnly(v.includes('/')?v.split('/').reverse().join('-'):v);
      }
      out.push({id:m[1],project:folder,state:status[1],label:m[2],
        documented_closed_on:['DONE','COMPLETED'].includes(status[1])?documentedDate:null});
    }
  }
  return out;
}
export function activityLedger(previous,root,asOf){
  if(!dateOnly(asOf))throw Error('Invalid activity observation date');
  const old=previous?.tasks||{},next={};
  for(const [id,v] of Object.entries(old))next[id]={...v,present:false};
  const seen=new Set();
  for(const a of extractActivities(root)){
    if(seen.has(a.id))throw Error('Duplicate activity ID in temporal source: '+a.id);
    seen.add(a.id);
    const before=next[a.id];
    if(before&&before.project!==a.project)throw Error('Activity ID changed project: '+a.id);
    next[a.id]={
      id:a.id,project:a.project,label:a.label,state:a.state,present:true,
      first_observed_on:before?.first_observed_on||asOf,
      first_observed_quality:'COLLECTOR_OBSERVATION_NOT_OPEN_DATE',
      documented_closed_on:a.documented_closed_on||before?.documented_closed_on||null,
      closure_quality:(a.documented_closed_on||before?.documented_closed_on)?
        'DOCUMENTED_DIARY_DATE_NOT_INDEPENDENT_RUNTIME':'UNKNOWN'
    };
  }
  return {schema_version:TEMPORAL_SCHEMA,visibility:'PRIVATE',
    purpose:'Persistent task-ID memory; observations are not actual activity occurrence dates',
    tasks:Object.fromEntries(Object.entries(next).sort(([a],[b])=>a.localeCompare(b)))};
}
function statsFor(events,metric,month){
  const matching=events.filter(e=>e.metric===metric&&e.occurred_at&&e.occurred_at.slice(0,7)===month);
  return matching.length;
}
function metricCount(metrics,key){
  const x=metrics[key]?.value;
  if(!Number.isInteger(x)||x<0)throw Error('Missing official aggregate for '+key);
  return x;
}
export function temporalArtifacts({results,registry,previousLedger,previousArchive,root,asOf,metrics}){
  const window=calendarWindow(asOf);
  const ledger=activityLedger(previousLedger,root,asOf);
  const observed=unique([...githubEvents(results),...verifiedLocalEvents(registry)],'combined');
  // Preserve previously recorded, once-verified events if an upstream API no
  // longer returns them. They are historical memory, NOT current counters.
  const identity=e=>e.metric+'|'+e.source+'|'+e.id;
  const visible=new Set(observed.map(identity));
  const retained=(previousArchive?.events||[]).filter(e=>!visible.has(identity(e))).map(e=>({
    ...e,retained_from_previous_snapshot:true
  }));
  const events=unique([...observed,...retained],'combined');
  const authoritative={
    'github.releases':metricCount(metrics,'github.releases'),
    'github.human_commits':metricCount(metrics,'github.human_commits'),
    'des.merged_prs':metricCount(metrics,'des.merged_prs'),
    'github.successful_deploys':metricCount(metrics,'github.successful_deploys'),
    'local.device_build':metricCount(metrics,'builds.local_only'),
    'collab.local_patch_revisions':metricCount(metrics,'collab.local_patch_revisions'),
    'collab.test_sessions':metricCount(metrics,'collab.test_sessions')
  };
  const provenance={},months={};
  for(const [metric,expected] of Object.entries(authoritative)){
    const subset=observed.filter(e=>e.metric===metric);
    if(subset.length!==expected)throw Error('Temporal source count mismatch for '+metric+
      ': got '+subset.length+' expected '+expected);
    provenance[metric]={cumulative:expected,dated:subset.filter(e=>e.occurred_at).length,
      missing_timestamp:subset.filter(e=>!e.occurred_at).length,
      historical_coverage:'VERIFIED_SOURCE_EVENTS_ONLY'};
  }
  for(const month of window.months){
    months[month]={};
    for(const metric of Object.keys(authoritative))months[month][metric]=statsFor(events,metric,month);
    months[month]['builds.total_visualized']=
      months[month]['github.successful_deploys']+months[month]['local.device_build'];
  }
  const tasks=Object.values(ledger.tasks);
  const undated=tasks.filter(t=>!t.documented_closed_on);
  const prior=[-3,-2,-1].map(x=>shiftMonth(window.months[2],x));
  const synthetic=Object.fromEntries(prior.map(month=>[month,0]));
  // Stable visual allocation only. Never stored as real dated events.
  undated.sort((a,b)=>a.id.localeCompare(b.id)).forEach((_,i)=>synthetic[prior[i%3]]++);
  const datedClosures=Object.fromEntries(window.months.map(m=>[m,tasks.filter(t=>
    t.documented_closed_on?.startsWith(m)).length]));
  const archive={schema_version:TEMPORAL_SCHEMA,visibility:'PRIVATE',
    coverage:{github:'LISTED_EVENTS_WITH_AVAILABLE_TIMESTAMPS',
      local_registry:'VERIFIED_THROUGH_2026-10-23; RECENT_LOCAL_EVENTS_NOT_YET_RECONCILED',
      task_dates:'ONLY_EXPLICIT_DIARY_CLOSURE_DATES',
      incomplete:true,retained_historical_events:retained.length},
    events};
  const snapshot={schema_version:TEMPORAL_SCHEMA,visibility:'PRIVATE',
    public_export_allowed:false,window,provenance,months,
    cumulative_reference:{
      'des.projects':metricCount(metrics,'des.projects'),
      'des.activities':metricCount(metrics,'des.activities'),
      'builds.total_visualized':metricCount(metrics,'builds.total_visualized')},
    activity_memory:{known_task_ids:tasks.length,present_open:tasks.filter(t=>t.present&&
      !['DONE','COMPLETED'].includes(t.state)).length,
      documented_closures_by_month:datedClosures,
      unknown_real_open_dates:tasks.length,
      synthetic_visual_seed:{quality:'SYNTHETIC',not_real_events:true,
        rule:'EVEN_DISTRIBUTION_OF_UNDATED_TASK_IDS_OVER_THREE_COMPLETE_PRECEDING_MONTHS',
        months:synthetic}},
    limits:['No inferred dates from cumulative deltas',
      'Commit committer date is Git metadata, not verified work-session time',
      'Deployment date is workflow start proxy, not completion timestamp',
      'Missing event dates excluded from monthly buckets',
      'Task first-observed date is not actual opening date']};
  if(snapshot.activity_memory.present_open!==snapshot.cumulative_reference['des.activities'])
    throw Error('Temporal task scan differs from authoritative DES activities');
  if(provenance['github.successful_deploys'].cumulative+
    provenance['local.device_build'].cumulative!==snapshot.cumulative_reference['builds.total_visualized'])
    throw Error('Temporal builds inconsistent with official cumulative definition');
  return {archive,ledger,snapshot};
}
export function writeIfChanged(filename,data){
  const bytes=JSON.stringify(data,null,2)+'\n';
  if(fs.existsSync(filename)&&fs.readFileSync(filename,'utf8')===bytes)return false;
  fs.writeFileSync(filename,bytes);
  return true;
}
