"""Future R2 owner-only publication entrypoints; never invoked by Intake.
Central writer uses the existing storage concurrency group in its workflow.
A source receipt has only a GET capability and cannot dispatch or publish.
"""
import base64,json,os,re,subprocess,sys
from contextlib import contextmanager
from pathlib import Path
from mc01_candidate import OWNER,checked,oid,pin,require,utc
from mc01_milestones import REGISTRY
from mc01_prod_milestone import Lane, CONTROL_ENV, compatibility, read_control, active
from mc01_prod_source import (Api, Source, SourcePublisher, OriginalProofs, owner_receipt, source_event,
                              MilestoneDraftApi, MilestoneDraftSource)
from mc01_rb_authorization import PATH, LABEL
from mc01_rb_intents import MILESTONE_RECEIPT, request_key
from mc01_release_transport import ReleaseRest
from mc01_milestone_native import stable_scan
from mc01_recovery import STATE,SNAPSHOT
import mc01_prod_runtime as rt
from recovery_standing import now


def current_head(api,repo):
    row,_=api.request('GET','/repos/'+repo+'/git/ref/heads/main')
    require(row['ref']=='refs/heads/main' and row['object']['type']=='commit' and oid(row['object']['sha']),'main head')
    return row['object']['sha']


def read_blob(api,repo,ref,path):
    import hashlib
    require(oid(ref) and path in (STATE,SNAPSHOT),'public state file allowlist')
    row,_=api.request('GET','/repos/'+repo+'/contents/'+path+'?ref='+ref)
    data=base64.b64decode(row['content']);require(row['type']=='file' and row['path']==path and row['encoding']=='base64' and len(data)==row['size'] and len(data)<=4*1024*1024 and hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==row['sha'],'exact public blob')
    return data


def public_checkpoint(api):
    require(api.read_only,'reader only')
    base='/repos/'+rt.REPO
    def ref(name):
        x,_=api.request('GET',base+'/git/ref/heads/'+name);require(x['ref']=='refs/heads/'+name and x['object']['type']=='commit' and oid(x['object']['sha']),'public ref');return x['object']['sha']
    h=ref('storage');out=ref('snapshot-output');files={p:read_blob(api,rt.REPO,h,p) for p in (STATE,SNAPSHOT)};core=rt.consumer_state(files)
    require(core['public_head']==out and read_blob(api,rt.REPO,out,SNAPSHOT)==files[SNAPSHOT] and ref('storage')==h and ref('snapshot-output')==out,'published last-good readback')
    return h,files


def source_id(name):
    matches=[r for r,n in REGISTRY.items() if n==name];require(len(matches)==1,'source not registered');return matches[0]


def producer_context(event,e,api,b,job):
    from mc01_prod_runtime import sha
    require(e['GITHUB_REPOSITORY']==rt.REPO and e['GITHUB_REPOSITORY_ID']==rt.PROVIDER_ID and e['GITHUB_REF']=='refs/heads/main'
            and e['GITHUB_EVENT_NAME']=='workflow_dispatch' and e['GITHUB_RUN_ATTEMPT']=='1' and e['GITHUB_ACTOR_ID']==str(OWNER)
            and e['GITHUB_JOB']==job and str(event['repository']['id'])==rt.PROVIDER_ID and event['sender']['id']==OWNER
            and e['GITHUB_SHA']==e['GITHUB_WORKFLOW_SHA']==b['candidate']==e['RECOVERY_DB_HEAD']
            and e['RECOVERY_RUNTIME_WORKFLOW_SHA256']==b['workflow'],'owner publisher context')
    r=source_id(event['inputs']['source']);c=b['configs'][r];require(b['armed']==[r] and b['status']=='ENABLED','one armed source')
    run,_=api.request('GET','/repos/'+rt.REPO+'/actions/runs/'+e['GITHUB_RUN_ID'])
    require(str(run['id'])==e['GITHUB_RUN_ID'] and str(run['workflow_id'])==c['workflow_id'] and run['path']==PATH and run['event']=='workflow_dispatch' and run['run_attempt']==1 and run['status']=='in_progress'
            and str(run['repository']['id'])==str(run['head_repository']['id'])==rt.PROVIDER_ID and run['head_sha']==b['candidate'] and run['head_branch']=='main'
            and run['actor']['id']==run['triggering_actor']['id']==OWNER,'original publisher run')
    require(sha(Path(PATH).read_bytes())==c['dispatch_workflow_sha256'] and sha(Path(rt.WF).read_bytes())==b['workflow']
            and subprocess.check_output(['/usr/bin/git','rev-parse','HEAD'],text=True,timeout=20).strip()==b['candidate']
            and subprocess.check_output(['/usr/bin/git','diff','--name-only','HEAD'],timeout=20)==b''
            and current_head(api,rt.REPO)==b['candidate'],'publisher runtime bytes')
    return r,c


