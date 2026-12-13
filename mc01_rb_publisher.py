"""Exact draft acquisition and one PATCH publisher; no CLI, no default token.
Only called after the existing RB intent/attempt CAS under the pilot gate.
The HTTP transport is fixed to api.github.com, bounded, and never retries.
"""
import http.client,json,re,ssl
from copy import deepcopy
from urllib.parse import quote
from mc01_candidate import OWNER,checked,require,oid,native_id,pin,utc
from mc01_adapters import LOCATORS
from mc01_rb_intents import TAG,draft_checked,request_key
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
                    set(payload)=={'draft','target_commitish'} and payload['draft'] is False and oid(payload['target_commitish']),'PATCH allowlist')
        else:require(payload is None,'GET body')
        self.requests+=1
        h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'DataBrag-MC01-RB-pilot','Authorization':'Bearer '+self.token,'Accept-Encoding':'identity'}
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
        x=self.get('/releases/'+d);require(str(x['id'])==d and x['draft'] is True and x['prerelease'] is False and x['published_at'] is None,'not stable draft')
        tag=x['tag_name'];target=self.target(tag,x['target_commitish'])
        assets=self.pages('/releases/'+d+'/assets')
        require(all(a['state']=='uploaded' and isinstance(a.get('digest'),str) and re.fullmatch(r'sha256:[a-f0-9]{64}',a['digest']) for a in assets),'asset bytes not bound')
        require(all(str(y['id'])==d or y['tag_name']!=tag for y in self.pages('/releases')),'tag reserved by another release')
        return dict(id=x['id'],tag_name=tag,target_commitish=target,raw_target=x['target_commitish'],draft=True,prerelease=False,published_at=None,
                    name=x['name'],body=x['body'],assets=[{k:a.get(k) for k in ('id','name','size','digest','state','label','content_type')} for a in sorted(assets,key=lambda a:a['id'])])
    def draft(self,d):
        self.guard();a=self._draft(d);b=self._draft(d);require(a==b and self.guard(),'draft drift');return a
    def published_digest(self,d,a):
        x=self.get('/releases/'+d)
        require(str(x['id'])==d and x['draft'] is False and x['prerelease'] is False and x['tag_name']==a['tag'] and x['published_at'],'published readback')
        require(self.get('/git/ref/tags/'+a['tag']) is not None and self.target(a['tag'],a['target'])==a['target'],'published tag target')
        assets=self.pages('/releases/'+d+'/assets')
        return release_content_digest(x,assets,a)
    def publish(self,storage,r,d,tag,target,intent):
        from mc01_rb_pilot_storage import PilotStorage
        from mc01_rb_state import read_rb,require_sealed
        require(type(storage) is PilotStorage and storage.check_publish() and r==self.repo,'publisher not authorized outside pilot')
        head,files=storage.current();inner,_,j=read_rb(files);i=j['intents'][request_key(r,d)]
        a=i['origin']['authorization'];require(i['origin_pin']==intent and i['attempt'] is not None and i['resolution'] is None and
            request_key(r,d) not in j['conflicts'] and a['tag']==tag and a['target']==target and a.get('draft_digest')==i['origin']['draft_digest'],'intent/attempt binding')
        require(storage.gate['config_pin']==i['origin']['config_pin'] and storage.gate['draft_id']==d and storage.gate['draft_tag']==tag and storage.gate['target']==target,'pilot exact request gate')
        require_sealed(inner,i['origin']['config'],j)
        require(draft_checked(self.draft(d),a)==i['origin']['draft_digest'] and storage.head()==head,'prepublication readback drift')
        # No retry, redirect, title/body/asset modification or alternate create.
        result,_=self.api.request('PATCH',self.base+'/releases/'+d,dict(draft=False,target_commitish=target))
        require(str(result['id'])==d and result['tag_name']==tag and result['draft'] is False and result['prerelease'] is False and result['published_at'],'ambiguous publication result')
        require(self.published_digest(d,a)==a['draft_digest'],'published draft bytes drift')
        return result

