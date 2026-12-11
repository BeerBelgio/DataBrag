"""MC01-R: custody of original release receipts, independent of credit.
Read-only source acquisition. No coverage inferred from GitHub enumeration.
A positive closure oracle is available ONLY for isolated synthetic fixtures.
"""
from copy import deepcopy
import hashlib
import json
import re
from mc01_candidate import (OWNER,SOURCES,checked,digest,native_id,oid,pin,require,utc,group)
from mc01_adapters import guard
from recovery_workflow import (SOURCE_CALLER,SOURCE_CODE,observed_job,release_publication,unique)

SCHEMA='mc01-release-custody/1'
TRUST='mc01-release-source-candidate/1'
LABEL='DES_RECOVERY_RELEASE'
TAG=re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}')

def empty():
    return dict(schema=SCHEMA,seen=[],records={},conflicts={})

def run_key(r,n):
    require(r in SOURCES and native_id(str(n)),'run identity')
    return r+'/'+str(n)

def trust_checked(t,tp,r):
    checked(t,tp)
    require(set(t)=={'schema','repository','workflow_id','caller','central_sha','verifier','start','job_name'} and
            t['schema']==TRUST and t['repository']==r and r in SOURCES and
            type(t['workflow_id']) is int and t['workflow_id']>0 and t['caller']==SOURCE_CALLER and
            oid(t['central_sha']) and digest(t['verifier']) and isinstance(t['job_name'],str) and
            t['job_name'].endswith('Record original release event'),'release trust scope')
    utc(t['start'])
    return t

def parsed(raw):
    require(isinstance(raw,str) and 0<len(raw)<=4096 and raw.isascii(),'receipt bytes')
    d=json.loads(raw,object_pairs_hook=unique)
    require(set(d)=={'repository','actor','release','tag','target','at','run'} and
            d['repository'] in SOURCES and d['actor']==OWNER and type(d['release']) is int and
            native_id(str(d['release'])) and type(d['run']) is int and native_id(str(d['run'])) and
            isinstance(d['tag'],str) and TAG.fullmatch(d['tag']) and oid(d['target']),'release receipt shape')
    utc(d['at'])
    return d

def validate_record(key,record):
    require(set(record)=={'trust','trust_pin','source','event'},'custody record shape')
    e=record['event'];s=record['source'];d=parsed(s['receipt'])
    t=trust_checked(record['trust'],record['trust_pin'],d['repository'])
    require(set(s)=={'run','job','receipt','github','run_created_at','reusable_sha'} and
            key==run_key(d['repository'],d['run']) and s['run']==d['run'] and type(s['job']) is int and s['job']>0 and
            s['reusable_sha']==t['central_sha'] and e==dict(repository=d['repository'],id=str(d['release']),tag=d['tag'],target=d['target'],at=d['at']),
            'custody receipt binding')
    g=s['github']
    require(set(g)=={'run','workflow','event','attempt','head','job','result','started_at','completed_at'} and
            g['run']==s['run'] and g['job']==s['job'] and g['workflow']==SOURCE_CALLER and
            g['event']=='release' and g['attempt']==1 and g['head']==d['target'] and g['result']=='success' and
            utc(d['at'])<=utc(s['run_created_at'])<=utc(g['started_at'])<=utc(g['completed_at']),
            'custody original job binding')
    return record

def validate(doc):
    require(set(doc)=={'schema','seen','records','conflicts'} and doc['schema']==SCHEMA,'custody state')
    require(doc['seen']==sorted(set(doc['seen'])),'custody seen inventory')
    for key in doc['seen']:
        r,n=key.split('/');require(key==run_key(r,n),'custody key')
    require(set(doc['records'])<=set(doc['seen']) and set(doc['conflicts'])<=set(doc['seen']),'orphan custody record')
    for k,v in doc['records'].items():validate_record(k,v)
    require(all(v=='ORIGIN_CONFLICT' for v in doc['conflicts'].values()),'conflict shape')
    return doc

def preserve(old,new):
    validate(old);validate(new)
    require(set(old['seen'])<=set(new['seen']) and
            all(new['records'].get(k)==v for k,v in old['records'].items()) and
            all(new['conflicts'].get(k)==v for k,v in old['conflicts'].items()),'custody loss')
    return new

