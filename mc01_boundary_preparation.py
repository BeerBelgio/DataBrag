"""Read-only authentic boundary preparation. No COMMITS grant or shadow.
Private seal and historical partitions remain outside GitHub; this worker
returns only native marker proofs and minimized observations from public repos.
"""
import base64, hashlib, json, os, re, subprocess, tempfile
from pathlib import Path
from mc01_candidate import DES, OWNER, checked, digest, group, oid, pin, require, utc, encode
from mc01_adapters import LOCATORS, acquire_graph, acquire_des_pr, reaches
from mc01_crossrepo import ReadAPI, acquire_crossrepo_pr
from mc01_commits_dynamic import DynamicRest, BoundAdapter, Receipts, providers, receipt_matches, marker_path, x2_trust
from mc01_prospective import transition_from_checkpoint
from recovery_git import GitFiles, github_workspace
from recovery_intake import load_catalog, load_seed
from recovery_operational import authority, prepare, read_state, ALLOWED, DES_REGISTRY_CANDIDATE, PAGES_WORKFLOWS
from recovery_standing import grant, now, GitHubSignatures
from recovery_workflow import GitHubProofs, registry
from transport import Rest
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT

# Independently approved pins and public source marker metadata only.
# No seal document, approval document, private archive or historical groups.
SP='cd78d61368dfa8949aa08cd928ede544f76ea2a7c5ead40f49b861dbe98556dd'
AP='83dc56221f06e722bc139f0f4ec13677d890f77de9a18ce05be218d5badb1938'
TP='c3759a6ae0af2a1ec52c0444d5ad216fcc23313e953fa73fc43a53865d2d108b'
APPROVED='2026-12-13T09:04:21Z'; EXPIRES='2026-12-20T09:04:21Z'
CHALLENGE='3188437b3688da7e1bf4131b8f0dd7706e900050f88fbe120a3ebf956600f44c'
AUTH='32dfee86cd2789d96e322e16cb12131da0feea3de8084fc4dda018f6425fa3ba'
STANDING='9673f7993d91a33312549394e0a1ddd69ae6a6c428b7b0cf45ea699e7f47df1c'
STORAGE='28e7134d474c781ca72507e53bfeb85a7d88ee88'
OUTPUT='62b485f3cf94c0fa3e98e286a2ff103a565e27bd'
INPUT_PAYLOAD='aa15160908efc0147fefcee023c0f427e9b5c39ffe240fe1eb01c1e3d3dd7b4b'
INTAKE_JOB=151016385786
SOURCES={
 DES:(25,'51ad223f2deb75cbf04a8c9748689980a380d621','512c700a47e9c3d6064e803929f44b670f50b6a9','d12445ce32667287a1808c1ff6598613fa6bceb5','f1abb0344c7809120a4ab8ef992e6e634c83506a',49093557743,151015292292),
 '1427040556':(12,'19a128f98a9beef99e4c721a3093210ae9edca73','73c0109d6b5cb4ed3021c10316aa1a4488e3ca38','40beec989d7a1e94fc4720fab90c4328a8008b60','b3266b8b1173c528f9c8f90afaca492fd7249ef5',49091521267,151008908472),
 '1366402920':(3,'4019b999df690a80b7dfc6ebbe997742be1761d3','5f3d492a19c9a26180b14d79497856f71c82a9ea','ffa2ea76ec217c40ff373f3ea1b003541d63bd64','de22dad96a7e9e1a3fb7704a819880591c33a93e',49091499278,151008835783),
 '1383674086':(28,'d8adf69ee72b62a3479b7fa8860e3381de1cfa4a','8ede748a233582ebd4328d0f14b6e761feeb3110','3e0966d5dea74a02c929602171466028e2012f4a','c6a932e89cd6f6cfea5a4d4f0799a8fcabd8c449',49091488822,151008802655)
}
def emit(label,obj):
    print(label+' '+json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True),flush=True)