def proof_readers(e):
    central=e['GH_TOKEN'];reader=e['MC01_RELEASES_SOURCE_READ_TOKEN'];control=e['MC01_CONTROL_READ_TOKEN']
    require(len({central,reader,control})==3 and all((central,reader,control)),'separate writer, source and control credentials')
    ca=Api(central,read_only=True,budget=300);sa=Api(reader,read_only=True,budget=1500)
    tr=ReleaseRest(list(REGISTRY.values()),budget=300,api_version='2022-11-28',live=True,token=lambda:reader,min_remaining=50)
    return ca,sa,OriginalProofs(sa,reader,ca,central,tr)


def lane(e,sa,proofs,b):
    return Lane(b,e[CONTROL_ENV],lambda:pin(read_control(e,rt.get_json)),lambda:stable_scan(sa),proofs,
                dict(candidate_head=e['RECOVERY_DB_HEAD'],workflow_pin=e['RECOVERY_RUNTIME_WORKFLOW_SHA256'],isolated_root=rt.ISO_ROOT),now)


def draft_api(e,token_name,r):
    token=e.get(token_name)
    require(token and token not in (e['GH_TOKEN'],e['MC01_RELEASES_SOURCE_READ_TOKEN'],
                                   e['MC01_CONTROL_READ_TOKEN']),'distinct milestone draft capability')
    return MilestoneDraftApi(token,r)


def authorization_context(event,e):
    ca,sa,proofs=proof_readers(e);b=read_control(e,rt.get_json);r,c=producer_context(event,e,ca,b,'authorize');l=lane(e,sa,proofs,b)
    _,files=public_checkpoint(ca);base,s=compatibility(files);require(s is not None,'seal before authorization')
    l.admit(base,s,now());require(active(b,now()) and l.ready(r),'source readiness')
    if event['inputs']['operation']=='PUBLISH':
        require(not s['journal']['conflicts'] and
                all(i['resolution'] is not None for i in s['journal']['intents'].values()) and
                all(i['resolution']['status']!='PUBLISHED' or k in s['adopted']
                    for k,i in s['journal']['intents'].items()),'reconcile prior milestone before mint')
    return ca,sa,proofs,b,r,c,l


def authorize_preflight(event,e):
    # Check original owner context, pinned bytes, durable state and readiness
    # before the workflow requests the App token. No journal or source write.
    _,_,_,_,r,_,_=authorization_context(event,e)
    require(event['inputs']['operation']=='PUBLISH','PUBLISH draft preflight only')
    require(not e.get('MC01_MILESTONE_DRAFT_TOKEN'),'no App capability before preflight')
    with open(e['GITHUB_OUTPUT'],'a') as f:f.write('repository='+REGISTRY[r].split('/')[1]+'\n')
    print('MC01_MILESTONE_DRAFT_PREFLIGHT_PASS',flush=True)


