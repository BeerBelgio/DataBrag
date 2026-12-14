"""MC01-RB journal and isolated one-shot publisher. No remote mutation code.
The publisher port is an injected test implementation; native production
authorization/credentials and administrative admission are NOT configured.
"""
from copy import deepcopy
from pathlib import Path
from mc01_candidate import OWNER,SOURCES,checked,digest,native_id,oid,pin,require,utc,group
from mc01_release_custody import TAG
from mc01_rb_pilot_scope import source_locator,control_identity,require_seal

SCHEMA='mc01-controlled-publication/2'
AUTH='mc01-rb-owner-dispatch/1'

def empty():return dict(schema=SCHEMA,intents={},conflicts={},alternatives={})

def request_key(r,draft):return group(r,'release-intent',draft)

PRODUCT_CONFIG = 'mc01-controlled-source/1'
MILESTONE_CONFIG = 'mc01-controlled-source/2'
MILESTONE_AUTH = 'mc01-rb-owner-dispatch/2'
MILESTONE_RECEIPT = 'DES_RECOVERY_MILESTONE_CONTROLLED_V2'

def milestone_config(c):
    return c.get('schema') == MILESTONE_CONFIG

def initial_prerelease(a):
    return a['prerelease'] if a.get('schema') == MILESTONE_AUTH else False

def productive_config(c):
    fields = set('schema scope repository boundary authority verifier scope_pin bootstrap_pin denied_pin workflow_sha workflow_id dispatch_workflow_sha256 dispatch_branch receipt_ref receipt_verifier receipt_workflow receipt_caller receipt_caller_sha256 receipt_reusable receipt_job executor start expires'.split())
    from mc01_milestones import REGISTRY
    return (set(c) == fields and c['schema'] in (PRODUCT_CONFIG,MILESTONE_CONFIG) and c['scope'] == 'PRODUCTIVE'
            and c['repository'] in (REGISTRY if milestone_config(c) else SOURCES) and all(digest(c[k]) for k in
                ('boundary','authority','verifier','scope_pin','bootstrap_pin','denied_pin','dispatch_workflow_sha256','receipt_verifier','receipt_caller_sha256'))
            and oid(c['receipt_ref']) and oid(c['workflow_sha']) and native_id(c['receipt_workflow'])
            and native_id(c['workflow_id']) and c['dispatch_branch']=='main'
            and c['receipt_caller']=='.github/workflows/mc01-controlled-receipt.yml'
            and c['receipt_reusable']=='.github/workflows/mc01-controlled-receipt-v1.yml'
            and c['receipt_job']=='receipt / receipt' and type(c['executor']) is int
            and c['executor']>0 and c['executor']!=OWNER and utc(c['start'])<utc(c['expires']))

def auth_checked(a,ap,config,cp,at):
    checked(config,cp);checked(a,ap)
    isolated = config['schema']=='mc01-rb-isolated-config/1' and config['scope']=='ISOLATED_ONLY'
    require((isolated or productive_config(config) and digest(a.get('draft_digest'))) and
            bool(source_locator(config)) and bool(control_identity(config)) and digest(config['boundary']) and digest(config['authority']) and
            digest(config['verifier']) and digest(config['scope_pin']) and digest(config['bootstrap_pin']) and digest(config['denied_pin']) and oid(config['workflow_sha']) and native_id(config['workflow_id']) and digest(config['dispatch_workflow_sha256']) and config['dispatch_branch']=='main' and oid(config['receipt_ref']) and digest(config['receipt_verifier']) and native_id(config['receipt_workflow']) and config['receipt_caller']=='.github/workflows/mc01-controlled-receipt.yml' and config['receipt_reusable']=='.github/workflows/mc01-controlled-receipt-v1.yml' and config['receipt_job']=='receipt / receipt' and
            type(config['executor']) is int and config['executor']>0 and config['executor']!=OWNER and
            utc(config['start'])<=utc(at)<utc(config['expires']),'isolated config')
    fields={'schema','repository','draft','tag','target','actor','triggering_actor','event','attempt','run','workflow_id','workflow_sha','at','operation'}
    if milestone_config(config):
        fields |= {'draft_digest','prerelease'}
        require(type(a.get('prerelease')) is bool,'initial milestone class')
    require(set(a) in (fields,fields|{'draft_digest'}) and
            a['schema']==(MILESTONE_AUTH if milestone_config(config) else AUTH) and a['operation'] in ('PUBLISH','CANCEL') and a['repository']==config['repository'] and native_id(a['draft']) and
            isinstance(a['tag'],str) and TAG.fullmatch(a['tag']) and oid(a['target']) and
            a['actor']==a['triggering_actor']==OWNER and a['event']=='workflow_dispatch' and a['attempt']==1 and
            native_id(a['run']) and a['workflow_id']==config['workflow_id'] and a['workflow_sha']==config['workflow_sha'] and
            utc(config['start'])<=utc(a['at'])<=utc(at) and ('draft_digest' not in a or digest(a['draft_digest'])),'owner dispatch binding')
    return a