def original_configuration(at):
    # Read exact completed Intake job, not arbitrary job or mutable variable.
    # No raw log, base64 or token printed. The approved canonical pins bind bytes.
    from threading import Timer
    with subprocess.Popen(['gh','api','--allow-escape-sequences','repos/BeerBelgio/DataBrag/actions/jobs/'+str(INTAKE_JOB)+'/logs'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        timer=Timer(30,p.kill);timer.start()
        try:
            raw=p.stdout.read(1024*1024+1)
            require(len(raw)<=1024*1024 and p.wait()==0,'original intake log unavailable')
        finally:timer.cancel()
    def one(name,expected):
        rows=[m.group(1) for line in raw.splitlines() if (m:=re.search(rb'\bRECOVERY_'+name.encode()+rb'_B64:\s*([A-Za-z0-9+/=]+)\s*$',line))]
        require(len(rows)==1,'configuration log ambiguity')
        b=base64.b64decode(rows[0],validate=True)
        require(hashlib.sha256(b).hexdigest()==expected,'original configuration pin')
        return b
    a=authority(one('AUTHORITY',AUTH),AUTH);s=grant(one('STANDING',STANDING),STANDING,AUTH,at)
    require(s['sources']=={DES:['merge']} and not s['keys'],'MERGES-only original Standing 03')
    return a,(s,STANDING)

def local_git(root,cwd,*args,data=None):
    # This writer can target ONLY local paths under a new temporary directory.
    require(Path(cwd).resolve().is_relative_to(root),'local work path')
    if args[0] in ('push','fetch'):
        target=args[-2] if args[0]=='push' else args[-2]
        require(Path(target).is_absolute() and Path(target).resolve().is_relative_to(root),'local ref target')
    env=dict(PATH='/usr/bin:/bin',HOME=str(root),GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_ALLOW_PROTOCOL='file',GIT_AUTHOR_NAME='Boundary preparation',GIT_AUTHOR_EMAIL='recovery@example.invalid',GIT_COMMITTER_NAME='Boundary preparation',GIT_COMMITTER_EMAIL='recovery@example.invalid')
    p=subprocess.run(['/usr/bin/git','-C',str(cwd),'-c','core.hooksPath=/dev/null',*args],env=env,input=data,capture_output=True,timeout=60)
    require(p.returncode==0,'isolated local Git operation failed')
    return p.stdout

def native_marker(rest,r,at,capture):
    # Exact same native acquisition path and envelope as Activation
    # verify_marker after its private seal/scope check. The private check and
    # assembly are independently performed in Echo custody; this is not grant.
    number,base,head,merge,tree,run,job=SOURCES[r];ad=BoundAdapter(rest,r)
    require(ad.head()==merge,'exact current frontier')
    m=ad.get(ad.base+'/commits/'+merge).body
    require(m['sha']==merge and [x['sha'] for x in m['parents']]==[base,head] and m['commit']['tree']['sha']==tree,'frontier wrapper')
    g=acquire_graph(ad,base,expected_tip=merge)
    require(g.rows[merge]==[base,head],'frontier graph')
    p=ad.lookup(g,merge);require(p['number']==number,'native PR association')
    v=rest.trust['sources'][r]
    e=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=v['policy'],verifier=v['verifier'],authority=AP,boundary=pin(['MARKER_ONLY_NO_CREDIT',SP,r,merge]),start=APPROVED,expires=EXPIRES)
    pp=providers(rest,{r:(e,pin(e))},capture)[r]
    with rest.binding(r,number,base,head,merge):
        api=ReadAPI(ad);path=marker_path(r);directory,name=path.rsplit('/',1)
        old=api.tree_entries(base,directory);new=api.tree_entries(head,directory)
        require(name not in old and name in new and new[name]['type']=='blob' and new[name]['mode']=='100644','fresh marker')
        expected=encode(dict(schema='mc01-commits-frontier-marker/1',repository=r,scope='TRANSITION_ONLY_NO_CREDIT',seal_sha256=SP,challenge=CHALLENGE))
        raw=rest.bytes_at(LOCATORS[r],head,path)
        require(raw==expected and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==new[name]['sha'],'marker bytes')
        h=ad.get(ad.base+'/commits/'+head).body;require(h['commit']['tree']['sha']==tree,'head tree')
        route=acquire_des_pr if r==DES else acquire_crossrepo_pr
        _,origin=route(ad,g,number,pp,e,pin(e),at)
    proof=origin['proof'];require(utc(APPROVED)<utc(proof['receipt_at'])<utc(proof['merged_at'])<=utc(at),'postseal chronology')
    key=receipt_matches(origin,capture.rows);receipt=capture.rows[key]
    require(receipt['job']==job and json.loads(receipt['raw'])['run_id']==run and ad.head()==merge,'exact DES delivery')
    result=dict(repository=r,merge=merge,base=base,head=head,marker_blob=new[name]['sha'],marker_sha256=hashlib.sha256(raw).hexdigest(),
                approval=AP,seal=SP,graph_sha256=pin(g.doc),transition=sorted(group(r,'commit',sha) for sha in g.rows),origin=origin,receipt=receipt)
    return result,g.doc

def main():
    e=os.environ;require(e['GITHUB_REPOSITORY_ID']=='1471968926' and e['GITHUB_REF']=='refs/heads/echo/mc01-commits-boundary-preparation' and e['GITHUB_RUN_ATTEMPT']=='1','read-only workflow context')
    at=now();require(utc(APPROVED)<=utc(at)<utc(EXPIRES),'scope time')
    a,standing=original_configuration(at);trust=checked(x2_trust(),TP)
    token=e['GH_TOKEN'];c=RecoveryCodec()
    # Read source refs and last-good production checkpoint; no remote save.
    with github_workspace('BeerBelgio/DataBrag',token) as (work,url,git):
        reader=GitFiles(work,url,git,'refs/heads/storage',(STATE,SNAPSHOT))
        out=GitFiles(work,url,git,'refs/heads/snapshot-output',(SNAPSHOT,))
        tip,files=reader.current();output,public=out.current()
        require(tip==STORAGE and output==OUTPUT and public[SNAPSHOT]==files[SNAPSHOT],'LIVE moved before preparation')
        prior=read_state(files);doc=c.validate(files[SNAPSHOT],prior['snapshot'])
        require(pin(prior)==INPUT_PAYLOAD and prior['authority']==AUTH and prior['standing']==STANDING and prior['public_head']==OUTPUT and not prior['credits']['COMMITS'] and doc['metrics']['MERGES']['value']==130,'checkpoint identity')
        seed=load_seed(work,url,git)
        directory=Path(e['RECOVERY_DES_DIRECTORY']).resolve()
        head,catalog=load_catalog(directory,a['des_head'],git,token)
        require(head==SOURCES[DES][3],'exact catalogue frontier')
        sources,activation,probe=registry(git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json'))
        require({rid:(x['locator'],tuple(x['kinds']),x['pages']) for rid,x in sources.items()}=={rid:(locator,ALLOWED[rid],PAGES_WORKFLOWS.get(rid)) for rid,(locator,_) in DES_REGISTRY_CANDIDATE.items()},'legacy registry')
        def blob(ref,path):
            from memory import Blocked
            try:return git(directory,'show',ref+':'+path)
            except Blocked:return None
        workflow=GitHubProofs(sources,activation,probe,blob,pin=a['des_head'])
        legacy=Rest(list(LOCATORS.values()),budget=180,api_version='2022-11-28',live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
        sig=GitHubSignatures(token)
        prepared=prepare(files,seed,a,AUTH,legacy,None,catalog,at,standing=standing,signatures=sig,workflow=workflow)
        core=read_state(prepared);snapshot=c.validate(prepared[SNAPSHOT],core['snapshot'])
        require(all(core.get(k)==prior.get(k) for k in ('authority','standing','cutover','merge_boundary')) and core['credits']==prior['credits'],'legacy authority/credits changed')
        require(snapshot['metrics']['COMMITS']['mode']=='BASELINE_ONLY' and snapshot['metrics']['COMMITS']['value']==1370 and all(snapshot['metrics'][n]['value']==doc['metrics'][n]['value'] for n in doc['metrics']),'boundary preparation cannot count')
        require(all(core['scopes'][r]['commit']['head']==v[3] for r,v in SOURCES.items()),'actual prepare did not reach all markers')
        # Real local GitFiles CAS, not an injected/synthetic prepare.
        with tempfile.TemporaryDirectory(prefix='mc01-boundary-') as tmp:
            root=Path(tmp).resolve();store=root/'store';local=root/'work'
            store.mkdir();local.mkdir()
            g=lambda cwd,*args,data=None:local_git(root,cwd,*args,data=data)
            g(store,'init','--bare','--template=');g(local,'init','--bare','--template=')
            s=GitFiles(local,str(store),g,'refs/heads/mc01-isolated',(STATE,SNAPSHOT))
            initial=s.save(None,files);prepared_head=s.save(initial,prepared)
            require(s.read(prepared_head)==prepared and s.head()==prepared_head,'actual isolated CAS readback')
            rows=transition_from_checkpoint(core)
            commits={r:sorted({v['group'] for v in rows.values() if v['repository']==r and v['kind']=='commit'}) for r in SOURCES}
            emit('MC01_BOUNDARY_PREPARED',dict(scope='LOCAL_ONLY_NO_CREDIT',at=at,storage=tip,output=output,input_payload=INPUT_PAYLOAD,checkpoint_sha256=hashlib.sha256(prepared[STATE]).hexdigest(),snapshot_sha256=core['snapshot'],local_head=prepared_head,legacy={k:core[k] for k in ('authority','standing','cutover','merge_boundary')},heads={r:core['scopes'][r]['commit']['head'] for r in SOURCES},observed_commit_groups=commits,metrics={n:[x['value'],x['mode']] for n,x in snapshot['metrics'].items()},legacy_requests=legacy.requests,signature_requests=sig.requests,production_credits=0))
        # Preparation-specific bounded independent sessions per source,
        # not a change to the accepted per-cycle 320 budget.
        # Hard total <= 480, per source <= 120, 4 marker originals.
        total=0;reads=0
        for r in sorted(SOURCES):
            rest=DynamicRest(trust,TP,budget=120,api_version='2022-11-28',live=True,token=lambda:token)
            capture=Receipts()
            proof,graph=native_marker(rest,r,at,capture)
            total+=rest.requests;reads+=capture.calls
            emit('MC01_BOUNDARY_NATIVE',dict(proof=proof,graph=graph,requests=rest.requests,original_log_reads=capture.calls))
        require(total<=480 and reads==4 and reader.head()==tip and out.head()==output,'preparation drift or budget')
        # Exact source readback at end of independent sessions.
        for r in sorted(SOURCES):
            rr=DynamicRest(trust,TP,budget=1,api_version='2022-11-28',live=True,token=lambda:token)
            require(BoundAdapter(rr,r).head()==SOURCES[r][3],'frontier moved before receipt')
        emit('MC01_BOUNDARY_RESULT',dict(status='PASS',scope='AUTHENTIC_PREPARATION_NO_CREDIT',native_sources=4,legacy_requests=legacy.requests,native_requests=total,final_head_requests=4,original_log_reads=reads,storage=tip,output=output,production_credits=0,shadow='NOT_RUN',grant='NOT_APPROVED',private_assembly='REQUIRED'))

if __name__=='__main__':main()
