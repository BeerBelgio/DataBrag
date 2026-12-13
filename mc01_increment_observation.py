"""Fresh authentic acquisition for split private increment/replay/fallback.
Public API responses only, no private grant, checkpoint, credentials or raw job logs.
No write except temporary local delivery artifact. Reuse accepted native verifier.
"""
from mc01_boundary_preparation import *
from mc01_prospective import require_marker_descendants
from mc01_commits_dynamic import DynamicRest,BoundAdapter,Receipts,providers,receipt_matches
from mc01_crossrepo import acquire_crossrepo_pr
from mc01_adapters import acquire_graph
from transport import Rest
import zipfile
INDEX='1383674086'
BOUNDARY='f58c864f1b661ab3600308569b5fda922ae0f805ae573747933ee57fd5f5cd0a'
DELIVERY='c5e6808d5be5f7ac34cdd83b1e15b9dfc21af8a82a335fb9f55627dd8c9bebc8'
# Opaque digests and time window for observation; the private approval is not here.
ROOT_PIN='45a703c3fa647d3ba86ecbfe0abc23f5145ba65a890051ccd472eae97d963040'
START='2026-12-13T10:23:44Z';END='2026-12-20T09:04:21Z'
ENROLLMENT='96dd15b08a60d183e87ce872599330296e813d9c48c3214c216cc2997bdd608f'
MERGE='d4a4159863f3e9b2c230a2d0245cac5a2c772e4e';HEAD='2672b54dd6f14de033e01f45735f23b1ee8a6dd9'
TREE='1e37073569f8b1bf2e357e316c991bfe5aef3b5a';RUN=49103899866;JOB=151048006883
ORIGINAL='e29a0d1864513ed2f70f6f18a63eda37fdcc9ea6d66db190af053c53ca635a94'
IDS=sorted([HEAD,'df75986f7dd9fe044fa413fc8cb0df25eb73c631'])
STARTS={r:v[3] for r,v in SOURCES.items()};HEADS=dict(STARTS,**{INDEX:MERGE})
LIVE={'Digital-EcoSystem/main':STARTS[DES],'DataBrag/main':'ee89597e7dda21b25ca00eb6d56e7cf0c05151d7','DataBrag/storage':STORAGE,'DataBrag/snapshot-output':OUTPUT,'DiGEST/main':'f55273913da028ba6ca73cf6c4097ddd21c66b1c','DiGEST/recovery-shadow':'a4b4d55ccd3a8eef8eab61272fc0c1b3c950453a','BeerBelgio/main':'6e5f7b6a05cb9be50cabc49e56eff83f31672186'}
class RecordedRest(Rest):
    def __init__(self,*args,**kw):
        super().__init__(*args,**kw);self.observations=[];self._exchange=self.record
    def record(self,target,headers):
        w=self._https(target,headers)
        allow={'content-type','content-length','content-encoding','link','x-ratelimit-remaining','x-ratelimit-limit','retry-after'}
        self.observations.append(dict(target=target,status=w.status,headers={k.lower():v for k,v in w.headers.items() if k.lower() in allow},body=base64.b64encode(w.body).decode('ascii')))
        return w
def exact_refs():
    def get(repo,ref):
        raw=subprocess.check_output(['gh','api','--method','GET','repos/BeerBelgio/'+repo+'/git/ref/heads/'+ref],timeout=30,stderr=subprocess.DEVNULL)
        return json.loads(raw)['object']['sha']
    for k,v in LIVE.items():
        repo,ref=k.split('/',1);require(get(repo,ref)==v,'LIVE ref drift '+k)
    for r,h in HEADS.items():require(get(LOCATORS[r].split('/')[1],'main')==h,'source drift '+r)