def draft_checked(d,a):
    require(str(d['id'])==a['draft'] and d['tag_name']==a['tag'] and d['draft'] is True and d['prerelease'] is initial_prerelease(a) and
            d['target_commitish']==a['target'] and d['published_at'] is None,'draft binding')
    # Bind title, notes and assets without storing their contents.
    assets=d.get('assets',[]);require(type(assets) is list,'assets')
    require(all(x.get('state')=='uploaded' for x in assets),'draft asset incomplete')
    ids=[str(x['id']) for x in assets];require(len(ids)==len(set(ids)),'duplicate asset')
    body=[str(d['id']),d['tag_name'],d['target_commitish'],d.get('name'),d.get('body'),sorted((str(x['id']),x['name'],x['size'],x.get('digest'),x.get('label'),x.get('content_type')) for x in assets)]
    if a.get('schema')==MILESTONE_AUTH:body=[MILESTONE_AUTH,initial_prerelease(a),*body]
    return pin(body)

def validate(j):
    require(set(j) in ({'schema','intents','conflicts','alternatives'},{'schema','intents','conflicts','alternatives','pilot_seal'}) and j['schema']==SCHEMA and set(j['conflicts'])<=set(j['intents']) and all(v=='NATIVE_ORIGIN_CONFLICT' for v in j['conflicts'].values()),'intent journal')
    from mc01_rb_b2 import validate_alternatives
    validate_alternatives(j['alternatives'])
    if 'pilot_seal' in j:
        x=j['pilot_seal'];require(set(x)=={'schema','scope','repository','source','control_repository','config_pin','boundary'} and x['schema']=='mc01-rb-pilot-seal/1' and x['scope']=='NO_CREDIT' and native_id(x['repository']) and native_id(x['control_repository']) and digest(x['config_pin']) and digest(x['boundary']),'pilot seal shape')
    seen=set()
    for k,i in j['intents'].items():
        require(set(i)=={'origin','origin_pin','attempt','resolution'} and checked(i['origin'],i['origin_pin'])==i['origin'],'intent shape')
        o=i['origin'];a=o['authorization'];c=o['config']
        auth_checked(a,o['authorization_pin'],c,o['config_pin'],o['recorded_at'])
        require(a['operation']=='PUBLISH','origin operation')
        if 'control_repository' in c:require_seal(j,c,o['config_pin'])
        require(k==request_key(a['repository'],a['draft']) and digest(o['draft_digest']) and ('draft_digest' not in a or a['draft_digest']==o['draft_digest']),'intent identity')
        t=(a['repository'],a['tag']);require(t not in seen,'intent tag reuse');seen.add(t)
        attempt=i['attempt'];resolution=i['resolution']
        if attempt is not None:
            require(set(attempt)=={'at','readback_head'} and oid(attempt['readback_head']) and
                    utc(o['recorded_at'])<=utc(attempt['at'])<utc(c['expires']),'attempt binding')
        if resolution is not None:
            require(resolution['status'] in ('CANCELLED','PUBLISHED') and utc(o['recorded_at'])<=utc(resolution['at']),'resolution')
            if resolution['status']=='CANCELLED':
                require(attempt is None and set(resolution)=={'status','at','authorization','authorization_pin'},'cancel binding')
                ca=auth_checked(resolution['authorization'],resolution['authorization_pin'],c,o['config_pin'],resolution['at'])
                require(ca['operation']=='CANCEL' and ca['run']!=a['run'] and all(ca[f]==a[f] for f in ('repository','draft','tag','target')),'cancel origin')
            else:
                require(attempt is not None and set(resolution)=={'status','at','native','native_pin'} and
                        utc(attempt['at'])<=utc(resolution['at']),'publication resolution')
                native_checked(i,resolution['native'],resolution['native_pin'],resolution['at'])
    return j

