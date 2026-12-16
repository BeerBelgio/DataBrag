"""Source readback and native receipt primitives imported from the M3 pin. No workflow installed."""
import http.client,json,re,ssl
from copy import deepcopy
from urllib.parse import quote
from mc01_candidate import OWNER,checked,require,oid,native_id,pin,utc
from mc01_adapters import LOCATORS
from mc01_rb_intents import TAG,draft_checked,request_key,milestone_config,initial_prerelease,MILESTONE_AUTH,MILESTONE_RECEIPT
from mc01_rb_pilot_scope import source_locator,control_identity

class Api:
    def __init__(self,token,*,exchange=None,budget=150,read_only=False):
        require(isinstance(token,str) and re.fullmatch(r'[A-Za-z0-9_\-.]+',token),'explicit credential')
        self.token=token;self.exchange=exchange or self._https;self.budget=budget;self.requests=0;self.read_only=read_only
    def _https(self,method,path,headers,data):
        c=http.client.HTTPSConnection('api.github.com',443,timeout=20,context=ssl.create_default_context())
        try:
            c.request(method,path,body=data,headers=headers);r=c.getresponse()
            raw=r.read(8*1024*1024+1);require(len(raw)<=8*1024*1024,'response cap')
            return r.status,dict(r.getheaders()),raw
        finally:c.close()
    def request(self,method,path,payload=None,*,allow_missing=False):
        require(method in ('GET','PATCH') and path.startswith('/') and not path.startswith('//') and
                not any(x in path for x in ('\r','\n','#','\\')) and self.requests<self.budget,'request guard')
        if method=='PATCH':
            require(not self.read_only,'read-only source credential')
            require(re.fullmatch(r'/repos/BeerBelgio/[A-Za-z0-9_.-]+/releases/[1-9][0-9]*',path) and
                    type(payload) is dict and set(payload)=={'draft','tag_name','target_commitish'} and payload['draft'] is False and
                    isinstance(payload['tag_name'],str) and TAG.fullmatch(payload['tag_name']) and oid(payload['target_commitish']),'PATCH allowlist')
        else:require(payload is None,'GET body')
        self.requests+=1
        h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'DataBrag-MC01-R1','Authorization':'Bearer '+self.token,'Accept-Encoding':'identity'}
        data=None if payload is None else json.dumps(payload,separators=(',',':')).encode()
        if data is not None:h['Content-Type']='application/json'
        status,headers,raw=self.exchange(method,path,h,data)
        require(len(raw)<=8*1024*1024,'response cap')
        if status==404 and method=='GET' and allow_missing:return None,headers
        require(status==200,'GitHub request failed/ambiguous; no retry')
        from recovery_workflow import unique
        result=json.loads(raw,object_pairs_hook=unique)
        return result,headers

