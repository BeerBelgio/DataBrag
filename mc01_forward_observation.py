"""Read-only public forward observation, never load the private shadow.
Reconstruct prior public observation from its exact retained wire.
Fresh actual prepare and replay; capture DES workflow proof inputs only.
"""
import mc01_increment_observation as prev
from mc01_increment_observation import *
from transport import Wire
from recovery_workflow import preserved_receipt
from copy import deepcopy
NEW='88a57ba8acd928aac458d0883a933fad0429cc02'
DELIVERY='85c15b187ab7b2cd807ae511fba8977c19be9f752fc201f47f41c94a42ffe784'
HEADS=dict(prev.HEADS,**{DES:NEW})
LIVE=dict(prev.LIVE,**{'Digital-EcoSystem/main':NEW,'DataBrag/storage':'c3a369896f2e34e1080e338f915b552d1dc76da1','DataBrag/snapshot-output':'8dbb92c0728daa0ec1881cdd1cfafea928df609d','DiGEST/recovery-shadow':'b173d69dbd1b444763c0e4f81d4d4c0375f74ffc','BeerBelgio/main':'19203a05779e24429fdab074a5f709eafe27874e'})
def exact_refs():
    def get(repo,ref):
        return json.loads(subprocess.check_output(['gh','api','--method','GET','repos/BeerBelgio/'+repo+'/git/ref/heads/'+ref],timeout=30,stderr=subprocess.DEVNULL))['object']['sha']
    for k,v in LIVE.items():
        repo,ref=k.split('/',1);require(get(repo,ref)==v,'LIVE drift '+k)
    for r,h in HEADS.items():require(get(LOCATORS[r].split('/')[1],'main')==h,'source drift '+r)
def download(run,name,d):
    d.mkdir();subprocess.run(['gh','run','download',str(run),'--repo','BeerBelgio/DataBrag','--name',name,'--dir',str(d)],check=True,timeout=60,stdout=subprocess.DEVNULL)
