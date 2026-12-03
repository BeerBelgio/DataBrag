"""FC08 candidate: source-neutral acquisition and sealed synthetic snapshots.
No live entrypoint, persistent Journal, scheduler or remote writer.
"""
import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from adapters import Adapter
from evidence import Journal
from memory import canonical, digest, instant, require
from transport import Rest, Wire

SCHEMA = 'databrag-snapshot/0.1'
METRICS = ('RELEASES','COMMITS','MERGES','BUILDS','REVISIONS','TEST SESSIONS','PROJECTS','ACTIVITIES')
POLICY = 'FC08-SYNTHETIC/1'
KINDS = ('repository','commit','pr','release','run')
MODES = {'FULL','BASELINE_DELTA','BASELINE_ONLY','UNKNOWN'}
GAPS = ['ACCESS_VISIBILITY','API_NOT_SNAPSHOT_ISOLATED','BETWEEN_POLLS']
CAP = 256 * 1024

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(doc):
    return (canonical(doc)+'\n').encode('utf-8')

def fields(doc, keys):
    require(type(doc) is dict and set(doc)==set(keys.split()), 'invalid fields')

def number(v):
    require(type(v) is int and 0 <= v <= 2**53-1, 'invalid count')

def hex64(v):
    require(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) is not None, 'invalid digest')

def demo_id(v):
    require(type(v) is str and re.fullmatch(r'demo-[a-z0-9-]{1,40}',v) is not None, 'synthetic identity required')

def acquire(mock, cutoff):
    """Reuse the existing bounded offline REST and Journal paths. No live token."""
    instant(cutoff)
    def exchange(target, headers):
        u=urlsplit(target)
        q={k:int(v[0]) if k in ('page','per_page') else v[0] for k,v in parse_qs(u.query).items()}
        r=mock.get(u.path,q)
        return Wire(r.status,{'Content-Type':'application/json','Link':r.link},encode(r.body))
    transport=Rest(['demo/project'],budget=100,api_version='2022-11-28',exchange=exchange)
    adapter=Adapter(transport,101,'demo/project',page_size=2)
    j=Journal(':memory:')
    try:
        scopes=[]
        facts={}
        for kind in KINDS:
            cp=j.sync(adapter,kind,cutoff,full=True)
            cov=j.coverage('101',kind)[-1]
            require(cov['scope']=='ENUMERATION' and cov['until']==cutoff, 'incomplete acquisition')
            rows=j.rows('101',kind)
            require(all(r['state']=='PRESENT' for r in rows), 'unexpected state')
            facts[kind]={r['rid']:json.loads(r['payload']) for r in rows}
            scopes.append({'source_id':'101','kind':kind,'cutoff':cutoff,
                           'coverage':cov['quality'],'gaps':sorted(cov['gaps']),
                           'anchor':cp['anchor']})
        require(adapter.head()==scopes[1]['anchor'], 'main moved across scope acquisition')
        return facts, scopes
    finally:
        j.close()