def authorize(event,e):
    _,sa,_,b,r,c,l=authorization_context(event,e)
    if event['inputs']['operation']=='PUBLISH':
        src=MilestoneDraftSource(draft_api(e,'MC01_MILESTONE_DRAFT_TOKEN',r),r,c)
    else:
        require(not e.get('MC01_MILESTONE_DRAFT_TOKEN'),'unexpected milestone draft capability')
        src=Source(sa,r,c)
    a=owner_receipt(event,src,e['GITHUB_RUN_ID'],c['workflow_id'],b['candidate'],OWNER,now())
    from mc01_rb_intents import auth_checked
    auth_checked(a,pin(a),c,pin(c),now());l.fresh()
    print(LABEL+' '+json.dumps(a,sort_keys=True,separators=(',',':')),flush=True)
    with open(e['GITHUB_OUTPUT'],'a') as f:f.write('repository='+REGISTRY[r].split('/')[1]+'\noperation='+a['operation']+'\n')


@contextmanager
def ports(e,ca,b):
    """Same exact native Git destination/ref/file allowlist as Recovery Intake."""
    token=e['GH_TOKEN'];rt.verify_repository(rt.REPO,token)
    def guard():require(current_head(ca,rt.REPO)==b['candidate'],'publisher main drift')
    guard()
    with rt.github_workspace(rt.REPO,token) as (work,url,git):
        require(url==rt.URL,'exact central writer locator')
        def writer_git(cwd,*args,data=None):
            if args[0]=='push':require(len(args)==4 and args[1]=='--porcelain' and args[2]==url and re.fullmatch(r'[a-f0-9]{40}:refs/heads/(storage|snapshot-output)',args[3]),'remote push allowlist')
            return git(cwd,*args,data=data)
        yield rt.Port(rt.GitFiles(work,url,writer_git,rt.STORAGE,(STATE,SNAPSHOT)),guard,remote=True),rt.Port(rt.GitFiles(work,url,writer_git,rt.OUTPUT,(SNAPSHOT,)),guard,remote=True)


def publish(event,e):
    ca,sa,proofs=proof_readers(e);b=read_control(e,rt.get_json);r,c=producer_context(event,e,ca,b,'publish');l=lane(e,sa,proofs,b)
    operation=event['inputs']['operation'];require(operation in ('PUBLISH','CANCEL'),'operation')
    with ports(e,ca,b) as (storage,output):
        if operation=='CANCEL':
            require(not e.get('MC01_RELEASES_PUBLISH_TOKEN'),'cancel must not receive publisher')
            auth=proofs.authorization(e['GITHUB_RUN_ID'],c,pin(c),now())
            _,status=l.journal(storage,output,now(),'cancel',r,request_key(r,auth['draft']),cancel_run=e['GITHUB_RUN_ID'])
            print('MC01_MILESTONE_CANCEL '+status,flush=True);return
        token=e['MC01_RELEASES_PUBLISH_TOKEN'];require(token and token not in (e['GH_TOKEN'],e['MC01_RELEASES_SOURCE_READ_TOKEN'],e['MC01_CONTROL_READ_TOKEN']),'distinct publisher capability')
        # Original job-log proofs and inventory keep the independent reader.
        # Only the two journal draft readbacks use the scoped GET facade.
        proofs.draft_api=draft_api(e,'MC01_RELEASES_PUBLISH_TOKEN',r)
        _,key=l.journal(storage,output,now(),'intent',r,e['GITHUB_RUN_ID'])
        # The B2 original attempt CAS precedes this one-shot capability. Any
        # ambiguity is left durable and ordinary Intake is read-only recovery.
        _,status=l.journal(storage,output,now(),'attempt',r,key,publisher=SourcePublisher(Api(token),r,c))
        print('MC01_MILESTONE_PUBLICATION '+status,flush=True)


