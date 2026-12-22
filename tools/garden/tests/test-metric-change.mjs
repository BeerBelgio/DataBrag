import test from 'node:test';
import assert from 'node:assert/strict';
import {meaningfulSnapshotChanged as changed} from '../metric-change.mjs';
const p={as_of:'2026-10-20',metrics:{commits:{value:420,quality:'DIRECT_VERIFIED',observed_at:'2026-10-20'}},
 active_event_counts:{verified:73,partial:0,excluded_after_review:13},visibility:'PRIVATE',public_export_allowed:false};
const clone=()=>structuredClone(p);
test('no update from date-only changes, even weeks later',()=>{const x=clone();x.as_of='2026-11-10';x.metrics.commits.observed_at='2026-11-10';assert.equal(changed(p,x),false)});
test('metric value change triggers',()=>{const x=clone();x.metrics.commits.value++;assert.equal(changed(p,x),true)});
test('metric quality change triggers',()=>{const x=clone();x.metrics.commits.quality='UNKNOWN';assert.equal(changed(p,x),true)});
test('by_repository breakdown matters',()=>{const x=clone();x.metrics.deploy={value:2,by_repository:{x:2}};assert.equal(changed(p,x),true)});
test('key ordering is irrelevant',()=>{const x=clone();x.metrics={extra:{value:1},...x.metrics};const y=clone();y.metrics.extra={value:1};assert.equal(changed(x,y),false)});
test('verified count matters, historical excluded number does not',()=>{const x=clone();x.active_event_counts.excluded_after_review=20;assert.equal(changed(p,x),false);x.active_event_counts.verified=74;assert.equal(changed(p,x),true)});