def validate(doc):
    fields(doc,'schema synthetic policy cutoff sources metrics projects')
    require(doc['schema']==SCHEMA and doc['synthetic'] is True and doc['policy']==POLICY,'unsupported candidate')
    instant(doc['cutoff'])
    require(type(doc['sources']) is list and len(doc['sources'])==len(KINDS),'source scope')
    for s,k in zip(doc['sources'],KINDS):
        fields(s,'source_id kind cutoff coverage gaps anchor')
        require(s['source_id']=='101' and s['kind']==k and s['cutoff']==doc['cutoff'],'source mismatch')
        require(s['coverage']=='OBSERVED_NOT_EXHAUSTIVE_HISTORY' and s['gaps']==GAPS,'coverage mismatch')
        require((k=='commit' and type(s['anchor']) is str and re.fullmatch('[0-9a-f]{40}',s['anchor'])) or (k!='commit' and s['anchor'] is None),'anchor')
    require(type(doc['projects']) is list and 0<len(doc['projects'])<=1000,'project inventory')
    ids=[]
    for p in doc['projects']:
        fields(p,'id state collaboration')
        demo_id(p['id'])
        require(p['state'] in ('ACTIVE','HOLD','COMPLETED') and (p['collaboration'] is None or type(p['collaboration']) is bool),'project state')
        ids.append(p['id'])
    require(ids==sorted(set(ids)), 'project identity')
    require(type(doc['metrics']) is dict and set(doc['metrics'])==set(METRICS),'metric inventory')
    for name,m in doc['metrics'].items():
        fields(m,'value mode quality basis baseline delta evidence_sha256')
        require(m['mode'] in MODES,'mode')
        demo_id(m['basis'])
        hex64(m['evidence_sha256'])
        mode=m['mode']
        require(m['quality']=={'FULL':'QUALIFIED_SCOPE','BASELINE_DELTA':'QUALIFIED_DISJOINT_DELTA','BASELINE_ONLY':'FROZEN','UNKNOWN':'NOT_AVAILABLE'}[mode],'metric quality')
        if mode=='UNKNOWN':
            require(m['value'] is None and m['baseline'] is None and m['delta'] is None,'unknown is not zero')
        else:
            number(m['value'])
            if mode=='FULL':
                require(m['baseline'] is None and m['delta'] is None,'full cannot add baseline')
            else:
                b=m['baseline']
                fields(b,'id value cutoff scope policy')
                demo_id(b['id']); number(b['value']); demo_id(b['scope'])
                require(b['scope']==m['basis'] and b['policy']==POLICY and instant(b['cutoff'])<=instant(doc['cutoff']),'baseline mismatch')
                if mode=='BASELINE_ONLY':
                    require(m['delta'] is None and m['value']==b['value'],'frozen baseline')
                else:
                    number(m['delta'])
                    require(m['value']==b['value']+m['delta'],'delta arithmetic')
    require(doc['metrics']['PROJECTS']['value']==len(ids),'catalog count')
    return doc

def decode(raw, expected):
    require(type(raw) is bytes and len(raw)<=CAP,'snapshot size')
    hex64(expected)
    require(sha(raw)==expected,'snapshot pin')
    def pairs(xs):
        d={}
        for k,v in xs:
            require(k not in d,'duplicate key')
            d[k]=v
        return d
    doc=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs)
    require(encode(doc)==raw,'noncanonical snapshot')
    return validate(doc)

def semantic(doc):
    """Exclude poll timestamps and main anchor, not qualified metric evidence."""
    validate(doc)
    return digest({'schema':doc['schema'],'policy':doc['policy'],'synthetic':doc['synthetic'],
                   'metrics':doc['metrics'],'projects':doc['projects'],
                   'scopes':[{k:v for k,v in s.items() if k not in ('cutoff','anchor')} for s in doc['sources']]})

def promote_local(path, candidate, candidate_pin, expected_previous):
    """Single-writer synthetic scratch simulation; never a remote publication.
    Production needs an independently trusted previous pin and non-force ref CAS.
    """
    new=decode(candidate,candidate_pin)
    path=Path(path)
    require(path.parent.is_dir() and not path.is_symlink(),'unsafe target')
    old=path.read_bytes() if path.exists() else None
    require((old is None and expected_previous is None) or (old is not None and sha(old)==expected_previous),'stale previous pin')
    if old is not None:
        previous=decode(old,expected_previous)
        require(instant(new['cutoff'])>=instant(previous['cutoff']),'stale cutoff')
        if semantic(new)==semantic(previous):
            return 'NOOP'
        require(instant(new['cutoff'])>instant(previous['cutoff']),'conflicting same cutoff')
    fd,tmp=tempfile.mkstemp(prefix='.snapshot-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(candidate);out.flush();os.fsync(out.fileno())
        require(Path(tmp).read_bytes()==candidate,'stage mismatch')
        require((path.read_bytes() if path.exists() else None)==old,'target changed')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return 'UPDATED'

def build(mock, cutoff):
    from des_snapshot import aggregate
    facts, scopes=acquire(mock,cutoff)
    doc=aggregate(facts,scopes,cutoff)
    validate(doc)
    return encode(doc)

def main():
    parser=argparse.ArgumentParser(description='FC08 fixed synthetic provider only')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from fixture import Mock,T2
    mock=Mock();mock.advance()
    raw=build(mock,T2)
    with args.output.open('xb') as f:f.write(raw)
    print('SYNTHETIC_SNAPSHOT_SHA256='+sha(raw))
    print('SEMANTIC_SHA256='+semantic(decode(raw,sha(raw))))
    print('LIVE=false PUBLICATION=false')

if __name__=='__main__':
    main()
