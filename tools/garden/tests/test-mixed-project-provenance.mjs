import {test} from 'node:test';
import assert from 'node:assert/strict';
import {classifyCommitIdentity,declaredCoauthors,desProjectsFromPaths,
 deriveMixedProvenance,MIXED_POLICY} from '../mixed-project-provenance.mjs';
const OWNER={id:310602177,login:'BeerBelgio',type:'User'};
const OTHER={id:9082,login:'external-contributor',type:'User'};
const SHA='a'.repeat(40),D='b'.repeat(40);
const commit=(sha=SHA,author=OWNER,message='Owner work')=>({
 sha,author,committer:OWNER,commit:{message}
});
const event=(repo,sha)=>({
 metric:'github.human_commits',source:'github:'+repo,id:sha,
 occurred_at:'2026-11-21',time_quality:'DIRECT_VERIFIED'
});
const archive=(entries)=>({schema_version:'0.1.0',visibility:'PRIVATE',events:entries});
const initial={schema_version:'0.1.0',policy:MIXED_POLICY,visibility:'PRIVATE',
 public_export_allowed:false,records:[],review_required_count:0};
const results=(repo,commits)=>[
 {name:'beerbelgio.github.io',main_commits:repo==='beerbelgio.github.io'?commits:[]},
 {name:'index-html',main_commits:repo==='index-html'?commits:[]},
 {name:'b4-m4l',main_commits:repo==='b4-m4l'?commits:[]},
 {name:'Digital-EcoSystem',main_commits:repo==='Digital-EcoSystem'?commits:[]}
];
test('pure owner or web-flow and Bots are not collaborators',()=>{
 assert.equal(classifyCommitIdentity(commit()).kind,'OWNER_GITHUB_ID');
 const w=commit();w.committer={id:19864447,type:'User',login:'web-flow'};
 assert.equal(classifyCommitIdentity(w).kind,'OWNER_GITHUB_ID');
 const bot={...commit(),author:{id:8,login:'github-actions[bot]',type:'Bot'}};
 assert.equal(classifyCommitIdentity(bot).kind,'OWNER_GITHUB_ID');
});
test('nonowner verified account triggers automatic source-bound per-project stripe',()=>{
 const repo='index-html',c=commit(SHA,OTHER);
 const records=deriveMixedProvenance({
  results:results(repo,[c]),archive:archive([event(repo,SHA)]),previous:initial
 }).records;
 assert.equal(records.length,1);
 assert.equal(records[0].project_slug,'index-html');
 assert.equal(records[0].proof_type,'EXTERNAL_GITHUB_ACCOUNT');
 assert.equal(records[0].actor_id,OTHER.id);
 assert.equal(records[0].event_key,'github.human_commits|github:index-html|'+SHA);
 assert.match(records[0].source_event_sha256,/^[a-f0-9]{64}$/);
});
test('DES contributions map only real PROJECTS paths; multi-project mapped individually',()=>{
 const candidate=deriveMixedProvenance({
  results:results('Digital-EcoSystem',[commit(SHA,OTHER)]),
  archive:archive([event('Digital-EcoSystem',SHA)]),
  desCommitPaths:{[SHA]:['PROJECTS/bridge/STATUS.md',
   'PROJECTS/index-html/NEXT-STEPS.md','README.md']},previous:initial});
 assert.deepEqual(candidate.records.map(x=>x.project_slug),['bridge','index-html']);
 assert.deepEqual(desProjectsFromPaths(['README.md','PREVIEWS/spathiphyllum-garden/demo.svg']),[]);
 const unknown=deriveMixedProvenance({
  results:results('Digital-EcoSystem',[commit(SHA,OTHER)]),
  archive:archive([event('Digital-EcoSystem',SHA)]),previous:initial});
 assert.equal(unknown.records.length,0);
 assert.equal(unknown.review_required_count,1);
});
test('unknown coauthor identity is reviewed, verified GitHub noreply identity is automatic',()=>{
 const c=commit(SHA,OWNER,'work\nCo-authored-by: Friend <9090+friend@users.noreply.github.com>');
 assert.deepEqual(declaredCoauthors(c.commit.message),[{id:9090,login:'friend'}]);
 assert.equal(classifyCommitIdentity(c).kind,'REVIEW_REQUIRED');
 const verified=new Map([['friend',{id:9090,login:'friend',type:'User'}]]);
 assert.equal(classifyCommitIdentity(c,verified).kind,'COAUTHOR_VERIFIED_ACCOUNT');
 const wrong=new Map([['friend',{id:9191,login:'friend',type:'User'}]]);
 assert.equal(classifyCommitIdentity(c,wrong).kind,'REVIEW_REQUIRED');
 const out=deriveMixedProvenance({results:results('b4-m4l',[c]),
  archive:archive([event('b4-m4l',SHA)]),verifiedUsers:verified,previous:initial});
 assert.equal(out.records[0].project_slug,'b4-m4l');
 assert.equal(out.records[0].proof_type,'COAUTHOR_VERIFIED_ACCOUNT');
});
test('never infer a coauthor from unlinked email or unknown GitHub actor',()=>{
 const c=commit();
 c.commit.message='work\nCo-authored-by: Friend <private@corp.test>';
 assert.equal(classifyCommitIdentity(c).kind,'REVIEW_REQUIRED');
 const noid=commit(SHA,null);
 assert.equal(classifyCommitIdentity(noid).kind,'OWNER_GITHUB_ID'); // verified committer
 noid.committer=null;
 assert.equal(classifyCommitIdentity(noid).kind,'REVIEW_REQUIRED');
});
test('private history remains idempotent, never rewrites proven records',()=>{
 const proof=deriveMixedProvenance({results:results('index-html',[commit(SHA,OTHER)]),
  archive:archive([event('index-html',SHA)]),previous:initial});
 const again=deriveMixedProvenance({results:results('index-html',[commit(SHA,OTHER)]),
  archive:archive([event('index-html',SHA)]),previous:proof});
 assert.deepEqual(proof,again);
 const history=deriveMixedProvenance({results:results('index-html',[]),
  archive:archive([event('index-html',SHA)]),previous:proof});
 assert.deepEqual(history.records,proof.records);
 const tampered=structuredClone(proof);
 tampered.records[0].source_event_sha256='0'.repeat(64);
 assert.throws(()=>deriveMixedProvenance({results:results('index-html',[]),
  archive:archive([event('index-html',SHA)]),previous:tampered}),/drift/);
});
test('incomplete canonical source, other repo and duplicate source block',()=>{
 assert.throws(()=>deriveMixedProvenance({
  results:results('index-html',[commit(SHA,OTHER)]),
  archive:archive([]),previous:initial}),/absent/);
 assert.throws(()=>deriveMixedProvenance({
  results:results('index-html',[]),archive:archive([event('index-html',SHA),event('index-html',SHA)]),
  previous:initial}),/Duplicate/);
 assert.throws(()=>deriveMixedProvenance({
  results:[...results('index-html',[]),{name:'fake',main_commits:[]}],
  archive:archive([]),previous:initial}),/Invalid/);
});

