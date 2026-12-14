"""RB outer reader and isolated Recovery transaction. R and I4 are unchanged.
No oracle supplies event inventories: events come from persisted intents and
native resolutions. Closure is conditional on the controlled B2 gate.
No authentic administrative closure issuer or production writer exists here.
"""
from copy import deepcopy
from mc01_candidate import (SOURCES,SCOPES,checked,pin,require,utc,group,origin_digest,enrolled,oid)
from mc01_adapters import LOCATORS,acquire_graph,guard,reaches
from mc01_rb_b2 import coverage as b2_coverage,observe,no_overlap
from mc01_release_custody import empty as r_empty,validate as r_validate,preserve as r_preserve,collect
from mc01_r_state import KEY as R_KEY
from mc01_i4_state import read_i4,actual_cycle
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_rb_intents import empty,validate,preserve,local,add,resolve,cancel,native_checked
from mc01_rb_native import NativeConflict

KEY='mc01_rb'

def rb_proof(i,e):
    o=i['origin'];a=o['authorization'];c=o['config'];res=i['resolution']
    require(res and res['status']=='PUBLISHED','unresolved intent')
    n=native_checked(i,res['native'],res['native_pin'],res['at'])
    require(e['repository']==a['repository'] and e['authority']==c['authority'] and
            e['boundary']==c['boundary'] and e['verifier']==c['verifier'],'original enrollment binding')
    return dict(repository=a['repository'],release=a['draft'],tag=a['tag'],target=a['target'],at=n['published_at'],
                owner_authorizer=a['actor'],native_executor=n['executor'],intent=i['origin_pin'],
                receipt=res['native_pin'],verifier=e['verifier'],authority=e['authority'],boundary=e['boundary'])

def read_rb(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);j=payload.pop(KEY,empty());
    if j['schema']=='mc01-controlled-publication/1':j=dict(j,schema='mc01-controlled-publication/2',alternatives={})
    j=validate(j);r=r_validate(payload.pop(R_KEY,r_empty()))
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,ext,_,_,_,_=read_i4(inner,c)
    for o in ext['origins']['RELEASES'].values():
        p=o['proof'];matches=[i for i in j['intents'].values() if i['origin_pin']==p.get('intent')]
        if matches:
            require(len(matches)==1 and rb_proof(matches[0],o['enrollment'])==p,'RB origin/custody mismatch')
        else:
            # Preserve accepted ordinary-path origins if ever supplied; no
            # rebinding or synthetic OWNER attribution for a controlled release.
            old=[v for v in r['records'].values() if v['event']==dict(repository=p['repository'],id=p['release'],tag=p['tag'],target=p['target'],at=p['at'])]
            require(len(old)==1,'ordinary release origin unavailable')
            s=old[0]['source'];require(p['receipt']==pin([s['run'],s['job'],s['receipt'],s['reusable_sha']]),'ordinary origin drift')
    return inner,r,j

def pack(inner,r,j):
    c=RecoveryCodec();p=c.unseal(inner[STATE]);require(KEY not in p and R_KEY not in p,'nested journal')
    result={STATE:c.seal(dict(p,**{R_KEY:r,KEY:j})),SNAPSHOT:inner[SNAPSHOT]};read_rb(result);return result

def save_journal(storage,tip,files,j):
    local(storage);inner,r,old=read_rb(files);preserve(old,j)
    raw=pack(inner,r,j);head=storage.save(tip,raw)
    require(storage.head()==head and storage.read(head)==raw,'journal CAS exact readback');return head

def require_sealed(inner,c,j=None):
    if 'control_repository' in c:
        from mc01_rb_pilot_scope import require_seal
        require_seal(j,c,pin(c));return
    lane=read_i4(inner)[4]['lanes']['RELEASES']
    require(lane['sealed'] is not None and lane['sealed']['boundary']==c['boundary'],'controlled boundary not sealed')

def authorize(storage,a,ap,c,cp,port,at,scope,bootstrap,denied):
    require(c['scope']=='ISOLATED_ONLY' and c['schema']=='mc01-rb-isolated-config/1','isolated source configuration')
    local(storage);tip,files=storage.current();inner,_,j=read_rb(files)
    require_sealed(inner,c,j)
    from mc01_rb_pilot_storage import PilotStorage
    if type(storage) is PilotStorage:storage.check_publish()
    require(port.scope=='ISOLATED_ONLY' and port.control_ready(a['repository'],cp) and port.authorization(a['run'],c,cp,at)==a,'independent owner dispatch/control unavailable')
    new,k=add(j,a,ap,c,cp,port.draft(a['repository'],a['draft']),at,scope,bootstrap,denied)
    return save_journal(storage,tip,files,new),k