def preserve(old,new):
    validate(old);validate(new)
    require(old.get('pilot_seal')==new.get('pilot_seal'),'pilot seal drift')
    require(all(new['conflicts'].get(k)==v for k,v in old['conflicts'].items()),'conflict archive drift')
    require(all(new['alternatives'].get(k)==v for k,v in old['alternatives'].items()),'alternative archive drift')
    for k,i in old['intents'].items():
        n=new['intents'].get(k)
        require(n is not None and n['origin']==i['origin'] and n['origin_pin']==i['origin_pin'] and
                (i['attempt'] is None or n['attempt']==i['attempt']) and
                (i['resolution'] is None or n['resolution']==i['resolution']),'intent archive drift')
    return new

def add(j,a,ap,c,cp,d,at,scope,bootstrap,denied):
    auth_checked(a,ap,c,cp,at)
    require(a['operation']=='PUBLISH' and checked(scope,c['scope_pin'])==scope and checked(bootstrap,c['bootstrap_pin'])==bootstrap and pin(sorted(denied))==c['denied_pin'],'authorization boundary binding')
    k=request_key(a['repository'],a['draft']);out=deepcopy(validate(j));old=out['intents'].get(k)
    if old:
        require(old['origin']['authorization']==a and old['origin']['authorization_pin']==ap and old['origin']['config_pin']==cp,'request conflict')
        return out,k
    require(scope['repository']==a['repository'] and bootstrap['repository']==a['repository'] and
            a['draft'] not in set(denied)|{x['id'] for x in bootstrap['releases']} and
            a['tag'] not in bootstrap['tags'] and group(a['repository'],'release',a['tag']) not in set(scope['represented'])|set(scope['review'])|set(scope['transition']),'historical draft/tag')
    require(all(v['repository']!=a['repository'] or (v['id']!=a['draft'] and v['tag']!=a['tag']) for v in out['alternatives'].values()),'observed alternative identity reserved')
    dd=draft_checked(d,a)
    require('draft_digest' not in a or a['draft_digest']==dd,'authorized draft drift')
    o=dict(authorization=deepcopy(a),authorization_pin=ap,config=deepcopy(c),config_pin=cp,recorded_at=at,draft_digest=dd)
    out['intents'][k]=dict(origin=o,origin_pin=pin(o),attempt=None,resolution=None)
    return preserve(j,out),k

def native_checked(i,n,np,at):
    checked(n,np);o=i['origin'];a=o['authorization'];c=o['config'];t=i['attempt']
    fields={'schema','intent','repository','release','tag','target','published_at','executor','actor','triggering_actor','run','job','workflow_sha','attempt','event','started_at','completed_at','receipt'}
    if milestone_config(c):
        fields.add('prerelease');require(n.get('prerelease') is a['prerelease'],'original milestone class')
    require(t is not None and set(n)==fields and
            n['schema']==(MILESTONE_RECEIPT if milestone_config(c) else 'DES_RECOVERY_RELEASE_CONTROLLED_V1') and n['intent']==i['origin_pin'] and
            n['repository']==a['repository'] and n['release']==a['draft'] and n['tag']==a['tag'] and n['target']==a['target'] and
            n['executor']==n['actor']==n['triggering_actor']==c['executor'] and n['workflow_sha']==c['receipt_ref'] and
            n['attempt']==1 and n['event']=='release' and native_id(n['run']) and native_id(n['job']) and
            utc(t['at'])<=utc(n['published_at'])<=utc(n['started_at'])<=utc(n['completed_at'])<=utc(at) and
            isinstance(n['receipt'],str) and 0<len(n['receipt'])<=4096,'controlled native receipt binding')
    import json
    from mc01_probe import parse
    expected={k:n[k] for k in ('schema','intent','repository','release','tag','target','published_at','executor','run','attempt')}
    if 'draft_digest' in a:expected['draft_digest']=a['draft_digest']
    if milestone_config(c):expected['prerelease']=a['prerelease']
    require(parse(n['receipt'])==expected,'controlled original receipt bytes')
    return n

