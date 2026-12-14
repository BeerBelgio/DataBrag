"""Native read-only owner-dispatch verifier for a separately trusted job.
The producer is not installed. No claim that a caller-provided digest
authenticates inputs: read original log from the exact successful job.
"""
import hashlib
from mc01_candidate import OWNER,checked,require,utc,native_id
from mc01_probe import parse
from mc01_rb_intents import auth_checked

REPO='1471968926'
NAME='BeerBelgio/DataBrag'
PATH='.github/workflows/mc01-controlled-publish.yml'
LABEL='MC01_RB_OWNER_DISPATCH_V1'

def acquire(adapter,run_id,config,cp,proofs,at):
    checked(config,cp)
    from mc01_rb_pilot_scope import control_identity
    repo,name=control_identity(config)
    require(adapter.repo==repo and adapter.name==name and native_id(run_id),'authorization repository')
    before=adapter.guard();p=before['payload']
    require(p['full_name']==name and p['private'] is False and p['archived'] is False and p['default_branch']=='main','authorization repository guard')
    raw=proofs.read_blob(config['workflow_sha'],PATH)
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==config['dispatch_workflow_sha256'],'authorization workflow bytes')
    path=adapter.base+'/actions/runs/'+run_id
    run=adapter.get(path).body
    require(str(run['id'])==run_id and run['workflow_id']==int(config['workflow_id']) and run['path']==PATH and
            run['event']=='workflow_dispatch' and run['run_attempt']==1 and run['status'] in ('in_progress','completed') and
            run['repository']['id']==run['head_repository']['id']==int(repo) and run['head_sha']==config['workflow_sha'] and
            run['head_branch']==config['dispatch_branch'] and run['actor']['id']==run['triggering_actor']['id']==OWNER,'owner original run')
    if config.get('scope')=='PRODUCTIVE':
        require(run['status']=='in_progress','productive owner run has ended')
    jobs,_=adapter.pages(path+'/attempts/1/jobs',envelope='jobs',key='id')
    jobs=[j for j in jobs if j['name']=='authorize'];require(len(jobs)==1,'unique original authorization job')
    j=jobs[0]
    require(j['run_id']==run['id'] and j['head_sha']==run['head_sha'] and j['conclusion']=='success' and
            utc(run['run_started_at'])<=utc(j['started_at'])<=utc(j['completed_at'])<=utc(at),'authorization job binding')
    raw=proofs.read_receipt(adapter,j['id'],LABEL)
    require(isinstance(raw,str) and 0<len(raw)<=4096,'original owner authorization missing')
    a=parse(raw)
    require(a['run']==run_id and utc(j['started_at'])<=utc(a['at'])<=utc(j['completed_at']),'owner authorization chronology')
    auth_checked(a,__import__('mc01_candidate').pin(a),config,cp,at)
    require(adapter.get(path).body==run and adapter.guard()==before,'authorization run drift')
    return a