class Source:
    def __init__(self,api,repo,config=None):
        self.config=config or dict(repository=repo);require(self.config['repository']==repo,'source config')
        from mc01_milestones import REGISTRY
        require(repo in (REGISTRY if milestone_config(self.config) else LOCATORS),'registered production source')
        self.locator=source_locator(self.config);self.api=api;self.repo=repo;self.base='/repos/'+self.locator
    def get(self,path,**kw):return self.api.request('GET',self.base+path,**kw)[0]
    def guard(self):
        x=self.get('');require(str(x['id'])==self.repo and x['full_name']==self.locator and x['archived'] is False and x['private'] is False and x['default_branch']=='main','repository identity')
        return True
    def pages(self,path):
        from adapters import next_page
        out=[];seen=set()
        for p in range(1,21):
            suffix=path+'?per_page=100&page='+str(p)
            rows,h=self.api.request('GET',self.base+suffix)
            require(type(rows) is list and len(rows)<=100,'page shape')
            for x in rows:
                k=x['id'];require(type(k) is int and k>0 and k not in seen,'page identity');seen.add(k);out.append(x)
            more=next_page(next((v for k,v in h.items() if k.lower()=='link'),''),self.base+path,{'per_page':100,'page':p},self.repo)
            if not more:return out
        raise ValueError('pagination cap')
    def target(self,tag,raw_target):
        require(TAG.fullmatch(tag) and (raw_target=='main' or oid(raw_target)),'draft target must be main or exact SHA')
        ref=self.get('/git/ref/tags/'+quote(tag,safe=''),allow_missing=True)
        if ref is not None:
            require(ref['ref']=='refs/tags/'+tag,'tag identity')
            obj=ref['object'];seen=set()
            while obj['type']=='tag':
                sha=obj['sha'];require(oid(sha) and sha not in seen and len(seen)<8,'annotated tag chain');seen.add(sha)
                row=self.get('/git/tags/'+sha);require(row['sha']==sha,'annotated tag identity');obj=row['object']
            require(obj['type']=='commit' and oid(obj['sha']),'tag target')
            target=obj['sha']
            if oid(raw_target):require(target==raw_target,'draft/tag target mismatch')
        elif raw_target=='main':
            ref=self.get('/git/ref/heads/main');require(ref['ref']=='refs/heads/main' and ref['object']['type']=='commit','main ref');target=ref['object']['sha']
        else:target=raw_target
        require(oid(target),'exact target')
        c=self.get('/commits/'+target);require(c['sha']==target,'target commit')
        head=self.get('/git/ref/heads/main')['object']['sha'];require(oid(head),'head')
        if target!=head:
            m=self.get('/compare/'+target+'...'+head)
            require(m['status']=='ahead' and m['behind_by']==0 and m['base_commit']['sha']==m['merge_base_commit']['sha']==target,'target lineage')
        return target
    def _draft(self,d):
        require(native_id(d),'draft ID')
        x=self.get('/releases/'+d);require(str(x['id'])==d and x['draft'] is True and (type(x['prerelease']) is bool if milestone_config(self.config) else x['prerelease'] is False) and x['published_at'] is None,'not stable draft')
        tag=x['tag_name'];target=self.target(tag,x['target_commitish'])
        assets=self.pages('/releases/'+d+'/assets')
        require(all(a['state']=='uploaded' and isinstance(a.get('digest'),str) and re.fullmatch(r'sha256:[a-f0-9]{64}',a['digest']) for a in assets),'asset bytes not bound')
        require(all(str(y['id'])==d or y['tag_name']!=tag for y in self.pages('/releases')),'tag reserved by another release')
        return dict(id=x['id'],tag_name=tag,target_commitish=target,raw_target=x['target_commitish'],draft=True,prerelease=x['prerelease'],published_at=None,
                    name=x['name'],body=x['body'],assets=[{k:a.get(k) for k in ('id','name','size','digest','state','label','content_type')} for a in sorted(assets,key=lambda a:a['id'])])
    def draft(self,d):
        self.guard();a=self._draft(d);b=self._draft(d);require(a==b and self.guard(),'draft drift');return a
    def published_digest(self,d,a):
        x=self.get('/releases/'+d)
        require(str(x['id'])==d and x['draft'] is False and (x['prerelease'] is initial_prerelease(a) or (a.get('schema')==MILESTONE_AUTH and initial_prerelease(a) and x['prerelease'] is False)) and x['tag_name']==a['tag'] and x['published_at'],'published readback')
        require(self.get('/git/ref/tags/'+a['tag']) is not None and self.target(a['tag'],a['target'])==a['target'],'published tag target')
        assets=self.pages('/releases/'+d+'/assets')
        return release_content_digest(x,assets,a)
def release_content_digest(row,assets,a):
    require(str(row['id'])==a['draft'] and row['tag_name']==a['tag'] and 'name' in row and 'body' in row and type(assets) is list and all(x['state']=='uploaded' and isinstance(x.get('digest'),str) and re.fullmatch(r'sha256:[a-f0-9]{64}',x['digest']) for x in assets),'published content binding')
    d=dict(id=row['id'],tag_name=row['tag_name'],target_commitish=a['target'],draft=True,prerelease=initial_prerelease(a),published_at=None,name=row['name'],body=row['body'],assets=assets)
    return draft_checked(d,a)