def resolve(j,k,n,np,at):
    out=deepcopy(validate(j));i=out['intents'][k]
    native_checked(i,n,np,at)
    if i['resolution'] is not None:
        require(i['resolution']['status']=='PUBLISHED' and i['resolution']['native']==n and i['resolution']['native_pin']==np,'native resolution drift')
        return out
    i['resolution']=dict(status='PUBLISHED',at=at,native=deepcopy(n),native_pin=np)
    return preserve(j,out)

def cancel(j,k,a,ap,c,cp,at):
    out=deepcopy(validate(j));i=out['intents'][k]
    auth_checked(a,ap,c,cp,at)
    require(a['operation']=='CANCEL' and i['attempt'] is None and i['resolution'] is None and i['origin']['config_pin']==cp and
            all(a[f]==i['origin']['authorization'][f] for f in ('repository','draft','tag','target')) and
            a['run']!=i['origin']['authorization']['run'],'cancel requires fresh owner authorization before attempt')
    i['resolution']=dict(status='CANCELLED',at=at,authorization=deepcopy(a),authorization_pin=ap)
    return preserve(j,out)

def local(storage):
    # A separately gated authentic pilot may use only the explicit non-LIVE ref.
    from mc01_rb_pilot_storage import PilotStorage
    if type(storage) is PilotStorage:storage.check();return
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute() and
            Path(storage.address).is_dir() and not Path(storage.address).is_symlink(),'isolated local storage only')

def dispatch(storage,k,port,at):
    """Persist a one-shot attempt before invoking the isolated publisher.
    Crash after attempt CAS, even before call, is ambiguous and never retried.
    port is a deliberately injected test-only endpoint, no real GitHub writer.
    """
    from mc01_rb_state import read_rb,save_journal,require_sealed
    from mc01_rb_pilot_storage import PilotStorage
    if type(storage) is PilotStorage:storage.check_publish()
    local(storage);tip,files=storage.current();inner,_,j=read_rb(files);i=j['intents'][k]
    if i['attempt'] is not None or i['resolution'] is not None or k in j['conflicts']:return 'RECONCILE_ONLY'
    o=i['origin'];a=o['authorization'];c=o['config']
    require(c['scope']=='ISOLATED_ONLY' and c['schema']=='mc01-rb-isolated-config/1','isolated publisher configuration')
    auth_checked(a,o['authorization_pin'],c,o['config_pin'],at)
    require_sealed(inner,c,j)
    from mc01_rb_b2 import no_overlap
    no_overlap(j,a['repository'])
    require(port.scope=='ISOLATED_ONLY' and port.control_ready(a['repository'],o['config_pin']) and draft_checked(port.draft(a['repository'],a['draft']),a)==o['draft_digest'],'draft changed before publish')
    n=deepcopy(j);n['intents'][k]['attempt']=dict(at=at,readback_head=tip)
    head=save_journal(storage,tip,files,n)
    require(storage.head()==head and read_rb(storage.read(head))[2]==n,'attempt readback')
    # No automatic retry on exception or uncertain response. Durable attempt
    # remains and reconciliation must use native release/receipt evidence.
    require(port.control_ready(a['repository'],o['config_pin']) and draft_checked(port.draft(a['repository'],a['draft']),a)==o['draft_digest'],'control or draft changed after attempt')
    port.publish(a['repository'],a['draft'],a['tag'],a['target'],i['origin_pin'])
    return 'ATTEMPTED'
