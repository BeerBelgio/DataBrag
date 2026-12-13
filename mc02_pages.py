"""Native managed Pages deployment and independent MC01 provenance.
No general Actions SUCCESS == build. Read-only; no enrollment or credit.
"""
import hashlib, json, re, subprocess
from threading import Timer
from adapters import Adapter
from transport import Rest
from mc01_candidate import SOURCES, checked, digest, group, native_id, oid, pin, require, utc, enrolled, qualify_pr, qualify_personal
from mc01_adapters import LOCATORS, guard, acquire_graph
from mc01_prospective import require_marker_descendants
from mc01_recovery import origin_records

PAGES={r:w for r,w in SOURCES.items() if w is not None}
PATH='dynamic/pages/pages-build-deployment'
ACTION='368f82528645a54fb793d4d04e342629a3f51346' # observed B4 pilot; candidate trust, explicit future enrollment
class PagesRest(Rest):
    def __init__(self,**kw):
        require(0<kw.get('budget',180)<=180,'Pages request budget');kw.setdefault('budget',180);kw.setdefault('min_remaining',100)
        super().__init__([LOCATORS[r] for r in PAGES],**kw)
    def _allowed(self,path,q):
        super()._allowed(path,q)
        base=next(b for b in self.bases if path==b or path.startswith(b+'/'))
        r=next(r for r in PAGES if base=='/repos/'+LOCATORS[r]);s=path[len(base):]
        require(s in ('','/git/ref/heads/main') or re.fullmatch(r'/commits/[a-f0-9]{40}|/compare/[a-f0-9]{40}\.\.\.[a-f0-9]{40}|/actions/runs/[1-9][0-9]*(?:/attempts/1/jobs)?',s) or s==f'/actions/workflows/{PAGES[r]}/runs','Pages endpoint')
        require('head_sha' in q if s==f'/actions/workflows/{PAGES[r]}/runs' else 'head_sha' not in q,'exact head selection')
        require(q.get('page',1)<=4,'Pages pagination cap')