def main():
    e=os.environ;require(e['GITHUB_REPOSITORY_ID']=='1471968926' and e['GITHUB_REF']=='refs/heads/echo/mc01-commits-increment-observation' and e['GITHUB_RUN_ATTEMPT']=='1','read-only workflow context')
    token=e['GH_TOKEN'];c=RecoveryCodec();trust=checked(x2_trust(),TP)
    target=Path(e['RUNNER_TEMP'])/'increment-observation';target.mkdir(mode=0o700)
    # The existing zero acquisition artifact has only the publicly derived legacy state.
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['gh','run','download','49099456077','--repo','BeerBelgio/DataBrag','--name','mc01-zero-observation-minimized','--dir',td],check=True,timeout=60,stdout=subprocess.DEVNULL)
        previous={n:(Path(td)/'prepared'/n).read_bytes() for n in (STATE,SNAPSHOT)}
    require(hashlib.sha256(previous[STATE]).hexdigest()=='5ee73217e7d1152d716d7a883cae0c897650f2c611fbba6e949124b01f46976f' and hashlib.sha256(previous[SNAPSHOT]).hexdigest()=='51b594ae410475363e0114cf8901ce2b294d6a77481074ca50f388b2395f1e12','prior public observation')
    with github_workspace('BeerBelgio/DataBrag',token) as (work,url,git):
        seed=load_seed(work,url,git)
        at=now();a,standing=original_configuration(at)
        directory=Path(e['RECOVERY_DES_DIRECTORY']).resolve()
        head,catalog=load_catalog(directory,a['des_head'],git,token);require(head==STARTS[DES],'catalogue')
        sources,activation,probe=registry(git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json'))
        require({rid:(x['locator'],tuple(x['kinds']),x['pages']) for rid,x in sources.items()}=={rid:(locator,ALLOWED[rid],PAGES_WORKFLOWS.get(rid)) for rid,(locator,_) in DES_REGISTRY_CANDIDATE.items()},'legacy registry')
        def blob(ref,path):
            from memory import Blocked
            try:return git(directory,'show',ref+':'+path)
            except Blocked:return None
        workflow=GitHubProofs(sources,activation,probe,blob,pin=a['des_head'])
        # Save only the existing public catalogue and pinned registry, used in
        # exact offline replay of the actual prepare on the private checkpoint.
        (target/'catalogue.json').write_bytes(encode(catalog))
        (target/'registry.json').write_bytes(git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json'))
        (target/'seed.json').write_bytes(seed)
        phases=[]
        exact_refs()
        for phase in ('increment','replay','disabled-fallback'):
            at=now();require(utc(START)<=utc(at)<utc(END),'observation window')
            legacy=RecordedRest(list(LOCATORS.values()),budget=180,api_version='2022-11-28',live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
            sig=GitHubSignatures(token)
            old=c.read(previous)
            prepared=prepare(previous,seed,a,AUTH,legacy,None,catalog,at,standing=standing,signatures=sig,workflow=workflow)
            core=c.read(prepared);snapshot=c.validate(prepared[SNAPSHOT],core['snapshot'])
            require(sig.requests==0 and core['credits']==old['credits'] and all(core[k]==old[k] for k in ('authority','standing','cutover','merge_boundary')) and all(core['scopes'][r]['commit']['head']==h for r,h in HEADS.items()),'actual prepare')
            require(snapshot['metrics']['MERGES']['value']==130 and snapshot['metrics']['COMMITS']['value']==1370,'no-credit observation')
            graphs={};proof=None;receipt=None;native_requests=0;log_reads=0
            if phase!='disabled-fallback':
                rest=DynamicRest(trust,TP,budget=320,api_version='2022-11-28',live=True,token=lambda:token)
                for r in sorted(HEADS):
                    ad=BoundAdapter(rest,r);g=acquire_graph(ad,STARTS[r],expected_tip=HEADS[r]);require_marker_descendants(g)
                    require(set(g.rows)==(set(IDS+[MERGE]) if r==INDEX else set()),'complete exact post-marker domain')
                    if r==INDEX:
                        require(g.rows[MERGE]==[STARTS[r],HEAD],'exact merge parents')
                        if phase=='increment':
                            p=ad.lookup(g,MERGE);require(p['number']==29 and p['id']==5803906650,'exact PR association')
                            v=trust['sources'][r]
                            enrollment=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=v['policy'],verifier=v['verifier'],authority=ROOT_PIN,boundary=BOUNDARY,start=START,expires=END)
                            require(pin(enrollment)==ENROLLMENT,'observation enrollment pin')
                            cap=Receipts();pp=providers(rest,{r:(enrollment,ENROLLMENT)},cap)[r]
                            with rest.binding(r,29,STARTS[r],HEAD,MERGE):
                                m=ad.get(ad.base+'/commits/'+MERGE).body;h=ad.get(ad.base+'/commits/'+HEAD).body
                                require(m['commit']['tree']['sha']==h['commit']['tree']['sha']==TREE,'exact tree')
                                qualified,o=acquire_crossrepo_pr(ad,g,29,pp,enrollment,ENROLLMENT,at)
                            k=receipt_matches(o,cap.rows);require(k==ORIGINAL and set(qualified)==set(IDS+[MERGE]),'original native qualification')
                            receipt=cap.rows[k];require(receipt['job']==JOB and json.loads(receipt['raw'])['run_id']==RUN and cap.calls==1,'one original log')
                            proof=o['proof'];log_reads=cap.calls
                    require(ad.head()==HEADS[r],'source drift')
                    graphs[r]=dict(graph=g.doc,pin=pin(g.doc))
                native_requests=rest.requests
            exact_refs()
            wire=encode(legacy.observations);(target/(phase+'-wire.json')).write_bytes(wire)
            # Do not expose source response headers outside the minimal allowlist.
            rec=dict(phase=phase,at=at,legacy_requests=legacy.requests,native_requests=native_requests,original_log_reads=log_reads,wire_sha256=hashlib.sha256(wire).hexdigest(),
                     observed_scopes=pin(core['scopes']),graphs=graphs,proof=proof,receipt=receipt,signature_requests=0,heads=HEADS)
            phases.append(rec);previous=prepared
            emit('MC01_INCREMENT_OBS_PHASE',dict(phase=phase,at=at,legacy_requests=legacy.requests,native_requests=native_requests,original_log_reads=log_reads,wire_sha256=rec['wire_sha256'],graphs={r:x['pin'] for r,x in graphs.items()},scope_pin=rec['observed_scopes']))
        doc=dict(schema='mc01-increment-observation/1',scope='AUTHENTIC_OBSERVATION_ONLY',delivery=DELIVERY,boundary=BOUNDARY,phases=phases,heads=HEADS,live=LIVE,production_credits=0,projection='NOT_RUN',catalogue_sha256=hashlib.sha256((target/'catalogue.json').read_bytes()).hexdigest(),registry_sha256=hashlib.sha256((target/'registry.json').read_bytes()).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest())
        (target/'OBSERVATION.json').write_bytes(encode(doc));emit('MC01_INCREMENT_OBS_RESULT',dict(status='PASS',receipt_sha256=pin(doc),phases=3,original_log_reads=1,production_credits=0))
if __name__=='__main__':main()
