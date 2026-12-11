"""Independent postmerge consumer; not installed/enrolled on production.
The shared producer source is copied byte-identically as mc01_probe.py.
No notice supplies a receipt, manifest, trusted pin or run ID.
"""
from pathlib import Path
import hashlib
from mc01_candidate import DES, OWNER, checked, digest, enrolled, oid, pin, qualify_pr, require, utc
from mc01_adapters import guard, branch_object
from mc01_probe import GitHub, SOURCES, CALLER, MANIFEST, inventory, manifest, parse

REUSABLE='.github/workflows/mc01-attribution-v1.yml'
PROBE='SYSTEM/ATTRIBUTION/MC01/v1/mc01_probe.py'
POLICY='SYSTEM/ATTRIBUTION/MC01/v1/MC01-POLICY.md'

class ReadAPI(GitHub):
    """Use Recovery REST transport; no credentials loaded by this class."""
    def __init__(self,adapter):
        self.adapter=adapter;self.rid=int(adapter.repo);self.base=adapter.base
    def get(self,path,**query):
        r=self.adapter.get(path,**query);return r.body,r.link
    def pages(self,path,envelope=None,key='sha'):
        return self.adapter.pages(path,envelope=envelope,key=key)


def acquire_crossrepo_pr(adapter,graph,number,proofs,enrollment,enrollment_pin,at):
    """proofs = independently pinned CrossRepoProofs; same adapter interface as DES.
    Reconcile original run/job/log and immutable source Git objects. Return
    same qualified row/archive shape used by mc01_recovery.
    """
    r=adapter.repo;before=guard(adapter);e=enrolled(enrollment,enrollment_pin,r,'commit',at)
    require(int(r) in SOURCES and graph.doc['repository']==r and adapter.head()==graph.tip,'crossrepo scope')
    t=checked(proofs.trust,proofs.trust_pin)
    require(t['repository']==r and t['authority']==e['authority'] and t['boundary']==e['boundary'] and
            t['policy']==e['policy'] and t['verifier']==e['verifier'] and oid(t['central_ref']) and
            all(digest(t[k]) for k in ('policy','verifier','reusable','caller')),'crossrepo trust enrollment')
    for key,path in [('policy',POLICY),('verifier',PROBE),('reusable',REUSABLE)]:
        raw=proofs.read_central(t['central_ref'],path)
        require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==t[key],'central bytes')
    require(hashlib.sha256(Path(__file__).with_name('mc01_probe.py').read_bytes()).hexdigest()==t['verifier'],'consumer shared verifier version')
    api=ReadAPI(adapter);pr=adapter.get(adapter.base+'/pulls/'+str(number)).body
    merge=pr['merge_commit_sha'];head=pr['head']['sha']
    require(merge in graph.first and pr['state']=='closed' and pr['merged'] is True and pr['draft'] is False and
            pr['user']['id']==pr['merged_by']['id']==OWNER and pr['base']['ref']=='main' and
            str(pr['base']['repo']['id'])==str(pr['head']['repo']['id'])==r,'owner integration')
    m=adapter.get(adapter.base+'/commits/'+merge).body;parents=[x['sha'] for x in m['parents']]
    require(len(parents)==2 and parents[1]==head and m['sha']==merge and m['commit']['verification']['verified'] is True and
            m['commit']['verification']['reason']=='valid' and (m.get('committer') or {}).get('login')=='web-flow','signed wrapper')
    base=parents[0];ids=graph.introduced(base,head,merge)
    require(hashlib.sha256(api.blob(base,CALLER)).hexdigest()==t['caller'] and api.blob(head,CALLER)==api.blob(base,CALLER),'caller byte drift')
    # Same shared verifier logic, independently acquired after merge; only
    # the PR closed-state/current-main check differs from premerge.
    expected=inventory(api,number,base,head,postmerge=True)
    require(expected['inventory_sha256']==pin(sorted(ids)),'introduced inventory mismatch')
    raw=api.blob(head,MANIFEST.format(number=number));decl=manifest(raw,int(r),number)
    workflow_id=t['workflow_id'];require(type(workflow_id) is int and workflow_id>0,'workflow identity')
    runs=adapter.stable(lambda:adapter.pages(adapter.base+'/actions/workflows/'+str(workflow_id)+'/runs',envelope='workflow_runs',key='id',event='pull_request_target')[0])
    matches=[]
    for run in runs:
        if not (run['path']==CALLER and run['workflow_id']==workflow_id and run['event']=='pull_request_target' and run['run_attempt']==1 and
                run['conclusion']=='success' and str(run['repository']['id'])==r and str(run['head_repository']['id'])==r and
                run['actor']['id']==run['triggering_actor']['id']==OWNER and utc(e['start'])<=utc(run['run_started_at'])<utc(pr['merged_at'])):continue
        refs=run.get('referenced_workflows') or []
        if len(refs)!=1 or refs[0]['sha']!=t['central_ref'] or refs[0]['path']!='BeerBelgio/Digital-EcoSystem/'+REUSABLE+'@'+t['central_ref']:continue
        # Accept the base-shaped GitHub run only with a separate exact PR
        # association. Missing association fails closed; never guess head.
        if run['head_sha']!=head:
            if run['head_sha']!=base or not any(x.get('number')==number and x.get('id')==pr['id'] and x.get('head',{}).get('sha')==head and x.get('base',{}).get('sha')==base for x in run.get('pull_requests',[])):continue
        jobs,_=adapter.pages(adapter.base+f"/actions/runs/{run['id']}/attempts/1/jobs",envelope='jobs',key='id')
        for job in jobs:
            if not (job['name'] in ('probe / probe','probe') and job['conclusion']=='success' and job['run_id']==run['id'] and job['head_sha']==run['head_sha'] and
                    utc(run['run_started_at'])<=utc(job['started_at'])<=utc(job['completed_at'])<utc(pr['merged_at'])):continue
            original=proofs.read_receipt(adapter,job['id'],'MC01_CROSS_REPO_RECEIPT')
            if not isinstance(original,str):continue
            receipt=parse(original)
            want=dict(expected,trusted_ref=t['central_ref'],reusable_sha256=t['reusable'],schema='MC01_CROSS_REPO_RECEIPT_V1',scope='PREMERGE_EXACT_INVENTORY',status='PASS',credit_authorized=False,actor_id=OWNER,run_id=run['id'],run_attempt=1,caller_sha256=t['caller'],verifier_sha256=t['verifier'],policy_sha256=t['policy'])
            if receipt==want:matches.append((original,job))
    require(len(matches)==1,'unique original crossrepo receipt unavailable')
    original,job=matches[0];commits={}
    for sha in ids:
        c=adapter.get(adapter.base+'/commits/'+sha).body
        require(c['sha']==sha and [x['sha'] for x in c['parents']]==graph.rows[sha],'commit object drift')
        commits[sha]=branch_object(c,graph.rows[sha])
    p=dict(repository=r,graph=pin(graph.doc),policy=e['policy'],verifier=e['verifier'],authority=e['authority'],boundary=e['boundary'],actor=OWNER,author=OWNER,base_repository=r,head_repository=r,merge_verified=True,receipt_attempt=1,receipt_head=head,receipt_base=base,receipt=hashlib.sha256(original.encode('ascii')).hexdigest(),manifest=expected['manifest_sha256'],pr=str(pr['id']),mandate=decl['mandate_ref'],receipt_at=job['completed_at'],merged_at=pr['merged_at'],role=decl['executor_role'],executors=decl['executors'],collaboration=decl['collaboration'],base=base,head=head,merge=merge,inventory=pin(sorted(ids)),commits=commits)
    require(adapter.head()==graph.tip and guard(adapter)==before,'postmerge drift')
    return qualify_pr(graph,p,pin(p),e,enrollment_pin),dict(kind='pr',proof={k:v for k,v in p.items() if k!='graph'},enrollment=e,at=at)

class CrossRepoProofs:
    def __init__(self,trust,trust_pin,read_central,read_receipt):
        self.trust=checked(trust,trust_pin);self.trust_pin=trust_pin
        self.read_central=read_central;self.read_receipt=read_receipt
