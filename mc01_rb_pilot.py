"""Installable entrypoint for an explicitly authorized future pilot.
No default config, no secret fallback, no production ref or source enrollment.
The only mutating command is publish, guarded by exact gate and original run.
"""
import base64,hashlib,json,os,sys
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from adapters import Adapter
from mc01_candidate import OWNER,checked,require,pin,utc,oid,digest
from mc01_adapters import LOCATORS
from mc01_rb_authorization import acquire as acquire_owner, LABEL as OWNER_LABEL
from mc01_rb_native import acquire as acquire_native, LABEL as RELEASE_LABEL
from mc01_rb_intents import dispatch,request_key
from mc01_rb_state import authorize,read_rb,reconcile
from mc01_rb_publisher import Api,Source,owner_receipt,classify_release_event
from mc01_rb_pilot_storage import PilotStorage,REF,workspace,PUBLISH,RECOVER
from mc01_rb_pilot_scope import CUSTODY,SANDBOX,source_locator,control_identity,require_seal
from mc01_rb_recover import recover
from mc01_release_transport import ReleaseRest
from mc01_recovery import STATE,SNAPSHOT
from recovery_workflow import preserved_receipt
from mc01_probe import parse

CENTRAL='BeerBelgio/DataBrag';DES='BeerBelgio/Digital-EcoSystem'
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def ev():return parse(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
def emit(label,obj):print(label+' '+json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True),flush=True)
def blob(api,repo,ref,path):
    require(oid(ref) and repo in (CENTRAL,DES,CUSTODY,SANDBOX,*LOCATORS.values()) and not any(x in path for x in ('..','?','#','\\')),'blob scope')
    row,_=api.request('GET','/repos/'+repo+'/contents/'+path+'?ref='+ref)
    require(row['type']=='file' and row['path']==path and row['encoding']=='base64','blob shape')
    b=base64.b64decode(''.join(row['content'].split()),validate=True)
    require(len(b)==row['size'] and hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()==row['sha'],'blob identity')
    return b
class Proofs:
    def __init__(self,central_token,source_token=None,control=CUSTODY):self.central=Api(central_token,read_only=True);self.ct=central_token;self.st=source_token;self.control=control
    def read_blob(self,ref,path):
        return blob(self.central,self.control if path==PUBLISH else DES,ref,path)
    def read_source_blob(self,a,ref,path):return blob(Api(self.st,read_only=True),a.name,ref,path)
    def read_receipt(self,a,j,label):
        token=self.ct if a.name==self.control else self.st
        require(bool(token),'proof read credential')
        old=os.environ.get('GH_TOKEN');os.environ['GH_TOKEN']=token
        try:return preserved_receipt(a,j,label)
        finally:
            if old is None:os.environ.pop('GH_TOKEN',None)
            else:os.environ['GH_TOKEN']=old

def config(recovery=False):
    g=parse(os.environ['MC01_RB_PILOT_GATE']);gp=os.environ['MC01_RB_PILOT_GATE_PIN'];checked(g,gp)
    b=parse(os.environ['MC01_RB_PILOT_BUNDLE']);checked(b,g['bundle_pin']);c=b['config'];cp=g['config_pin'];checked(c,cp)
    r,name=control_identity(c)
    require(name==CUSTODY and g['control_repository']==r and g['control_locator']==name and
            g['scope']=='AUTHENTIC_PILOT_ONLY' and g['storage_ref']==REF and g['workflow_sha']==c['workflow_sha']==os.environ['GITHUB_SHA'] and
            os.environ['GITHUB_REPOSITORY_ID']==r and os.environ['GITHUB_REPOSITORY']==name and os.environ['GITHUB_REF']=='refs/heads/main' and
            os.environ['GITHUB_RUN_ATTEMPT']=='1' and digest(c['receipt_caller_sha256']) and oid(g['target']),'pilot gate')
    wf=os.environ['GITHUB_WORKFLOW_REF'];event=os.environ['GITHUB_EVENT_NAME']
    if recovery:
        require(utc(c['start'])<=utc(now())<utc(g['recover_until']) and
                ((wf==name+'/'+RECOVER+'@refs/heads/main' and event in ('schedule','workflow_dispatch')) or
                 (wf==name+'/'+PUBLISH+'@refs/heads/main' and event=='workflow_dispatch' and os.environ['GITHUB_ACTOR_ID']==str(OWNER))),'recovery gate')
    else:
        require(wf==name+'/'+PUBLISH+'@refs/heads/main' and event=='workflow_dispatch' and os.environ['GITHUB_ACTOR_ID']==str(OWNER) and
                utc(c['start'])<=utc(now())<utc(c['expires']) and ev()['inputs']=={'source':source_locator(c),'draft_tag':g['draft_tag']},'publication gate')
    checked(b['scope'],c['scope_pin']);checked(b['bootstrap'],c['bootstrap_pin']);require(pin(sorted(b['denied']))==c['denied_pin'],'pilot historical binding')
    return g,gp,b,c,cp