def receipt(event,e):
    require(e['GITHUB_EVENT_NAME']=='release' and event['action']=='published' and e['GITHUB_RUN_ATTEMPT']=='1','native publication only')
    r=source_id(e['GITHUB_REPOSITORY']);require(str(event['repository']['id'])==e['GITHUB_REPOSITORY_ID']==r,'receipt repository')
    api=Api(e['GH_TOKEN'],read_only=True,budget=100)
    if e['GITHUB_ACTOR_ID']==str(OWNER):
        # Record original native evidence even during a central output recovery.
        # This source job has no authority, publisher capability, or writer.
        from mc01_owner_release import raw_event_receipt,LABEL as OWNER_RELEASE_LABEL
        provider=e['PROVIDER']
        require(current_head(api,rt.REPO)==provider and
                subprocess.check_output(['/usr/bin/git','rev-parse','HEAD'],text=True,timeout=20).strip()==provider
                and subprocess.check_output(['/usr/bin/git','diff','--name-only','HEAD'],timeout=20)==b'',
                'owner receipt provider checkout')
        d=raw_event_receipt(event,e,provider)
        run,_=api.request('GET','/repos/'+REGISTRY[r]+'/actions/runs/'+d['run'])
        refs=run.get('referenced_workflows') or []
        require(str(run['id'])==d['run'] and run['path']=='.github/workflows/mc01-controlled-receipt.yml'
                and run['event']=='release' and run['run_attempt']==1 and run['status']=='in_progress'
                and str(run['repository']['id'])==str(run['head_repository']['id'])==r
                and run['actor']['id']==run['triggering_actor']['id']==OWNER and run['head_sha']==d['target']
                and len(refs)==1 and oid(refs[0]['sha'])
                and refs[0]['path']=='BeerBelgio/Digital-EcoSystem/.github/workflows/mc01-controlled-receipt-v1.yml@'+refs[0]['sha'],
                'original owner receipt run')
        print(OWNER_RELEASE_LABEL+' '+json.dumps(d,sort_keys=True,separators=(',',':')),flush=True)
        return
    _,files=public_checkpoint(api);base,s=compatibility(files)
    if s is None:print('MC01_MILESTONE_NOT_ENROLLED_NO_CREDIT');return
    key=request_key(r,str(event['release']['id']));j=s['journal']
    if key not in j['intents']:
        print('MC01_MILESTONE_ALTERNATIVE_NO_CREDIT');return
    item=j['intents'][key];c=item['origin']['config'];require(item['attempt'] is not None,'no durable attempt')
    # The source job verifies original event/run plus caller/ref binding. Central
    # read-only recovery independently re-reads this original successful log.
    run,_=api.request('GET','/repos/'+REGISTRY[r]+'/actions/runs/'+e['GITHUB_RUN_ID'])
    refs=run.get('referenced_workflows') or []
    require(str(run['id'])==e['GITHUB_RUN_ID'] and str(run['workflow_id'])==c['receipt_workflow'] and run['path']==c['receipt_caller'] and run['event']=='release' and run['run_attempt']==1
            and str(run['repository']['id'])==str(run['head_repository']['id'])==r and run['head_sha']==e['GITHUB_SHA']
            and run['actor']['id']==run['triggering_actor']['id']==c['executor'] and run['status']=='in_progress' and len(refs)==1
            and refs[0]['sha']==c['receipt_ref'] and refs[0]['path']=='BeerBelgio/Digital-EcoSystem/'+c['receipt_reusable']+'@'+c['receipt_ref'],'receipt native run')
    require(subprocess.check_output(['/usr/bin/git','rev-parse','HEAD'],text=True,timeout=20).strip()==c['workflow_sha'] and subprocess.check_output(['/usr/bin/git','diff','--name-only','HEAD'],timeout=20)==b'','receipt provider checkout')
    label,out=source_event(event,dict(e,observed_at=now()),c,pin(c),j);require(label==MILESTONE_RECEIPT,'original milestone receipt')
    print(label+' '+json.dumps(out,sort_keys=True,separators=(',',':')),flush=True)


def main():
    require(len(sys.argv)==2 and sys.argv[1] in ('authorize_preflight','authorize','publish','receipt'),'explicit entrypoint')
    event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());globals()[sys.argv[1]](event,os.environ)

if __name__=='__main__':main()