def cancel_authorized(storage,k,a,ap,c,cp,port,at):
    require(c['scope']=='ISOLATED_ONLY' and c['schema']=='mc01-rb-isolated-config/1','isolated source configuration')
    local(storage);tip,files=storage.current();_,_,j=read_rb(files)
    from mc01_rb_pilot_storage import PilotStorage
    if type(storage) is PilotStorage:storage.check_publish()
    require(port.scope=='ISOLATED_ONLY' and port.authorization(a['run'],c,cp,at)==a,'independent cancel authorization unavailable')
    return save_journal(storage,tip,files,cancel(j,k,a,ap,c,cp,at))

def reconcile(storage,k,port,at):
    local(storage);tip,files=storage.current();_,_,j=read_rb(files);i=j['intents'][k]
    require(port.scope=='ISOLATED_ONLY','test port only')
    if i['attempt'] is None:return tip
    try:n=port.original(i,at)
    except NativeConflict:
        new=deepcopy(j);new['conflicts'][k]='NATIVE_ORIGIN_CONFLICT';return save_journal(storage,tip,files,new)
    if n is None:return tip
    try:new=resolve(j,k,n,pin(n),at)
    except (ValueError,TypeError,KeyError):
        new=deepcopy(j);new['conflicts'][k]='NATIVE_ORIGIN_CONFLICT'
    return save_journal(storage,tip,files,new)

class Store:
    def __init__(self,storage,tip,old_r,new_r,old_j,new_j):
        self.base=storage;self.ref=storage.ref;self.address=storage.address;self.tip=tip
        self.old_r=old_r;self.old_j=old_j;self.r=r_preserve(old_r,new_r);self.j=preserve(old_j,new_j)
    def current(self):
        tip,files=self.base.current();require(tip==self.tip,'RB CAS changed')
        inner,r,j=read_rb(files);require(r==self.old_r and j==self.old_j,'RB archive drift');return tip,inner
    def save(self,tip,inner):
        require(tip==self.tip,'RB CAS boundary')
        raw=pack(inner,self.r,self.j);head=self.base.save(tip,raw)
        require(self.base.read(head)==raw,'RB readback');return head
    def read(self,head):return read_rb(self.base.read(head))[0]
    def head(self):return self.base.head()

def controlled_plan(transport,core,ext,j,boundary,bp,enrollments,bootstraps,configs,port,at):
    require(port.scope=='ISOLATED_ONLY', 'isolated controlled port')
    return _controlled_plan(transport,core,ext,j,boundary,bp,enrollments,bootstraps,configs,port,at,productive=False)

def _controlled_plan(transport,core,ext,j,boundary,bp,enrollments,bootstraps,configs,port,at,*,productive):
    from adapters import Adapter
    from mc01_rb_intents import productive_config
    b=checked(boundary,bp);require(b['metric']=='RELEASES','release boundary')
    require(not j['conflicts'],'unresolved origin conflict')
    scopes={(s['repository'],s['kind']):s for s in b['scopes']}
    require(set(scopes)==SCOPES['RELEASES'] and len(scopes)==len(b['scopes']),'scope inventory')
    require(set(configs)==set(SOURCES),'control inventory')
    old=ext['origins']['RELEASES'];origins={};coverage={}
    for (r,kind),s in sorted(scopes.items()):
        e,ep=enrollments[r];enrolled(e,ep,r,'release',at)
        cfg,cp=configs[r];checked(cfg,cp)
        require(cfg['repository']==r and cfg['boundary']==bp and cfg['authority']==e['authority'] and cfg['verifier']==e['verifier'] and
                (productive_config(cfg) if productive else cfg['scope']=='ISOLATED_ONLY') and utc(cfg['start'])<=utc(at)<utc(cfg['expires']),'controlled lane enrollment')
        # B2: authenticate the controlled journal/publisher path, not
        # universal exclusivity of GitHub release operations.
        require(port.control_ready(r,cp),'controlled domain not established')
        a=Adapter(transport,r,LOCATORS[r],max_pages=20);g=acquire_graph(a,s['start'],expected_tip=core['scopes'][r]['commit']['head'])
        boot,bootpin,denied=bootstraps[r];checked(boot,bootpin)
        require(cfg['scope_pin']==pin(s) and cfg['bootstrap_pin']==bootpin and cfg['denied_pin']==pin(sorted(denied)),'current controlled boundary binding')
        events=[];q={}
        for i in j['intents'].values():
            auth=i['origin']['authorization']
            if auth['repository']!=r:continue
            res=i['resolution'];require(res is not None,'unresolved intent')
            if res['status']=='CANCELLED':continue
            prior=[(key,o) for key,o in old.items() if o['proof'].get('intent')==i['origin_pin']]
            require(len(prior)<=1,'duplicate prior origin')
            grant,stamp=(prior[0][1]['enrollment'],prior[0][1]['at']) if prior else (e,at)
            p=rb_proof(i,grant);native=p['release']
            require(native not in q and utc(cfg['start'])<=utc(p['at'])<=utc(at),'publication interval or alias')
            row=a.get(a.base+'/releases/'+native).body
            require(str(row['id'])==native and row['draft'] is False and row['prerelease'] is False and
                    row['tag_name']==p['tag'] and row['published_at']==p['at'],'current release drift')
            ref=a.get(a.base+'/git/ref/tags/'+p['tag']).body
            require(ref['ref']=='refs/tags/'+p['tag'],'tag binding')
            obj=ref['object'];seen=set()
            while obj['type']=='tag':
                sha=obj['sha'];require(oid(sha) and sha not in seen and len(seen)<8,'tag chain');seen.add(sha)
                tag=a.get(a.base+'/git/tags/'+sha).body;require(tag['sha']==sha,'tag object');obj=tag['object']
            require(obj==dict(type='commit',sha=p['target']) or (obj['type']=='commit' and obj['sha']==p['target']),'tag drift')
            require(reaches(a,p['target'],g.tip),'target lineage')
            origin=dict(kind='release',proof=p,enrollment=grant,at=stamp)
            if prior:require(origin==prior[0][1] and pin(origin)==prior[0][0],'original controlled origin drift')
            origins[pin(origin)]=origin
            q[native]=dict(group=group(r,'release',p['tag']),native=native,identity=p['tag'],repository=r,
                           fingerprint=pin([r,native,p['tag'],p['target'],p['at']]),proof=origin_digest('release',p),verdict='ELIGIBLE')
            events.append(dict(id=native,tag=p['tag'],target=p['target'],at=p['at']))
        archive=dict(repository=r,boundary=bp,head=g.tip,start=cfg['start'],at=at,
                     continuity_proof=pin(['B2_CONTROLLED_DOMAIN',cp,pin(j)]),events=sorted(events,key=lambda x:int(x['id'])))
        coverage[(r,kind)]=b2_coverage(a,g,s,bp,boot,bootpin,denied,archive,pin(archive),q,at,j)
    require(all(origins.get(k)==v for k,v in old.items()),'prior origin missing')
    return dict(boundary=b,boundary_pin=bp,coverage=coverage,coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins,enrollment_pins={r:ep for r,(_,ep) in enrollments.items()})