def no(*args,**kw):raise ValueError('unexpected non-recorded evidence')
def main():
    e=os.environ;require(e['GITHUB_REPOSITORY_ID']=='1471968926' and e['GITHUB_REF']=='refs/heads/echo/mc01-commits-forward-observation' and e['GITHUB_RUN_ATTEMPT']=='1','read-only context')
    token=e['GH_TOKEN'];c=RecoveryCodec();at=now();require(utc(START)<=utc(at)<utc(END),'window')
    a,standing=original_configuration(at)
    target=Path(e['RUNNER_TEMP'])/'forward-observation';target.mkdir(mode=0o700)
    exact_refs()
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);z=root/'zero';inc=root/'increment'
        download(49099456077,'mc01-zero-observation-minimized',z)
        download(49110518795,'mc01-increment-observation',inc)
        previous={n:(z/'prepared'/n).read_bytes() for n in (STATE,SNAPSHOT)}
        require(hashlib.sha256(previous[STATE]).hexdigest()=='5ee73217e7d1152d716d7a883cae0c897650f2c611fbba6e949124b01f46976f' and hashlib.sha256(previous[SNAPSHOT]).hexdigest()=='51b594ae410475363e0114cf8901ce2b294d6a77481074ca50f388b2395f1e12','zero public observation')
        ob=(inc/'OBSERVATION.json').read_bytes();require(hashlib.sha256(ob).hexdigest()=='f4cd8a6a57d984b39cb22dcd743595ff356bba27c1321ccd65d352775425796e','original observation')
        d=json.loads(ob);p=d['phases'][0];wire=(inc/'increment-wire.json').read_bytes();require(hashlib.sha256(wire).hexdigest()==p['wire_sha256'],'prior wire')
        seed=(inc/'seed.json').read_bytes();rawcat=(inc/'catalogue.json').read_bytes();rawreg=(inc/'registry.json').read_bytes()
        require(all(hashlib.sha256(b).hexdigest()==d[k+'_sha256'] for k,b in [('seed',seed),('catalogue',rawcat),('registry',rawreg)]),'prior public inputs')
        rows=json.loads(wire);idx=0
        def exchange(t,h):
            nonlocal idx
            require(idx<len(rows) and rows[idx]['target']==t,'prior wire sequence')
            r=rows[idx];idx+=1;return Wire(r['status'],r['headers'],base64.b64decode(r['body'],validate=True))
        tr=Rest(list(LOCATORS.values()),budget=180,api_version='2022-11-28',exchange=exchange,max_bytes=8*1024*1024,min_remaining=100)
        sr,ac,pr=registry(rawreg)
        st=(grant(encode(standing[0]),STANDING,AUTH,p['at']),STANDING)
        previous=prepare(previous,seed,a,AUTH,tr,None,json.loads(rawcat),p['at'],standing=st,signatures=no,workflow=GitHubProofs(sr,ac,pr,no,pin=a['des_head'],read_receipt=no))
        old=c.read(previous);require(idx==len(rows)==p['legacy_requests'] and pin(old['scopes'])==p['observed_scopes'],'prior public reproduction')
    # Read exact new public catalogue and original source proof blobs.
    with github_workspace('BeerBelgio/DataBrag',token) as (work,url,git):
        directory=Path(e['RECOVERY_DES_DIRECTORY']).resolve()
        head,catalog=load_catalog(directory,a['des_head'],git,token);require(head==NEW,'catalogue head')
        rawreg=git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json');sr,ac,pr=registry(rawreg)
        require({rid:(x['locator'],tuple(x['kinds']),x['pages']) for rid,x in sr.items()}=={rid:(locator,ALLOWED[rid],PAGES_WORKFLOWS.get(rid)) for rid,(locator,_) in DES_REGISTRY_CANDIDATE.items()},'registry')
        require(load_seed(work,url,git)==seed,'seed')
        reader=GitFiles(work,url,git,'refs/heads/storage',(STATE,SNAPSHOT));out=GitFiles(work,url,git,'refs/heads/snapshot-output',(SNAPSHOT,))
        sh,lf=reader.current();oh,of=out.current();require(sh==LIVE['DataBrag/storage'] and oh==LIVE['DataBrag/snapshot-output'] and lf[SNAPSHOT]==of[SNAPSHOT],'LIVE exact state')
        lc=c.read(lf);ld=c.validate(lf[SNAPSHOT],lc['snapshot']);require(pin(lc)=='4263fe9e56847163f0158bd084c89967b901b3c755a70ace52b61eb1b38b8eb0' and lc['public_head']==oh and ld['metrics']['MERGES']['value']==131 and ld['metrics']['COMMITS']['value']==1370,'LIVE oracle')
        for k,b in [('seed',seed),('catalogue',encode(catalog)),('registry',rawreg),('live-snapshot',of[SNAPSHOT]),('live-checkpoint',lf[STATE])]:
            (target/(k+'.json')).write_bytes(b)
        phases=[]
        for phase in ('forward','replay'):
            at=now();require(utc(START)<=utc(at)<utc(END),'window')
            before=c.read(previous);blobs=[];receipts=[]
            def blob(ref,path):
                from memory import Blocked
                try:b=git(directory,'show',ref+':'+path)
                except Blocked:b=None
                blobs.append(dict(ref=ref,path=path,body=None if b is None else base64.b64encode(b).decode('ascii')));return b
            def receipt(adapter,job,label='AG03_PREMERGE_RECEIPT'):
                require(adapter.repo==DES and label=='AG03_PREMERGE_RECEIPT','DES original receipts only')
                raw=preserved_receipt(adapter,job,label);receipts.append(dict(repository=adapter.repo,job=job,label=label,raw=raw));return raw
            wf=GitHubProofs(sr,ac,pr,blob,pin=a['des_head'],read_receipt=receipt)
            tr=RecordedRest(list(LOCATORS.values()),budget=180,api_version='2022-11-28',live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
            sig=GitHubSignatures(token)
            prepared=prepare(previous,seed,a,AUTH,tr,None,catalog,at,standing=standing,signatures=sig,workflow=wf)
            nc=c.read(prepared);pd=c.validate(prepared[SNAPSHOT],nc['snapshot'])
            require(sig.requests==0 and {r:v['commit']['head'] for r,v in nc['scopes'].items()}==HEADS,'exact forward observation')
            require(nc['credits']['MERGES']==lc['credits']['MERGES'] and pd['metrics']==ld['metrics'],'actual LIVE credit oracle')
            require(all(nc[k]==before[k] for k in ('authority','standing','cutover','merge_boundary')) and all(nc['credits'][n]==before['credits'][n] for n in nc['credits'] if n!='MERGES'),'preservation')
            require(phase=='forward' and len(nc['credits']['MERGES'])==len(before['credits']['MERGES'])+1 or phase=='replay' and prepared==previous,'forward/replay distinction')
            if phase=='forward':
                require(any(r['job']==151106915959 and r['raw'] and json.loads(r['raw'])['pull_request']==26 for r in receipts),'original #26 AG03')
            else:require(not receipts and not blobs,'replay no original reads')
            exact_refs()
            payload=dict(wire=tr.observations,blobs=blobs,receipts=receipts);raw=encode(payload);(target/(phase+'-evidence.json')).write_bytes(raw)
            row=dict(phase=phase,at=at,legacy_requests=tr.requests,signature_requests=sig.requests,commits_native_requests=0,index_original_log_reads=0,des_original_log_reads=len(receipts),blob_reads=len(blobs),evidence_sha256=hashlib.sha256(raw).hexdigest(),observed_scopes=pin(nc['scopes']),merges_credit_pin=pin(nc['credits']['MERGES']),workflow_evidence_pin=pin(nc['workflow_evidence']),metrics=pd['metrics'])
            phases.append(row);previous=prepared;emit('MC01_FORWARD_PHASE',row)
        report=dict(schema='mc01-forward-observation/1',scope='AUTHENTIC_OBSERVATION_ONLY',delivery=DELIVERY,boundary=BOUNDARY,heads=HEADS,live=LIVE,phases=phases,production_credits=0,projection='NOT_RUN',files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.iterdir()) if p.is_file()})
        (target/'OBSERVATION.json').write_bytes(encode(report));emit('MC01_FORWARD_RESULT',dict(status='PASS',receipt_sha256=pin(report),production_credits=0))
if __name__=='__main__':main()