def release_content_digest(row,assets,a):
    require(str(row['id'])==a['draft'] and row['tag_name']==a['tag'] and 'name' in row and 'body' in row and type(assets) is list and all(x['state']=='uploaded' and isinstance(x.get('digest'),str) and re.fullmatch(r'sha256:[a-f0-9]{64}',x['digest']) for x in assets),'published content binding')
    d=dict(id=row['id'],tag_name=row['tag_name'],target_commitish=a['target'],draft=True,prerelease=False,published_at=None,name=row['name'],body=row['body'],assets=assets)
    return draft_checked(d,a)

def owner_receipt(event,source,run,workflow_id,sha,actor,at):
    require(event['sender']['id']==actor==OWNER and str(event['repository']['id'])==control_identity(source.config)[0] and oid(sha) and native_id(run) and native_id(workflow_id),'owner event')
    inputs=event['inputs'];require(set(inputs)=={'source','draft_tag'} and inputs['source']==source.locator and TAG.fullmatch(inputs['draft_tag']),'dispatch inputs')
    rows=source.pages('/releases');matches=[x for x in rows if x['draft'] is True and x['prerelease'] is False and x['tag_name']==inputs['draft_tag']]
    require(len(matches)==1,'unique draft tag')
    d=source.draft(str(matches[0]['id']));require(d['tag_name']==inputs['draft_tag'],'draft tag drift');a=dict(schema='mc01-rb-owner-dispatch/1',repository=source.repo,draft=str(d['id']),tag=d['tag_name'],target=d['target_commitish'],
        actor=actor,triggering_actor=actor,event='workflow_dispatch',attempt=1,run=run,workflow_id=workflow_id,workflow_sha=sha,at=at,operation='PUBLISH')
    a['draft_digest']=draft_checked(d,a);return a

def release_receipt(event,j,run,sha,actor,at):
    require(event['action']=='published' and event['sender']['id']==actor and native_id(run) and oid(sha),'native release event')
    r=str(event['repository']['id']);row=event['release'];d=str(row['id'])
    i=j['intents'][request_key(r,d)];a=i['origin']['authorization'];c=i['origin']['config']
    require(event['repository']['full_name']==source_locator(c) and actor==c['executor'] and i['attempt'] is not None and
            i['resolution'] is None and request_key(r,d) not in j['conflicts'] and row['draft'] is False and row['prerelease'] is False and
            row['tag_name']==a['tag'] and sha==a['target'] and utc(i['attempt']['at'])<=utc(row['published_at'])<=utc(at),'release intent binding')
    out=dict(schema='DES_RECOVERY_RELEASE_CONTROLLED_V1',intent=i['origin_pin'],repository=r,release=d,tag=a['tag'],target=sha,
                published_at=row['published_at'],executor=actor,run=run,attempt=1)
    if 'draft_digest' in a:
        require(release_content_digest(row,row['assets'],a)==a['draft_digest'],'original published content drift')
        out['draft_digest']=a['draft_digest']
    return out

def classify_release_event(event,j,run,sha,actor,at,expected_executor,config=None):
    """Alternative publication is not an error merely because it exists.
    Source log is an observation, not a coverage proof or an eligible receipt.
    The configured dedicated publisher may never publish without an intent.
    """
    from mc01_rb_b2 import reserved,observation
    require(type(expected_executor) is int and expected_executor>0 and expected_executor!=OWNER and
            event['action']=='published' and event['sender']['id']==actor and native_id(run) and oid(sha),'native event context')
    r=str(event['repository']['id']);row=event['release'];d=str(row['id'])
    require((config is None or config['repository']==r) and event['repository']['full_name']==source_locator(config or dict(repository=r)) and native_id(d),'native source')
    k=request_key(r,d)
    if k in j['intents']:
        require(j['intents'][k]['origin']['config']['executor']==expected_executor,'executor configuration drift')
        return 'DES_RECOVERY_RELEASE_CONTROLLED_V1',release_receipt(event,j,run,sha,actor,at)
    require(actor!=expected_executor and all(a['tag']!=row['tag_name'] for a in reserved(j,r)),'unreserved publisher or reserved tag interference')
    if row['prerelease'] is True:
        return 'MC01_RB_OUTSIDE_STABLE_DOMAIN',dict(repository=r,id=d,run=run)
    return 'MC01_RB_ALTERNATIVE_OBSERVED',dict(observation(r,row,config=config),run=run,sender=actor,observed_head=sha)