def owner_receipt(event,source,run,workflow_id,sha,actor,at):
    require(event['sender']['id']==actor==OWNER and str(event['repository']['id'])==control_identity(source.config)[0] and oid(sha) and native_id(run) and native_id(workflow_id),'owner event')
    inputs=event['inputs'];fields={'source','draft_tag'}|({'operation'} if milestone_config(source.config) else set())
    require(set(inputs)==fields and inputs['source']==source.locator and TAG.fullmatch(inputs['draft_tag']) and inputs.get('operation','PUBLISH') in ('PUBLISH','CANCEL'),'dispatch inputs')
    rows=source.pages('/releases');matches=[x for x in rows if x['draft'] is True and (type(x['prerelease']) is bool if milestone_config(source.config) else x['prerelease'] is False) and x['tag_name']==inputs['draft_tag']]
    require(len(matches)==1,'unique draft tag')
    d=source.draft(str(matches[0]['id']));require(d['tag_name']==inputs['draft_tag'],'draft tag drift');a=dict(schema='mc01-rb-owner-dispatch/1',repository=source.repo,draft=str(d['id']),tag=d['tag_name'],target=d['target_commitish'],
        actor=actor,triggering_actor=actor,event='workflow_dispatch',attempt=1,run=run,workflow_id=workflow_id,workflow_sha=sha,at=at,operation='PUBLISH')
    if milestone_config(source.config):a.update(schema=MILESTONE_AUTH,prerelease=d['prerelease'],operation=inputs['operation'])
    a['draft_digest']=draft_checked(d,a);return a

def release_receipt(event,j,run,sha,actor,at):
    require(event['action']=='published' and event['sender']['id']==actor and native_id(run) and oid(sha),'native release event')
    r=str(event['repository']['id']);row=event['release'];d=str(row['id'])
    i=j['intents'][request_key(r,d)];a=i['origin']['authorization'];c=i['origin']['config']
    require(event['repository']['full_name']==source_locator(c) and actor==c['executor'] and i['attempt'] is not None and
            i['resolution'] is None and request_key(r,d) not in j['conflicts'] and row['draft'] is False and row['prerelease'] is initial_prerelease(a) and
            row['tag_name']==a['tag'] and sha==a['target'] and utc(i['attempt']['at'])<=utc(row['published_at'])<=utc(at),'release intent binding')
    out=dict(schema='DES_RECOVERY_RELEASE_CONTROLLED_V1',intent=i['origin_pin'],repository=r,release=d,tag=a['tag'],target=sha,
                published_at=row['published_at'],executor=actor,run=run,attempt=1)
    if milestone_config(c):out.update(schema=MILESTONE_RECEIPT,prerelease=a['prerelease'])
    if 'draft_digest' in a:
        require(release_content_digest(row,row['assets'],a)==a['draft_digest'],'original published content drift')
        out['draft_digest']=a['draft_digest']
    return out


# R2 scoped draft visibility: the ordinary reader cannot see private drafts.
# Bind the exceptional capability to exactly one registered source, never Intake/recovery.
INDEX_DRAFT_REPOSITORY='1383674086'
INDEX_DRAFT_LOCATOR='BeerBelgio/index-html'

class MilestoneDraftApi(Api):
    """GET-only application facade over a repository-scoped App token.

    This is not a reduction of the underlying GitHub token permissions. The
    protected publisher workflow and pinned code remain the trust boundary.
    """
    def __init__(self,token,repository,*,exchange=None,budget=150):
        from mc01_milestones import REGISTRY
        require(repository in REGISTRY,'registered draft source')
        self.repository=repository;self.locator=REGISTRY[repository]
        super().__init__(token,exchange=exchange,budget=budget,read_only=True)
        granted,_=self.request('GET','/installation/repositories?per_page=100&page=1')
        require(type(granted['total_count']) is int and granted['total_count']==1
                and [(str(x['id']),x['full_name']) for x in granted['repositories']]==
                [(self.repository,self.locator)],'exclusive '+('INDEX' if repository==INDEX_DRAFT_REPOSITORY else 'milestone')+' draft token')

    def request(self,method,path,payload=None,*,allow_missing=False):
        base='/repos/'+self.locator
        suffix=path[len(base):] if path.startswith(base) else None
        allowed=path=='/installation/repositories?per_page=100&page=1' or (
            suffix is not None and (suffix=='' or re.fullmatch(
                r'/(?:releases(?:/[1-9][0-9]*)?|commits/[a-f0-9]{40}|git/ref/heads/main|git/ref/tags/[A-Za-z0-9_.%~-]+|git/tags/[a-f0-9]{40}|compare/[a-f0-9]{40}\.\.\.[a-f0-9]{40})|'
                r'/releases(?:/[1-9][0-9]*/assets)?\?per_page=100&page=(?:[1-9]|1[0-9]|20)',suffix)))
        require(method=='GET' and payload is None and allowed,'milestone draft GET allowlist')
        return super().request(method,path,payload,allow_missing=allow_missing)