test('external PR creator in DES receives source-bound stripe even with owner-authored merge',()=>{
 const r=results('Digital-EcoSystem',[]);
 const merged={number:99,merged_at:'2026-11-22T12:00:00Z',
  user:OTHER,merge_commit_sha:D};
 r.find(x=>x.name==='Digital-EcoSystem').merged_prs=[merged];
 const doc=deriveMixedProvenance({results:r,archive:archive([{
  metric:'des.merged_prs',source:'github:Digital-EcoSystem',id:'99',
  occurred_at:'2026-11-22',time_quality:'DIRECT_VERIFIED'}]),
  desPrFiles:{99:['PROJECTS/bridge/CHANGELOG.md','README.md']},previous:initial});
 assert.equal(doc.records.length,1);
 assert.equal(doc.records[0].project_slug,'bridge');
 assert.equal(doc.records[0].proof_type,'EXTERNAL_PR_AUTHOR');
 assert.equal(doc.records[0].event_key,'des.merged_prs|github:Digital-EcoSystem|99');
});
test('public-project external PR creator is accepted only with an actual archived main merge',()=>{
 const r=results('index-html',[]);
 r.find(x=>x.name==='index-html').merged_prs=[{number:21,
  merged_at:'2026-11-22T10:00:00Z',user:OTHER,merge_commit_sha:D}];
 const positive=deriveMixedProvenance({results:r,
  archive:archive([event('index-html',D)]),previous:initial});
 assert.equal(positive.records.length,1);
 assert.equal(positive.records[0].proof_type,'EXTERNAL_PR_AUTHOR');
 assert.equal(positive.records[0].project_slug,'index-html');
 const absent=deriveMixedProvenance({results:r,archive:archive([]),previous:initial});
 assert.equal(absent.records.length,0);
 assert.equal(absent.review_required_count,1);
});

test('external human author remains visible when technical committer is bot',()=>{
 const c=commit(SHA,OTHER);
 c.committer={id:8,login:'github-actions[bot]',type:'Bot'};
 const out=deriveMixedProvenance({results:results('b4-m4l',[c]),
  archive:archive([event('b4-m4l',SHA)]),previous:initial});
 assert.equal(out.records.length,1);
 assert.equal(out.records[0].actor_id,OTHER.id);
 assert.equal(out.records[0].project_slug,'b4-m4l');
});

test('two external people on same public merge produce a single qualitative stripe',()=>{
 const repo='index-html',r=results(repo,[commit(D,OTHER)]);
 r.find(x=>x.name===repo).merged_prs=[{
  number:27,merged_at:'2026-11-22T12:00:00Z',
  user:{id:9009,login:'second-person',type:'User'},merge_commit_sha:D
 }];
 const data=deriveMixedProvenance({
  results:r,archive:archive([event(repo,D)]),previous:initial
 });
 assert.equal(data.records.length,1);
 assert.equal(data.records[0].actor_id,OTHER.id);
 assert.equal(data.records[0].project_slug,'index-html');
});