def source_port(c,write=False):
    token=os.environ['RB_SOURCE_TOKEN' if write else 'RB_SOURCE_READ_TOKEN'];api=Api(token,budget=300,read_only=not write)
    if write:
        installed,_=api.request('GET','/installation/repositories?per_page=100&page=1')
        require(installed['total_count']==1 and len(installed['repositories'])==1 and str(installed['repositories'][0]['id'])==c['repository'],'source installation scope')
    source=Source(api,c['repository'],c);source.guard();return source
class Port:
    scope='ISOLATED_ONLY'
    def __init__(self,source,store,c,cp,proofs):
        self.source=source;self.store=store;self.c=c;self.cp=cp;self.proofs=proofs
        r,name=control_identity(c)
        self.auth_adapter=Adapter(ReleaseRest([name],budget=50,api_version='2022-11-28',live=True,token=lambda:proofs.ct,min_remaining=50),r,name)
        self.sent=False
    def control_ready(self,r,cp):
        return self.store.check() and r==self.c['repository'] and cp==self.cp and self.source.guard()
    def draft(self,r,d):
        require(r==self.c['repository'],'source scope');return self.source.draft(d)
    def authorization(self,run,c,cp,at):
        require(c==self.c and cp==self.cp,'owner config')
        return acquire_owner(self.auth_adapter,run,c,cp,self.proofs,at)
    def publish(self,r,d,tag,target,intent):
        require(not self.sent,'one-shot publisher');self.sent=True
        return self.source.publish(self.store,r,d,tag,target,intent)
    def original(self,i,at):
        a=Adapter(ReleaseRest([self.source.base.removeprefix('/repos/')],budget=100,api_version='2022-11-28',live=True,token=lambda:self.proofs.st,min_remaining=50),
                  self.c['repository'],self.source.locator,max_pages=20)
        return acquire_native(a,i,self.proofs,at)

def run_authorize():
    g,gp,b,c,cp=config();source=source_port(c)
    a=owner_receipt(ev(),source,os.environ['GITHUB_RUN_ID'],c['workflow_id'],os.environ['GITHUB_SHA'],int(os.environ['GITHUB_ACTOR_ID']),now())
    require(a['draft']==g['draft_id'] and a['target']==g['target'],'one pilot draft scope')
    emit(OWNER_LABEL,a)