def original_run(adapter,listed,t,proofs,at):
    """Retrieve original attempt, not a notification or a rerun's log."""
    r=adapter.repo;n=listed['id'];path=adapter.base+'/actions/runs/'+str(n)
    run=adapter.get(path).body
    require(run['id']==n and run['workflow_id']==t['workflow_id'] and run['event']=='release' and
            run['created_at']==listed['created_at'] and run['head_sha']==listed['head_sha'],'run inventory drift')
    if run['run_attempt']!=1:
        current=run;run=adapter.get(path+'/attempts/1').body
        require(run['id']==n and run['created_at']==current['created_at'] and run['head_sha']==current['head_sha'],'original attempt drift')
    refs=run.get('referenced_workflows') or []
    require(run['id']==n and run['workflow_id']==t['workflow_id'] and run['path']==t['caller'] and
            run['event']=='release' and run['run_attempt']==1 and run['status']=='completed' and
            run['repository']['id']==run['head_repository']['id']==int(r) and
            run['actor']['id']==run['triggering_actor']['id']==OWNER and oid(run['head_sha']) and
            len(refs)==1 and refs[0]['sha']==t['central_sha'] and
            refs[0]['path']=='BeerBelgio/Digital-EcoSystem/'+SOURCE_CODE+'@'+t['central_sha'] and
            utc(t['start'])<=utc(run['created_at'])<=utc(at),'untrusted original release run')
    raw=proofs.read_blob(t['central_sha'],SOURCE_CODE)
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==t['verifier'],'reusable bytes drift')
    jobs=[j for j in proofs.jobs(adapter,run) if j['name']==t['job_name']]
    require(len(jobs)==1,'release proof job missing or ambiguous')
    j=jobs[0]
    require(j['run_id']==n and j['head_sha']==run['head_sha'] and j['conclusion']=='success' and
            utc(run['created_at'])<=utc(j['started_at'])<=utc(j['completed_at'])<=utc(at),'original release job')
    # The notify job may have failed; successful proof job is sufficient for custody.
    return run,j

def collect(adapter,trust,trust_pin,proofs,old,at):
    """Full bounded run scan. Preserve independently authenticated receipts
    even if another run is unresolved. A missing entire run remains unknowable
    absent a separately authenticated complete-event inventory.
    """
    t=trust_checked(trust,trust_pin,adapter.repo);r=adapter.repo
    out=deepcopy(validate(old));issues=set();before=guard(adapter);head=adapter.head()
    require(utc(t['start'])<=utc(at),'scan interval')
    def listing():
        rows,meta=adapter.pages(adapter.base+'/actions/workflows/'+str(t['workflow_id'])+'/runs',
                                 envelope='workflow_runs',event='release',created=t['start']+'..'+at)
        require(meta['total_count']==len(rows) and len(rows)<1000,'filtered run inventory cap')
        return sorted(rows,key=lambda x:x['id'])
    rows=adapter.stable(listing)
    for listed in rows:
        k=run_key(r,listed['id'])
        if k not in out['seen']:out['seen'].append(k);out['seen'].sort()
        prior=out['records'].get(k);cfg=prior['trust'] if prior else t;cp=prior['trust_pin'] if prior else trust_pin
        try:
            run,j=original_run(adapter,listed,cfg,proofs,at)
        except (ValueError,TypeError,KeyError,OSError,TimeoutError):
            issues.add(k)
            continue
        # Independently retrieved original metadata must remain identical.
        metadata=dict(run=run['id'],job=j['id'],github=observed_job(run,j),
                      run_created_at=run['created_at'],reusable_sha=cfg['central_sha'])
        if prior and any(prior['source'][f]!=v for f,v in metadata.items()):
            out['conflicts'][k]='ORIGIN_CONFLICT';issues.add(k);continue
        try:raw=proofs.read_receipt(adapter,j['id'],LABEL)
        except (ValueError,TypeError,KeyError,OSError,TimeoutError):raw=None
        if raw is None:
            if not prior:issues.add(k)
            continue
        try:
            d=parsed(raw)
            require(d['repository']==r and d['run']==run['id'] and d['target']==run['head_sha'] and
                    utc(d['at'])<=utc(run['created_at']),'receipt/run drift')
            rec=dict(trust=deepcopy(cfg),trust_pin=cp,source=dict(metadata,receipt=raw),
                     event=dict(repository=r,id=str(d['release']),tag=d['tag'],target=d['target'],at=d['at']))
            validate_record(k,rec)
            if prior:require(rec==prior,'original receipt drift')
            else:out['records'][k]=rec
        except (ValueError,TypeError,KeyError):
            out['conflicts'][k]='ORIGIN_CONFLICT';issues.add(k)
    # A prior seen run without original receipt cannot vanish into a zero.
    issues.update(k for k in out['seen'] if k.startswith(r+'/') and k not in out['records'])
    issues.update(k for k in out['conflicts'] if k.startswith(r+'/'))
    require(adapter.stable(listing)==rows and adapter.head()==head and guard(adapter)==before,'run enumeration drift')
    preserve(old,out)
    return out,dict(repository=r,at=at,head=head,observed_runs=sorted(run_key(r,x['id']) for x in rows),
                    unresolved=sorted(issues),coverage='HOLD_NO_INDEPENDENT_CLOSURE')