class MilestoneDraftSource(Source):
    def __init__(self,api,repo,config):
        require(type(api) in (MilestoneDraftApi,IndexDraftApi) and api.repository==repo
                and milestone_config(config),'milestone draft source scope')
        super().__init__(api,repo,config)

    def draft(self,d):
        row=super().draft(d)
        require(row['raw_target']==row['target_commitish'] and
                self.get('/git/ref/tags/'+quote(row['tag_name'],safe=''),allow_missing=True) is None and
                self.get('/git/ref/heads/main')['object']['sha']==row['target_commitish'],
                'fresh '+('INDEX' if self.repo==INDEX_DRAFT_REPOSITORY else 'milestone')+' draft target and absent tag')
        return row


# Compatibility for the frozen historical INDEX probe. Both wrappers use the
# same implementation; new production routing uses the general facade.
class IndexDraftApi(MilestoneDraftApi):
    def __init__(self,token,*,exchange=None,budget=150):
        super().__init__(token,INDEX_DRAFT_REPOSITORY,exchange=exchange,budget=budget)


class IndexDraftSource(MilestoneDraftSource):
    def __init__(self,api,repo,config):
        require(type(api) is IndexDraftApi and repo==INDEX_DRAFT_REPOSITORY,
                'INDEX draft source scope')
        super().__init__(api,repo,config)


class OriginalProofs:
    """Read-only original job artifacts. Control/custody and source read credentials stay separate."""
    def __init__(self, source_api, source_credential, central_api, central_credential, transport, *, draft_api=None, index_draft_api=None):
        require(source_api.read_only and central_api.read_only,'proof readers')
        self.source_api=source_api
        self.central_api=central_api
        self.source_credential=source_credential
        self.central_credential=central_credential
        self.transport=transport
        require(draft_api is None or index_draft_api is None,'one draft facade')
        require(index_draft_api is None or type(index_draft_api) is IndexDraftApi,
                'explicit INDEX draft facade')
        require(draft_api is None or type(draft_api) is MilestoneDraftApi,
                'explicit milestone draft facade')
        self.draft_api=draft_api
        self.index_draft_api=index_draft_api

    @staticmethod
    def _blob(api,repo,ref,path):
        import base64,hashlib
        require(oid(ref) and path in ('.github/workflows/mc01-controlled-receipt.yml',
            '.github/workflows/mc01-controlled-receipt-v1.yml','.github/workflows/mc01-controlled-publish.yml'),'pinned workflow')
        obj,_=api.request('GET','/repos/'+repo+'/contents/'+path+'?ref='+ref)
        data=base64.b64decode(obj['content'])
        require(obj['type']=='file' and obj['path']==path and hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==obj['sha'],'original workflow blob')
        return data

    def source_ready(self,c):
        from hashlib import sha256
        from mc01_rb_authorization import PATH
        source=Source(self.source_api,c['repository'],c)
        source.guard()
        central='/repos/BeerBelgio/DataBrag'
        jobs=((self.central_api,central,c['workflow_id'],PATH),
              (self.source_api,source.base,c['receipt_workflow'],c['receipt_caller']))
        for api,base,wid,path in jobs:
            w,_=api.request('GET',base+'/actions/workflows/'+wid)
            require(str(w['id'])==wid and w['state']=='active' and w['path']==path,'native workflow unavailable')
        head=source.get('/git/ref/heads/main')['object']['sha']
        require(sha256(self._blob(self.source_api,source.locator,head,c['receipt_caller'])).hexdigest()==c['receipt_caller_sha256']
                and sha256(self.read_blob(c['receipt_ref'],c['receipt_reusable'])).hexdigest()==c['receipt_verifier']
                and sha256(self.read_blob(c['workflow_sha'],PATH)).hexdigest()==c['dispatch_workflow_sha256'],
                'producer bytes drift')
        return source.get('/git/ref/heads/main')['object']['sha']==head

    def read_blob(self,ref,path):
        repo='BeerBelgio/DataBrag' if path.endswith('/mc01-controlled-publish.yml') else 'BeerBelgio/Digital-EcoSystem'
        return self._blob(self.central_api,repo,ref,path)

    def read_source_blob(self,adapter,ref,path):
        return self._blob(self.source_api,adapter.name,ref,path)

    def read_receipt(self,adapter,job,label):
        from recovery_workflow import preserved_receipt
        from mc01_rb_authorization import LABEL
        token=self.central_credential if label==LABEL else self.source_credential
        return preserved_receipt(adapter,job,label,job_token=token)

    def draft(self,r,d,config=None):
        if self.draft_api is not None:
            return MilestoneDraftSource(self.draft_api,r,config).draft(d)
        if self.index_draft_api is not None:
            return IndexDraftSource(self.index_draft_api,r,config).draft(d)
        return Source(self.source_api,r,config).draft(d)

    def authorization(self,run,c,cp,at):
        from adapters import Adapter
        from mc01_rb_authorization import acquire
        from mc01_release_transport import ReleaseRest
        name='BeerBelgio/DataBrag'
        port=ReleaseRest([name],budget=50,api_version='2022-11-28',live=True,token=lambda:self.central_credential)
        return acquire(Adapter(port,'1471968926',name),run,c,cp,self,at)

    def original(self,item,at):
        from adapters import Adapter
        from mc01_rb_native import acquire
        r=item['origin']['authorization']['repository']
        cfg=item['origin']['config']
        native=acquire(Adapter(self.transport,r,source_locator(cfg),max_pages=20),item,self,at)
        if native is not None:
            from mc01_rb_native import NativeConflict
            auth=item['origin']['authorization']
            if Source(self.source_api,r,cfg).published_digest(auth['draft'],auth)!=auth['draft_digest']:
                raise NativeConflict('published content drift')
        return native

