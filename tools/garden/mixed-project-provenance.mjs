// PRIVATE, source-bound and deterministic collaboration provenance.
// Reuse the complete GitHub main-commit lists already fetched by the collector.
// Does not modify OWNER/OWNER_DELEGATED attribution, publish identities or
// invent project names; only genuine nonowner GitHub User IDs are trusted.
import {sourceFingerprint} from './provenance-fingerprint.mjs';

export const MIXED_POLICY='STUDY37_EXTERNAL_GITHUB_PROVENANCE_V1';
export const OWNER_ID=310602177;
export const MIXED_AUTOMATIC_PATH='PREVIEWS/spathiphyllum-garden/integration/mixed-auto-provenance.json';
export const PROJECT_REPOS=new Map([
 ['b4-m4l','b4-m4l'],['index-html','index-html'],
 ['beerbelgio.github.io','hub-sonodgtl']
]);
export const PINNED_PROJECTS=new Set([
 'b4-m4l','benchmark-performance-tools','bridge','consequence-of-time',
 'email-signatures','hub-sonodgtl','index-html','window-recorder'
]);
const HEX=/^[0-9a-f]{40}$/;
const bot=u=>u?.type==='Bot'||/\[bot\]$/.test(u?.login||'');
const realUser=u=>u&&u.type==='User'&&Number.isSafeInteger(u.id)&&u.id>0;
const META=/^\s*Co-authored-by\s*:\s*[^<\n]+\s+<([^>\n]+)>\s*$/gim;
const NOREPLY=/^([0-9]+)\+([A-Za-z0-9-]+)@users\.noreply\.github\.com$/i;
function sourceKey(source,sha){
 return 'github.human_commits|github:'+source+'|'+sha;
}
export function declaredCoauthors(message){
 if(typeof message!=='string')return [];
 const matches=[...message.matchAll(META)].map(m=>{
  const v=NOREPLY.exec(m[1].trim());
  return v?{id:Number(v[1]),login:v[2]}:{id:null,login:null};
 });
 return matches;
}
export function classifyCommitIdentity(commit,verifiedUsers=new Map()){
 if(!HEX.test(commit?.sha||'')||typeof commit?.commit?.message!=='string')
  return {kind:'REVIEW_REQUIRED',reason:'INVALID_COMMIT'};
 const users=[commit.author,commit.committer].filter(u=>u&&
   !bot(u)&&u.login!=='web-flow');
 const external=users.filter(u=>realUser(u)&&u.id!==OWNER_ID);
 const unknown=users.some(u=>!realUser(u));
 if(external.length)
  return {kind:'EXTERNAL_GITHUB_ACCOUNT',actor_id:external[0].id};
 const coauthors=declaredCoauthors(commit.commit.message);
 for(const c of coauthors){
  // The account is verified by a fresh authenticated /users/{login} read.
  // The trailer alone is NOT sufficient, even with a noreply ID claim.
  const verified=c.login?verifiedUsers.get(c.login.toLowerCase()):null;
  if(c.id&&c.id!==OWNER_ID&&realUser(verified)&&
     verified.id===c.id&&verified.login.toLowerCase()===c.login.toLowerCase())
   return {kind:'COAUTHOR_VERIFIED_ACCOUNT',actor_id:c.id};
 }
 if(unknown||coauthors.some(c=>c.id!==OWNER_ID))
  return {kind:'REVIEW_REQUIRED',reason:'UNRESOLVED_ACTOR'};
 if(!users.some(u=>realUser(u)&&u.id===OWNER_ID))
  return {kind:'REVIEW_REQUIRED',reason:'OWNER_NOT_VERIFIED'};
 return {kind:'OWNER_GITHUB_ID',actor_id:OWNER_ID};
}
export function desProjectsFromPaths(paths){
 if(!Array.isArray(paths)||paths.length>300||
    !paths.every(x=>typeof x==='string'&&x.length<1024))
  return null;
 const projects=new Set();
 for(const f of paths){
  const m=/^PROJECTS\/([a-z0-9-]+)\//.exec(f);
  if(m&&PINNED_PROJECTS.has(m[1]))projects.add(m[1]);
 }
 return [...projects].sort();
}
const base=()=>({
 schema_version:'0.1.0',policy:MIXED_POLICY,visibility:'PRIVATE',
 public_export_allowed:false,records:[],review_required_count:0
});
export function deriveMixedProvenance({results,archive,desCommitPaths={},desPrFiles={},verifiedUsers=new Map(),
 previous=base()}={}){
 if(!Array.isArray(results)||results.length!==4||
   new Set(results.map(r=>r?.name)).size!==4||
   !['beerbelgio.github.io','index-html','b4-m4l','Digital-EcoSystem']
     .every(n=>results.some(r=>r.name===n&&Array.isArray(r.main_commits)))||
   archive?.schema_version!=='0.1.0'||archive?.visibility!=='PRIVATE'||
   !Array.isArray(archive.events)||previous?.policy!==MIXED_POLICY||
   previous.visibility!=='PRIVATE'||previous.public_export_allowed!==false||
   !Array.isArray(previous.records))
  throw Error('MIXED_SOURCE_BLOCKED: Invalid canonical repo source or provenance');
 const byEvent=new Map();
 for(const e of archive.events){
  if(!e||typeof e.metric!=='string'||typeof e.source!=='string'||
    typeof e.id!=='string')throw Error('MIXED_SOURCE_BLOCKED: Invalid source');
  const key=e.metric+'|'+e.source+'|'+e.id;
  if(byEvent.has(key))throw Error('MIXED_SOURCE_BLOCKED: Duplicate canonical source');
  byEvent.set(key,e);
 }
 const retained=new Map();
 for(const v of previous.records){
  if(!v||!PINNED_PROJECTS.has(v.project_slug)||!HEX.test(v.commit_sha)||
    typeof v.event_key!=='string'||!byEvent.has(v.event_key)||
    v.source_event_sha256!==sourceFingerprint(byEvent.get(v.event_key))||
    !['EXTERNAL_GITHUB_ACCOUNT','COAUTHOR_VERIFIED_ACCOUNT','EXTERNAL_PR_AUTHOR'].includes(v.proof_type)||
    !Number.isSafeInteger(v.actor_id)||v.actor_id===OWNER_ID||v.actor_id<=0)
   throw Error('MIXED_SOURCE_BLOCKED: Historical provenance drift');
  const id=v.project_slug+'|'+v.event_key;
  if(retained.has(id))throw Error('MIXED_SOURCE_BLOCKED: Duplicate record');
  retained.set(id,v);
 }
 let review=0;
 for(const repo of results){
  for(const commit of repo.main_commits){
   if(bot(commit.author)&&bot(commit.committer))continue; // exclude bot-only, never hide a human co-author
   const actor=classifyCommitIdentity(commit,verifiedUsers);
   if(actor.kind==='OWNER_GITHUB_ID')continue;
   if(actor.kind==='REVIEW_REQUIRED'){review++;continue}
   const key=sourceKey(repo.name,commit.sha),event=byEvent.get(key);
   if(!event)throw Error('MIXED_SOURCE_BLOCKED: Verified external commit absent in canonical archive');
   const projects=PROJECT_REPOS.has(repo.name)?[PROJECT_REPOS.get(repo.name)]:
     desProjectsFromPaths(desCommitPaths[commit.sha]);
   if(!projects||!projects.length){review++;continue}
   for(const project_slug of projects){
    const record={project_slug,event_key:key,commit_sha:commit.sha,
      source_event_sha256:sourceFingerprint(event),
      proof_type:actor.kind,actor_id:actor.actor_id};
    retained.set(project_slug+'|'+key,record);
   }
  }
  // A PR opened by another verified GitHub User is also externally
  // contributed, even if the eventual merge/squash commit lists the owner as
  // author. The PR's canonical source identity must exist in the archive.
  for(const pr of repo.merged_prs||[]){
   if(!pr?.merged_at||bot(pr.user)||!realUser(pr.user)||
      pr.user.id===OWNER_ID)continue;
   if(!HEX.test(pr.merge_commit_sha||'')){review++;continue}
   const key=repo.name==='Digital-EcoSystem'
      ?'des.merged_prs|github:Digital-EcoSystem|'+pr.number
      :sourceKey(repo.name,pr.merge_commit_sha);
   const event=byEvent.get(key);
   if(!event){review++;continue}
   const projects=PROJECT_REPOS.has(repo.name)?[PROJECT_REPOS.get(repo.name)]:
     desProjectsFromPaths(desPrFiles[pr.number]);
   if(!projects||!projects.length){review++;continue}
   for(const project_slug of projects){
    const record={project_slug,event_key:key,commit_sha:pr.merge_commit_sha,
      source_event_sha256:sourceFingerprint(event),
      proof_type:'EXTERNAL_PR_AUTHOR',actor_id:pr.user.id};
    const index=project_slug+'|'+key;
    // A PR creator and a branch commit author can be two *different* outside
    // humans on the same canonical merged commit. The flower is qualitative:
    // retain the already-proven event once, never reject valid collaboration
    // or count people from event-key multiplicity.
    if(!retained.has(index))retained.set(index,record);
   }
  }
 }
 return {...base(),
  records:[...retained.values()].sort((a,b)=>
   (a.project_slug+'|'+a.event_key).localeCompare(b.project_slug+'|'+b.event_key)),
  review_required_count:review};
}