def original_log(adapter,job):
    require(adapter.repo in PAGES and adapter.name==LOCATORS[adapter.repo] and type(job) is int and job>0,'original job locator')
    with subprocess.Popen(['gh','run','view','--repo',adapter.name,'--job',str(job),'--log'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        t=Timer(20,p.kill);t.start()
        try:
            raw=p.stdout.read(384*1024+1)
            if len(raw)>384*1024:p.kill();p.wait();raise ValueError('log cap')
            require(p.wait()==0,'original job log unavailable')
            return raw
        finally:t.cancel()
def parse_deployment(raw,head,action_pin):
    require(type(raw) is bytes and 0<len(raw)<=384*1024 and oid(head) and oid(action_pin),'log scope')
    lines=raw.decode('utf-8').splitlines()
    def one(pattern):
        found=[(i,m.group(1)) for i,line in enumerate(lines) if (m:=re.search(pattern,line))]
        require(len(found)==1,'missing or ambiguous Pages log record');return found[0]
    a,action=one(r"Download action repository 'actions/deploy-pages@[^']+' \(SHA:([a-f0-9]{40})\)")
    b,artifact=one(r'"artifact_id": ([1-9][0-9]{0,19})(?:,|$)')
    c,version=one(r'"pages_build_version": "([a-f0-9]{40})"')
    d,deployment=one(r'Created deployment for '+head+r', ID: ([a-f0-9]{40}|[1-9][0-9]{0,19})$')
    e,success=one(r'(Reported success!)$')
    require(action==action_pin and version==head and a<b<c<d<e and (native_id(deployment) or deployment==head),'deployment log binding')
    # Preserve only the public minimized native values, not raw logs.
    return dict(action=action,artifact=artifact,version=version,deployment=deployment,success=True,log_sha256=hashlib.sha256(raw).hexdigest())
def observe(adapter,run_id,head,action_pin,*,read_log=original_log):
    before=guard(adapter);tip=adapter.head();r=adapter.repo
    require(r in PAGES and native_id(run_id) and oid(head),'Pages native identity')
    path=adapter.base+'/actions/runs/'+run_id
    run=adapter.get(path).body
    require(str(run['id'])==run_id and run['workflow_id']==PAGES[r] and run['path']==PATH and run['event']=='dynamic'
            and run['name']=='pages build and deployment' and run['head_sha']==head and str(run['head_repository']['id'])==r
            and run['head_branch']=='main' and run['run_attempt']==1 and run['status']=='completed' and run['conclusion']=='success','not qualified managed Pages run')
    jobs,_=adapter.pages(path+'/attempts/1/jobs',envelope='jobs',key='id')
    matches=[j for j in jobs if j['name']=='deploy'];require(len(matches)==1,'deploy job inventory')
    job=matches[0]
    require(job['run_id']==run['id'] and job['run_attempt']==1 and job['head_sha']==head and job['head_branch']=='main'
            and job['status']=='completed' and job['conclusion']=='success' and utc(run['run_started_at'])<=utc(job['started_at'])<=utc(job['completed_at'])<=utc(run['updated_at']),'deploy job binding')
    steps=[x for x in job['steps'] if x['name']=='Deploy to GitHub Pages']
    require(len(steps)==1 and steps[0]['status']=='completed' and steps[0]['conclusion']=='success','native deploy step')
    deployment=parse_deployment(read_log(adapter,job['id']),head,action_pin)
    require(adapter.get(path).body==run and adapter.head()==tip and guard(adapter)==before,'Pages observation drift')
    return dict(schema='mc02-pages-native/1',repository=r,head=head,workflow=PAGES[r],run=run_id,job=str(job['id']),at=job['completed_at'],**deployment)
def discover(adapter,start,tip,action_pin,*,read_log=original_log):
    """Bounded prospective graph + stable exact-head listing.
    Coverage still requires external completeness/retention certificate.
    Non-successful runs are observations only; unresolved successful runs HOLD.
    """
    g=acquire_graph(adapter,start,expected_tip=tip);require_marker_descendants(g)
    require(len(g.first)<=100,'Pages graph cap')
    found=[];inventory=[]
    for head in sorted(g.first):
        path=adapter.base+f'/actions/workflows/{PAGES[adapter.repo]}/runs'
        rows=adapter.stable(lambda:adapter.pages(path,envelope='workflow_runs',head_sha=head)[0])
        for r in rows:
            require(r['head_sha']==head and r['workflow_id']==PAGES[adapter.repo],'run inventory drift')
            inventory.append([str(r['id']),head,r['run_attempt'],r['status'],r['conclusion']])
            if r['status']=='completed' and r['conclusion']=='success':
                found.append(observe(adapter,str(r['id']),head,action_pin,read_log=read_log))
    require(adapter.head()==tip,'source advanced');return g,found,pin(sorted(inventory))
def provenance(graph,original,op,head):
    """Revalidate MC01 origin and exact lineage without requiring credit COMMITS.
    Original pin is independently accepted evidence, not supplied by a notice.
    """
    o=checked(original,op);p=o['proof'];e=o['enrollment'];r=graph.doc['repository']
    require(p['repository']==r and head in graph.first,'provenance main head')
    enrolled(e,pin(e),r,'commit',o['at'])
    if o['kind']=='pr':
        observed=dict(p,graph=pin(graph.doc));q=qualify_pr(graph,observed,pin(observed),e,pin(e));require(head in q,'head absent from PR origin');v=q[head]
    else:
        require(o['kind']=='personal' and p['sha']==head and graph.rows[head]==[o['parent']],'personal origin')
        v=qualify_personal(r,head,p,pin(p),e,pin(e),o['at'])
    origin_records(o)
    return dict(repository=r,head=head,role=v['role'],proof=v['proof'],origin=op)
def qualify(native,np,prov,pp,grant,gp,bp,at):
    n=checked(native,np);p=checked(prov,pp);g=checked(grant,gp);r=n['repository']
    require(n['schema']=='mc02-pages-native/1' and r in PAGES and n['workflow']==PAGES[r] and native_id(n['run']) and native_id(n['job']) and native_id(n['artifact'])
            and oid(n['head']) and (native_id(n['deployment']) or n['deployment']==n['head']) and n['version']==n['head'] and n['success'] is True and digest(n['log_sha256']),'native evidence')
    require(set(g)=={'schema','scope','repository','boundary','authority','action','start','expires'} and g['schema']=='mc02-pages-grant/1' and g['scope']=='ISOLATED_ONLY'
            and g['repository']==r and g['boundary']==bp and digest(g['authority']) and n['action']==g['action'] and utc(g['start'])<=utc(n['at'])<=utc(at)<utc(g['expires']),'Pages grant')
    require(p['repository']==r and p['head']==n['head'] and p['role'] in ('OWNER','OWNER_DELEGATED') and digest(p['proof']) and digest(p['origin']),'independent qualified provenance')
    return dict(metric='BUILDS',scope='pages:'+r,kind='run',group=group(r,'run',n['head']),native=group(r,'run',n['run']),fact=np,decision=pin([gp,np,pp]),verdict='ELIGIBLE',boundary=bp,authority=g['authority'],epoch=None)
def native_probe():
    """Previously accepted B4 pilot only, no counter adoption."""
    import os
    rest=PagesRest(api_version='2022-11-28',live=True,token=lambda:os.environ['GH_TOKEN'])
    a=Adapter(rest,'1427040556',LOCATORS['1427040556'],max_pages=4)
    n=observe(a,'48826772213','19a128f98a9beef99e4c721a3093210ae9edca73',ACTION)
    print('MC02_NATIVE_PAGES_RESULT '+json.dumps(dict(status='PASS',scope='OBSERVATION_ONLY',repository=n['repository'],run=n['run'],job=n['job'],deployment_type='GIT_SHA' if oid(n['deployment']) else 'NUMERIC',proof=pin(n),requests=rest.requests,production_credits=0),sort_keys=True),flush=True)
    # Targeted composition of already accepted producer + new Pages path,
    # one source only. Historical pilot explicitly not a prospective event.
    from pathlib import Path
    from mc01_commits_dynamic import DynamicRest,BoundAdapter,Receipts,providers,x2_trust
    from mc01_crossrepo import acquire_crossrepo_pr
    from recovery_workflow import preserved_receipt
    r=n['repository'];c=json.loads(Path(__file__).with_name('MC01-X2-source-pins.json').read_text());s=c['sources'][r]
    require(n['head']==s['merge'],'accepted pilot head')
    t=x2_trust();v=t['sources'][r];calls=[]
    def original(ad,job,label):
        require(ad.repo==r and job==s['job'] and label=='MC01_CROSS_REPO_RECEIPT' and not calls,'exact original receipt')
        raw=preserved_receipt(ad,job,label);require(raw==c['receipts'][r],'accepted original changed')
        calls.append(job);return raw
    dr=DynamicRest(t,pin(t),api_version='2022-11-28',live=True,token=lambda:os.environ['GH_TOKEN'])
    a=BoundAdapter(dr,r);graph=acquire_graph(a,s['base'],expected_tip=s['merge'])
    bp=pin(['MC02_TEST_ONLY_NOT_HISTORY_CERTIFICATE',r,s['base']]);root=pin(['MC02_COUNTERFACTUAL_NO_AUTHORITY',bp])
    at='2026-12-12T18:00:00Z';start='2026-12-11T00:00:00Z';expires='2026-12-13T00:00:00Z'
    e=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=v['policy'],verifier=v['verifier'],authority=root,boundary=bp,start=start,expires=expires)
    capture=Receipts(original);pr=providers(dr,{r:(e,pin(e))},capture)[r]
    with dr.binding(r,s['pr'],s['base'],s['head'],s['merge']):
        _,o=acquire_crossrepo_pr(a,graph,s['pr'],pr,e,pin(e),at)
    p=provenance(graph,o,pin(o),n['head'])
    grant=dict(schema='mc02-pages-grant/1',scope='ISOLATED_ONLY',repository=r,boundary=bp,authority=root,action=ACTION,start=start,expires=expires)
    row=qualify(n,pin(n),p,pin(p),grant,pin(grant),bp,at)
    require(row['group']==group(r,'run',s['merge']) and row['verdict']=='ELIGIBLE' and p['role']=='OWNER' and len(calls)==1,'native provenance composition')
    print('MC02_NATIVE_PROVENANCE_RESULT '+json.dumps(dict(status='PASS',scope='COUNTERFACTUAL_ONLY_NO_CREDIT',repository=r,head=n['head'],run=n['run'],group=row['group'],origin=p['origin'],role=p['role'],pages_requests=rest.requests,provenance_requests=dr.requests,original_log_reads=2,production_credits=0,commits_credit_dependency=False,historical_disjunction='NOT_PROVEN'),sort_keys=True),flush=True)
if __name__=='__main__':native_probe()