class SourcePublisher:
    """One-use capability for a future gated publisher. Never constructed by intake/recovery."""
    def __init__(self,api,repository,config=None):
        require(not api.read_only,'source publisher scope')
        self.source=Source(api,repository,config)
        self.used=False

    def publish(self,r,auth,expected,final_guard):
        src=self.source
        require(not self.used and r==src.repo and auth['repository']==r,'one source one attempt')
        granted,_=src.api.request('GET','/installation/repositories?per_page=100&page=1')
        require(granted['total_count']==1 and [str(x['id']) for x in granted['repositories']]==[r],'exclusive token target')
        d=auth['draft'];tag=auth['tag'];target=auth['target']
        row=src.draft(d)
        require(row['raw_target']==target and draft_checked(row,auth)==auth['draft_digest']==expected,'content drift')
        require(src.get('/git/ref/tags/'+quote(tag,safe=''),allow_missing=True) is None and src.get('/git/ref/heads/main')['object']['sha']==target,'fresh tag and exact target')
        final_guard()
        self.used=True
        reply,_=src.api.request('PATCH',src.base+'/releases/'+d,dict(draft=False,tag_name=tag,target_commitish=target))
        require(str(reply['id'])==d and reply['draft'] is False and src.published_digest(d,auth)==expected,'ambiguous publication')

def source_event(event, context, config, config_pin, journal):
    """Output of the future pinned source receipt job. Alternative publications carry no credit."""
    from mc01_rb_intents import productive_config,validate
    checked(config,config_pin)
    require(productive_config(config) and context['GITHUB_EVENT_NAME']=='release'
            and context['GITHUB_RUN_ATTEMPT']=='1' and event['action']=='published'
            and str(event['repository']['id'])==context['GITHUB_REPOSITORY_ID']==config['repository']
            and context['GITHUB_REPOSITORY']==event['repository']['full_name']==source_locator(config),
            'native source identity')
    actor=int(context['GITHUB_ACTOR_ID'])
    require(actor==event['sender']['id'],'event sender')
    require(context['GITHUB_REF']=='refs/tags/'+event['release']['tag_name'],'native tag ref')
    validate(journal)
    require('pilot_seal' not in journal,'productive journal required')
    row=event['release'];key=request_key(config['repository'],str(row['id']))
    if key not in journal['intents']:
        from mc01_rb_b2 import reserved,observation
        require(actor!=config['executor'] and all(a['tag']!=row['tag_name'] for a in reserved(journal,config['repository'])),
                'unreserved publisher or reserved tag interference')
        if milestone_config(config):return 'OBSERVED_NO_CREDIT',None
        if row['prerelease']:return 'OUTSIDE_STABLE_DOMAIN',None
        return 'OBSERVED_NO_CREDIT',observation(config['repository'],row)
    item=journal['intents'][key]
    require(item['origin']['config_pin']==config_pin,'productive source config')
    return (MILESTONE_RECEIPT if milestone_config(config) else 'DES_RECOVERY_RELEASE_CONTROLLED_V1'),release_receipt(event,journal,context['GITHUB_RUN_ID'],
                     context['GITHUB_SHA'],actor,context['observed_at'])
