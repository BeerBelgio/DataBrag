"""Read-only native controlled-receipt acquisition; no configured live source.
R's original log reader can be injected unchanged. Never convert app actor to OWNER.
"""
import hashlib
from mc01_candidate import require,utc,oid,pin
from mc01_adapters import guard
from mc01_probe import parse
from mc01_rb_intents import native_checked, milestone_config, MILESTONE_RECEIPT

LABEL='DES_RECOVERY_RELEASE_CONTROLLED_V1'
class NativeConflict(ValueError):pass

def acquire(adapter,intent,proofs,at):
    o=intent['origin'];auth=o['authorization'];c=o['config'];r=adapter.repo
    require(r==auth['repository'] and intent['attempt'] is not None,'controlled receipt scope')
    from mc01_rb_pilot_scope import source_locator
    def source_guard():
        require(adapter.name==source_locator(c),'native source locator')
        g=adapter.guard();p=g['payload'];require(g['id']==r and p['full_name']==adapter.name and p['private'] is False and p['archived'] is False and p['default_branch']=='main','native source guard');return g
    before=source_guard();head=adapter.head()
    raw=proofs.read_blob(c['receipt_ref'],c['receipt_reusable'])
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==c['receipt_verifier'],'controlled reusable bytes')
    def listing():
        rows,meta=adapter.pages(adapter.base+'/actions/workflows/'+c['receipt_workflow']+'/runs',envelope='workflow_runs',event='release',created=c['start']+'..'+at)
        require(meta['total_count']==len(rows) and len(rows)<1000,'controlled run cap')
        return sorted(rows,key=lambda x:x['id'])
    rows=adapter.stable(listing);matches=[]
    for listed in rows:
        # Other release publications may share target, so select only from
        # independently read original receipts; never infer identity by SHA.
        if listed.get('head_sha')!=auth['target']:continue
        path=adapter.base+'/actions/runs/'+str(listed['id']);run=adapter.get(path).body
        require(run['id']==listed['id'] and run['created_at']==listed['created_at'] and run['head_sha']==listed['head_sha'],'run drift')
        if run['run_attempt']!=1:run=adapter.get(path+'/attempts/1').body
        require(run['id']==listed['id'] and run['created_at']==listed['created_at'] and run['head_sha']==auth['target'],'attempt drift')
        if run['actor']['id']!=c['executor']:continue
        if c.get('scope')=='PRODUCTIVE':
            require(run['conclusion']=='success','original productive run failed')
        refs=run.get('referenced_workflows') or []
        require(run['workflow_id']==int(c['receipt_workflow']) and run['path']==c['receipt_caller'] and
                run['event']=='release' and run['run_attempt']==1 and run['status']=='completed' and
                run['repository']['id']==run['head_repository']['id']==int(r) and
                run['actor']['id']==run['triggering_actor']['id']==c['executor'] and
                len(refs)==1 and refs[0]['sha']==c['receipt_ref'] and
                refs[0]['path']=='BeerBelgio/Digital-EcoSystem/'+c['receipt_reusable']+'@'+c['receipt_ref'],'controlled source run')
        if 'receipt_caller_sha256' in c:
            caller=proofs.read_source_blob(adapter,run['head_sha'],c['receipt_caller'])
            require(type(caller) is bytes and hashlib.sha256(caller).hexdigest()==c['receipt_caller_sha256'],'controlled caller bytes')
        jobs,_=adapter.pages(path+'/attempts/1/jobs',envelope='jobs',key='id')
        jobs=[j for j in jobs if j['name']==c['receipt_job']]
        require(len(jobs)==1,'controlled original job')
        j=jobs[0]
        require(j['run_id']==run['id'] and j['head_sha']==run['head_sha'] and j['conclusion']=='success' and
                utc(run['created_at'])<=utc(j['started_at'])<=utc(j['completed_at'])<=utc(at),'controlled job binding')
        label=MILESTONE_RECEIPT if milestone_config(c) else LABEL
        raw=proofs.read_receipt(adapter,j['id'],label)
        if raw is None:continue
        d=parse(raw)
        if d.get('intent')!=intent['origin_pin']:
            if d.get('release')==auth['draft']:raise NativeConflict('release bound to different intent')
            continue
        n=dict(schema=label,intent=intent['origin_pin'],repository=r,release=d['release'],tag=d['tag'],target=d['target'],published_at=d['published_at'],
               executor=c['executor'],actor=run['actor']['id'],triggering_actor=run['triggering_actor']['id'],run=str(run['id']),job=str(j['id']),
               workflow_sha=c['receipt_ref'],attempt=run['run_attempt'],event=run['event'],started_at=j['started_at'],completed_at=j['completed_at'],receipt=raw)
        if milestone_config(c):n['prerelease']=d.get('prerelease')
        try:native_checked(intent,n,pin(n),at)
        except (ValueError,TypeError,KeyError) as err:raise NativeConflict('native receipt conflict') from err
        matches.append(n)
    if len(matches)>1:raise NativeConflict('multiple original receipts')
    require(adapter.stable(listing)==rows and adapter.head()==head and source_guard()==before,'controlled original ambiguity or drift')
    return matches[0] if matches else None