def cycle(storage,seed,authority,authority_pin,transport,notice,catalog,at,plans,*,candidate,candidate_pin,boundaries,standing,signatures,workflow,
          release_transport,release_boundary,bootstraps,enrollments,configs,port,ordinary_configs=None,ordinary_providers=None):
    from adapters import Adapter
    from mc01_release_transport import ReleaseRest
    # Projection remains local-only even when the publication pilot uses a remote ref.
    from pathlib import Path
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute(),'local projection only')
    local(storage);tip,files=storage.current();inner,old_r,j=read_rb(files);require('pilot_seal' not in j,'NO_CREDIT pilot journal cannot enter projection');core,ext,_,_,_,_=read_i4(inner)
    new_r=deepcopy(old_r);new_j=deepcopy(j);plans=dict(plans);require('RELEASES' not in plans,'RB plan ownership')
    separate=isinstance(release_transport,ReleaseRest) and release_transport is not transport
    if separate:
        # Keep R custody for ordinary observations; these are not converted
        # into controlled credits. A failed scan cannot block MERGES.
        for r,(cfg,cp) in (ordinary_configs or {}).items():
            try:new_r,_=collect(Adapter(release_transport,r,LOCATORS[r],max_pages=20),cfg,cp,ordinary_providers[r],new_r,at)
            except (ValueError,TypeError,KeyError,OSError,TimeoutError):pass
        for r,(boot,bp,denied) in bootstraps.items():
            try:
                checked(boot,bp);new_j=observe(Adapter(release_transport,r,LOCATORS[r],max_pages=20),new_j,boot,denied)
            except (ValueError,TypeError,KeyError,OSError,TimeoutError):separate=False
        for k,i in j['intents'].items():
            if i['attempt'] is None:continue
            try:
                require(port.scope=='ISOLATED_ONLY','no live port')
                n=port.original(i,at)
                if n is not None:
                    try:new_j=resolve(new_j,k,n,pin(n),at)
                    except (ValueError,TypeError,KeyError):new_j['conflicts'][k]='NATIVE_ORIGIN_CONFLICT';separate=False
            except NativeConflict:
                new_j['conflicts'][k]='NATIVE_ORIGIN_CONFLICT';separate=False
            except (ValueError,TypeError,KeyError,OSError,TimeoutError):
                # An observed origin conflict must HOLD even if a prior
                # resolution was valid. Preserve prior immutable bytes.
                separate=False
    def plan(cstate,doc):
        require(separate,'controlled acquisition unavailable')
        b,bp=release_boundary
        return controlled_plan(release_transport,cstate,ext,new_j,b,bp,enrollments,bootstraps,configs,port,at)
    plans['RELEASES']=plan
    wrapped=Store(storage,tip,old_r,new_r,j,new_j)
    return actual_cycle(wrapped,seed,authority,authority_pin,transport,notice,catalog,at,plans,
                candidate=candidate,candidate_pin=candidate_pin,boundaries=boundaries,standing=standing,signatures=signatures,workflow=workflow)
