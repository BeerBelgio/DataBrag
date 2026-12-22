import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {calendarWindow,temporalArtifacts,activityLedger,verifiedLocalEvents,writeIfChanged} from '../temporal-model.mjs';

function sandbox(t){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'des-temporal-'));
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
 const dir=path.join(root,'PROJECTS/fixture');fs.mkdirSync(dir,{recursive:true});
 const file=path.join(dir,'NEXT-STEPS.md');
 fs.writeFileSync(file,[
 '# Fixture',
 '## Azione immediata — DEMO-001 / First active task',
 '- **Owner:** ECHO · **Stato:** TO_PREPARE · **Priorità:** LOW.',
 '## Chiuso — DEMO-002 / Documented closure',
 '- **Owner:** MATTE · **Stato:** DONE (2026-10-21).',
 ''].join('\n'));
 return {root,file};
}
function inputs(){
 const results=[
  {name:'beerbelgio.github.io',timeline:{
    releases:[{id:'v1',date:'2026-09-01T17:20:00Z'}],
    commits:[{id:'abc',date:'2026-08-31T23:00:00Z'},{id:'def',date:null}],
    merges:[],deploys:[{id:'pageSHA',date:'2026-11-02T09:00:00Z'}]}},
  {name:'index-html',timeline:{releases:[],commits:[],merges:[],deploys:[]}},
  {name:'b4-m4l',timeline:{releases:[],commits:[],merges:[],deploys:[]}},
  {name:'Digital-EcoSystem',timeline:{releases:[],commits:[],
    merges:[{id:'31',date:'2026-10-31T23:59:59Z'}],deploys:[]}}
 ];
 const registry={events:[
  {event_id:'DEV-B01',primary_type:'build_delivered',project_slug:'bridge',occurred_at:'2026-10-04',evidence_state:'VERIFIED'},
  {event_id:'DEV-R01',primary_type:'local_patch_revision',project_slug:'bridge',occurred_at:'2026-10-05',evidence_state:'VERIFIED'},
  {event_id:'DEV-T01',primary_type:'test_session',project_slug:'bridge',occurred_at:null,evidence_state:'VERIFIED'}]};
 const metricValues={
  'github.releases':1,'github.human_commits':2,'des.merged_prs':1,
  'github.successful_deploys':1,'builds.local_only':1,'builds.total_visualized':2,
  'collab.local_patch_revisions':1,'collab.test_sessions':1,'des.projects':1,'des.activities':1
 };
 return {results,registry,metrics:Object.fromEntries(Object.entries(metricValues).map(
  ([id,value])=>[id,{value}]))};
}
test('calendar windows use UTC calendar-month boundaries, including year transitions',()=>{
 assert.deepEqual(calendarWindow('2026-11-19'),{
  rule:'UTC_CURRENT_AND_TWO_PRECEDING_CALENDAR_MONTHS',
  months:['2026-09','2026-10','2026-11'],
  start_inclusive:'2026-09-01',end_exclusive:'2026-12-01'});
 assert.deepEqual(calendarWindow('2027-01-03').months,['2026-11','2026-12','2027-01']);
 assert.throws(()=>calendarWindow('2026-02-30'),/Invalid/);
});
test('real event chronology, explicit missing timestamps, and three-month window',t=>{
 const {root}=sandbox(t),a=temporalArtifacts({...inputs(),root,asOf:'2026-11-19'});
 assert.equal(a.snapshot.months['2026-09']['github.releases'],1);
 assert.equal(a.snapshot.months['2026-10']['des.merged_prs'],1);
 assert.equal(a.snapshot.months['2026-10']['builds.total_visualized'],1);
 assert.equal(a.snapshot.months['2026-11']['builds.total_visualized'],1);
 assert.equal(a.snapshot.months['2026-09']['github.human_commits'],0);
 assert.equal(a.snapshot.provenance['github.human_commits'].missing_timestamp,1);
 assert.equal(a.archive.events.find(x=>x.id==='def').occurred_at,null);
 assert.equal(a.archive.events.find(x=>x.id==='pageSHA').time_quality,'RUN_START_PROXY_NOT_COMPLETION');
 assert.equal(a.snapshot.activity_memory.documented_closures_by_month['2026-10'],1);
 assert.equal(a.snapshot.activity_memory.known_task_ids,2);
 assert.equal(Object.values(a.snapshot.activity_memory.synthetic_visual_seed.months).reduce((n,v)=>n+v,0),1);
 assert.equal(a.snapshot.activity_memory.synthetic_visual_seed.quality,'SYNTHETIC');
 assert.equal(a.snapshot.public_export_allowed,false);
});
test('activity memory survives removal, has no fabricated first-open date, and remains idempotent',t=>{
 const f=sandbox(t),a=activityLedger(null,f.root,'2026-11-19');
 assert.equal(a.tasks['DEMO-002'].documented_closed_on,'2026-10-21');
 assert.equal(a.tasks['DEMO-001'].first_observed_quality,'COLLECTOR_OBSERVATION_NOT_OPEN_DATE');
 assert.deepEqual(activityLedger(a,f.root,'2026-11-20'),a);
 fs.writeFileSync(f.file,[
  '## Azione immediata — DEMO-001 / First active task',
  '- **Owner:** ECHO · **Stato:** TO_PREPARE · **Priorità:** LOW.'].join('\n'));
 const b=activityLedger(a,f.root,'2026-11-22');
 assert.equal(b.tasks['DEMO-002'].present,false);
 assert.equal(b.tasks['DEMO-002'].documented_closed_on,'2026-10-21');
 assert.equal(b.tasks['DEMO-001'].first_observed_on,'2026-11-19');
});
test('partial, duplicate and inconsistent aggregate sources fail closed',t=>{
 const {root}=sandbox(t),i=inputs();
 i.registry.events[0].evidence_state='PARTIAL';
 assert.throws(()=>verifiedLocalEvents(i.registry),/Non-VERIFIED/);
 i.registry.events[0].evidence_state='VERIFIED';
 i.registry.events.push({...i.registry.events[0]});
 assert.throws(()=>verifiedLocalEvents(i.registry),/duplicate VERIFIED/);
 i.registry.events.pop();
 i.metrics['builds.total_visualized'].value=3;
 assert.throws(()=>temporalArtifacts({...i,root,asOf:'2026-11-19'}),/Temporal builds inconsistent/);
 i.metrics['builds.total_visualized'].value=2;
 i.metrics['github.human_commits'].value=4;
 assert.throws(()=>temporalArtifacts({...i,root,asOf:'2026-11-19'}),/count mismatch/);
});
test('same deterministic private archive never writes twice',t=>{
 const {root}=sandbox(t),file=path.join(root,'temporal-current.json');
 const a=temporalArtifacts({...inputs(),root,asOf:'2026-11-19'});
 assert.equal(writeIfChanged(file,a.snapshot),true);
 const bytes=fs.readFileSync(file);
 assert.equal(writeIfChanged(file,a.snapshot),false);
 assert.deepEqual(fs.readFileSync(file),bytes);
});

test('previously verified historical event remains private when API no longer lists it',t=>{
 const {root}=sandbox(t),base=inputs();
 const first=temporalArtifacts({...base,root,asOf:'2026-11-19'});
 const now=inputs();
 now.results[0].timeline.releases=[];
 now.metrics['github.releases'].value=0;
 const next=temporalArtifacts({...now,root,asOf:'2026-11-19',
   previousArchive:first.archive,previousLedger:first.ledger});
 const historical=next.archive.events.find(x=>x.metric==='github.releases');
 assert.equal(historical.id,'v1');
 assert.equal(historical.retained_from_previous_snapshot,true);
 assert.equal(next.archive.coverage.retained_historical_events,1);
 assert.equal(next.snapshot.provenance['github.releases'].cumulative,0);
 assert.equal(next.snapshot.months['2026-09']['github.releases'],1);
});