def run_publish():
    g,gp,b,c,cp=config();source=source_port(c,write=True)
    token=os.environ['RB_STORAGE_TOKEN'];proofs=Proofs(os.environ['RB_READ_TOKEN'],os.environ['RB_SOURCE_TOKEN'])
    with workspace(proofs.central,token,g) as (work,url,git):
        store=PilotStorage(work,url,git,REF,(STATE,SNAPSHOT),gate=g,gate_pin=gp)
        tip,files=store.current();require(tip is not None,'pilot checkpoint not prepared')
        _,_,j=read_rb(files);port=Port(source,store,c,cp,proofs);run=os.environ['GITHUB_RUN_ID'];a=port.authorization(run,c,cp,now())
        require(a.get('draft_digest') and a['tag']==ev()['inputs']['draft_tag'] and a['draft']==g['draft_id'] and a['target']==g['target'],'exact owner draft authorization')
        head,k=authorize(store,a,pin(a),c,cp,port,now(),b['scope'],b['bootstrap'],b['denied'])
        print('RB_PILOT_INTENT_PERSISTED '+head,flush=True)
        result=dispatch(store,k,port,now());print('RB_PILOT_DISPATCH '+result,flush=True)

class ReadPort:
    scope='ISOLATED_ONLY'
    def __init__(self,source,proofs):
        require(source.api.read_only,'read-only source API');self.source=source;self.proofs=proofs
    def original(self,i,at):
        a=Adapter(ReleaseRest([self.source.locator],budget=100,api_version='2022-11-28',live=True,token=lambda:self.proofs.st,min_remaining=50),
                  self.source.repo,self.source.locator,max_pages=20)
        return acquire_native(a,i,self.proofs,at)

def run_reconcile():
    # Works after cancellation of the entire original workflow, using the
    # stored original grant. No reliance on current run ID as authorization.
    import time
    g,gp,b,c,cp=config(recovery=True);source=source_port(c)
    proofs=Proofs(os.environ['RB_READ_TOKEN'],os.environ['RB_SOURCE_READ_TOKEN'])
    with workspace(proofs.central,os.environ['RB_STORAGE_TOKEN'],g) as (work,url,git):
        store=PilotStorage(work,url,git,REF,(STATE,SNAPSHOT),gate=g,gate_pin=gp)
        port=ReadPort(source,proofs)
        for _ in range(8):
            head,status=recover(store,g,c,cp,port,now())
            print('RB_PILOT_RECOVERY '+status+' '+head,flush=True)
            if status!='HOLD_UNRESOLVED':return
            time.sleep(10)
        raise ValueError('pilot remains HOLD; next independent recovery scan')

def run_receipt():
    require(os.environ['GITHUB_EVENT_NAME']=='release' and os.environ['GITHUB_RUN_ATTEMPT']=='1','native release job')
    # Source receipt has only a read token. The journal ref is fixed, not a
    # workflow input. Read from exact commit and verify current ref twice.
    api=Api(os.environ['RB_READ_TOKEN'],read_only=True)
    c=parse(os.environ['RB_PILOT_SOURCE_CONFIG']);cp=os.environ['RB_PILOT_SOURCE_CONFIG_PIN'];checked(c,cp)
    require(control_identity(c)[1]==CUSTODY,'receipt custody identity')
    row,_=api.request('GET','/repos/'+CUSTODY);require(str(row['id'])==c['control_repository'] and row['full_name']==CUSTODY,'receipt custody repository')
    def tip():
        r,_=api.request('GET','/repos/'+CUSTODY+'/git/ref/heads/'+REF.rsplit('/',1)[1])
        require(r['ref']==REF and r['object']['type']=='commit' and oid(r['object']['sha']),'pilot receipt storage ref');return r['object']['sha']
    h=tip();files={p:blob(api,CUSTODY,h,p) for p in (STATE,SNAPSHOT)};_,_,j=read_rb(files)
    require(tip()==h,'pilot journal drift');require_seal(j,c,cp)
    event=ev();require(str(event['repository']['id'])==os.environ['GITHUB_REPOSITORY_ID'],'source event ID')
    label,obj=classify_release_event(event,j,os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_SHA'],int(os.environ['GITHUB_ACTOR_ID']),now(),int(os.environ['RB_EXPECTED_EXECUTOR_ID']),config=c)
    emit(label,obj)
if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('authorize','publish','reconcile','receipt'),'explicit pilot command')
    {'authorize':run_authorize,'publish':run_publish,'reconcile':run_reconcile,'receipt':run_receipt}[sys.argv[1]]()