class ArchivedProofs:
    """Bridge to the existing acquire_release; current tag is re-read even
    when original run logs have expired. No re-issue of original proof."""
    def __init__(self,base,archive):
        self.base=base;self.pin=base.pin;self.archive=validate(archive)
    def read_blob(self,*args):return self.base.read_blob(*args)
    def publication(self,adapter,row,main):
        r=adapter.repo
        def original(observed,target):
            matches=[v for k,v in self.archive['records'].items() if k not in self.archive['conflicts'] and
                     v['event']==dict(repository=r,id=str(observed['id']),tag=observed['tag_name'],target=target,at=observed['published_at'])]
            if len(matches)!=1:return None
            record=matches[0]
            if record['trust']['central_sha']!=self.pin:return None
            return deepcopy(record['source'])
        return release_publication(adapter,row,main,[],original)

def archive_for_projection(doc,scan,scope,boundary_pin,bootstrap,denied,start,at,*,oracle=None,oracle_pin=None):
    """A: no technical closure from REST polling. The sole positive oracle
    here is an independently supplied complete SYNTHETIC event inventory.
    A real closure mechanism must be separately authorized and implemented.
    """
    validate(doc);r=scope['repository']
    require(scan['repository']==r and scan['at']==at and not scan['unresolved'],'unresolved release evidence')
    require(oracle is not None,'A coverage not established by enumeration')
    o=checked(oracle,oracle_pin)
    require(set(o)=={'schema','scope','repository','boundary','head','start','at','events'} and
            o['schema']=='mc01-r-synthetic-closure/1' and o['scope']=='ISOLATED_ONLY' and
            o['repository']==r and o['boundary']==boundary_pin and o['head']==scan['head'] and
            o['start']==start and o['at']==at,'independent synthetic closure binding')
    records=[v['event'] for k,v in doc['records'].items() if k.startswith(r+'/')]
    old={x['id']:x['tag'] for x in bootstrap['releases']};denied=set(denied)|set(old)
    excluded=set(scope['represented'])|set(scope['review'])|set(scope['transition'])
    events=[];ids=set();tags=set()
    for e in records:
        require(e['id'] not in ids and e['tag'] not in tags,'duplicate publication ID/tag')
        ids.add(e['id']);tags.add(e['tag'])
        if e['id'] in denied:
            require(e['id'] not in old or old[e['id']]==e['tag'],'preexisting release tag drift')
            continue
        require(utc(start)<=utc(e['at'])<=utc(at) and
                e['tag'] not in bootstrap['tags'] and group(r,'release',e['tag']) not in excluded,'old release/tag or interval overlap')
        events.append({k:v for k,v in e.items() if k!='repository'})
    events.sort(key=lambda x:int(x['id']))
    # Oracle is supplied by the isolated test harness, NEVER derived here
    # from records, current listings or matching hashes.
    require(o['events']==events,'independent event inventory mismatch')
    archive=dict(repository=r,boundary=boundary_pin,head=scan['head'],start=start,at=at,
                 continuity_proof=oracle_pin,events=events)
    return archive,pin(archive)
