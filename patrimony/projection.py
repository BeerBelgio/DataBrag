"""Versioned, aggregate-only Garden projection. No writer or credit authority."""
import hashlib
import json
import re
from copy import deepcopy

SCHEMA = 'databrag-patrimony-projection/1'
LEGACY = ('RELEASES','COMMITS','MERGES','BUILDS','REVISIONS','TEST SESSIONS','PROJECTS','ACTIVITIES')
LABELS = ('RELEASES','COMMITS','MERGES','SOURCE FILES','LOC','DOCS','PROJECTS','ACTIVITIES')
GAUGES = ('SOURCE FILES','LOC','DOCS')
PREVIOUS_PAIR = ('1e488dfc83bdb0b3c6c91c51b107114757e0bb537b2df63964ae9e447757f551', '5e34e36442cde11f22cc0fa0dd2a7032966d5dc88921d41394e62cf67cb66196')
POLICY = 'a404d204f92278acee1ac4acf00aad17e0942e7ef4c2b2b9fa017123bcc12375'
PROVIDER = 'eb2892bb3ff28835f5c154ff035a732979fea496a2039b0f23ca451132875b97'
# PR45 changed only the reader implementation. Preserve the exact last live
# census identity for historical validation, never for a new Intake receipt.
PRE_RETIREMENT_PAIR = (POLICY, '41dd082f0cf5008cfb224f1071614006cf06152521dda94e278b5e5109f92f3f')

def need(ok, msg):
    if not ok: raise ValueError(msg)

def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n').encode()

def sha(raw): return hashlib.sha256(raw).hexdigest()

def fields(obj, keys): need(type(obj) is dict and set(obj)==set(keys.split()), 'unexpected fields')

def count(x): return type(x) is int and 0 <= x <= 2**53-1

def aggregate(a):
    fields(a,'status metrics detail coverage evidence_sha256 policy_sha256 provider_sha256 replay')
    need(a['status']=='SHADOW_NO_AUTHORITY' and a['replay']=='MATCH' and type(a['coverage']) is int and a['coverage']==9,'unqualified observation')
    need((a['policy_sha256'], a['provider_sha256']) in (PREVIOUS_PAIR, PRE_RETIREMENT_PAIR, (POLICY, PROVIDER)),'provider/policy drift')
    need(type(a['evidence_sha256']) is str and re.fullmatch('[a-f0-9]{64}',a['evidence_sha256']), 'evidence pin')
    need(type(a['metrics']) is dict and set(a['metrics'])==set(GAUGES) and all(count(v) for v in a['metrics'].values()),'gauge inventory')
    fields(a['detail'],'source documentation')
    for k, d in a['detail'].items():
        fields(d,'files unique_files physical nonblank'+(' loc_total loc_unique' if k=='source' else ''))
        need(all(count(v) for v in d.values()) and d['unique_files']<=d['files'] and d['nonblank']<=d['physical'],'invalid totals')
    s=a['detail']['source']; d=a['detail']['documentation']
    need(s['loc_unique']<=s['loc_total']<=s['nonblank'] and a['metrics']=={'SOURCE FILES':s['unique_files'],'LOC':s['loc_unique'],'DOCS':d['unique_files']},'aggregate mismatch')
    return deepcopy(a)

def current_aggregate(value):
    # Old observations are still readable in checkpoints, never new Intake inputs.
    data = aggregate(value)
    need((data['policy_sha256'], data['provider_sha256']) == (POLICY, PROVIDER), 'obsolete reader')
    return data


def acquire_aggregate(policy_path, cloc_path):
    """Use R3 double acquisition; caller must supply its dedicated read-only reader."""
    from patrimony.patrimony_provider import acquire, read_policy, cloc_engine, pin
    observation=acquire(read_policy(policy_path,POLICY),POLICY,cloc_engine(cloc_path),private_host=True)
    return aggregate(dict(status=observation['status'], metrics=observation['metrics'],
        detail=observation['detail'], coverage=len(observation['head_vector']),
        evidence_sha256=pin(observation), policy_sha256=observation['policy_sha256'],
        provider_sha256=observation['provider_sha256'], replay='MATCH'))

def project(legacy_raw, legacy_pin, observation, *, validator=None):
    if validator is None:
        from mc01_prod_milestone import validate_snapshot as validator
    need(type(legacy_raw) is bytes and sha(legacy_raw)==legacy_pin,'legacy pin')
    legacy=validator(legacy_raw,legacy_pin)
    need(legacy['schema']=='databrag-snapshot/0.1' and set(legacy['metrics'])==set(LEGACY),'legacy inventory')
    a=aggregate(observation)
    metrics={k:deepcopy(legacy['metrics'][k]) for k in LABELS if k not in GAUGES}
    for k in GAUGES:
        metrics[k]=dict(value=a['metrics'][k],mode='FULL',quality='QUALIFIED_SCOPE',
            baseline=None,delta=None,basis='patrimony-r3/'+a['policy_sha256'],evidence_sha256=a['evidence_sha256'])
    return encode(dict(schema=SCHEMA,publication_authorized=False,credit_delta=0,
        legacy_sha256=legacy_pin,legacy=legacy_raw.decode('utf-8'),observation=a,metrics=metrics))

def read(raw, expected, *, validator=None):
    need(type(raw) is bytes and len(raw)<=512*1024 and sha(raw)==expected,'projection pin')
    doc=json.loads(raw)
    fields(doc,'schema publication_authorized credit_delta legacy_sha256 legacy observation metrics')
    need(doc['schema']==SCHEMA and doc['publication_authorized'] is False and type(doc['credit_delta']) is int and doc['credit_delta']==0,'no authority')
    need(type(doc['legacy']) is str,'legacy bytes')
    legacy=doc['legacy'].encode('utf-8')
    need(project(legacy,doc['legacy_sha256'],doc['observation'],validator=validator)==raw,'projection reconstruction')
    return doc
