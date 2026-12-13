"""Local native observations, NOT self-authorizing VERIFIED receipts.
Existing project tool/runner supplies a stable event ID once, not per retry.
No network, tracker, raw log in receipt, or new database.
"""
import argparse, hashlib, json, os, platform, re, stat, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone
from mc01_candidate import checked, digest, encode, group, oid, pin, require, utc, SOURCES
from recovery_operational import fact
from evidence import Journal

SCHEMA='mc02-local-receipt/1'
KINDS={'build':'BUILDS','revision':'REVISIONS','test':'TEST SESSIONS'}
CHANNEL='mc02_local_receipt/v1'
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}')
ROLES={'OWNER','OWNER_DELEGATED'}
def ident(v):return isinstance(v,str) and ID.fullmatch(v) is not None
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def file_hash(p):
    p=Path(p);require(p.is_file() and not p.is_symlink(),'regular artifact file required')
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def receipt(spec,artifact,evidence,before,start,end,outcome,environment):
    r=dict(spec,schema=SCHEMA,artifact=artifact,evidence=evidence,before=before,started_at=start,completed_at=end,outcome=outcome,environment=environment)
    return validate(r)
def validate(r):
    require(set(r)==set('schema project kind native epoch mandate role source artifact evidence before started_at completed_at outcome environment'.split()) and r['schema']==SCHEMA,'receipt schema')
    require(ident(r['project']) and not r['project'].isdecimal() and ident(r['native']) and r['kind'] in KINDS and digest(r['epoch']) and digest(r['mandate']) and r['role'] in ROLES,'receipt identity')
    require(r['source'] is None or set(r['source'])=={'repository','head'} and r['source']['repository'] in SOURCES and oid(r['source']['head']),'source binding')
    require((r['artifact'] is None or digest(r['artifact'])) and digest(r['evidence']) and (r['before'] is None or digest(r['before'])) and utc(r['started_at'])<=utc(r['completed_at']) and r['outcome'] in ('PASS','FAIL','INCONCLUSIVE'),'observation')
    e=r['environment'];require(set(e)=={'os','arch','toolchain'} and e['os'] in ('Darwin','Linux') and e['arch'] in ('arm64','aarch64','x86_64','AMD64') and digest(e['toolchain']),'environment')
    require(r['kind']=='revision' or r['before'] is None,'before only for revision')
    return r
def identity(r):return group(r['project'],r['kind'],r['native'])
def load(path):
    def pairs(xs):
        d={}
        for k,v in xs:require(k not in d,'duplicate key');d[k]=v
        return d
    p=Path(path);require(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=65536,'bounded regular JSON')
    return json.loads(p.read_bytes(),object_pairs_hook=pairs)

def qualify(r,rp,d,dp,bp,authority,at):
    """External verifier/authority pins must come from trusted custody, not
    the receipt or a notification. A hash is integrity, not authentication.
    Native runner outcome alone never grants credit.
    """
    r=validate(checked(r,rp));d=checked(d,dp)
    require(set(d)==set('schema receipt boundary authority epoch verifier evidence verdict relation anchor'.split()) and d['schema']=='mc02-local-decision/1'
            and d['receipt']==rp and d['boundary']==bp and d['authority']==authority and d['epoch']==r['epoch'] and digest(d['verifier']) and digest(d['evidence'])
            and d['verdict'] in ('ELIGIBLE','EXCLUDED','REVIEW') and utc(r['completed_at'])<=utc(at),'independent decision binding')
    anchor=d['anchor']
    if anchor is not None:require(set(anchor)=={'repository','head'} and anchor['repository'] in SOURCES and oid(anchor['head']),'Journal anchor')
    relation=d['relation'];g=identity(r)
    if r['kind']=='build':
        require(isinstance(relation,dict) and set(relation)=={'kind','proof'} and digest(relation['proof']) and relation['kind'] in ('DISTINCT_LOCAL','PAGES_HEAD'),'build crosswalk required')
        if relation['kind']=='PAGES_HEAD':
            require(r['source'] is not None and SOURCES[r['source']['repository']] is not None,'Pages crosswalk source')
            g=group(r['source']['repository'],'run',r['source']['head'])
    else:require(relation is None,'crosswalk only for build')
    if d['verdict']=='ELIGIBLE':
        require(digest(r['artifact']),'verified artifact required')
        if r['kind']=='build':require(r['outcome']=='PASS','failed/inconclusive build not delivered')
        if r['kind']=='revision':require(r['outcome']=='PASS' and digest(r['before']) and r['before']!=r['artifact'],'not a verified distinct revision')
        if r['kind']=='test':require(r['outcome'] in ('PASS','FAIL'),'session requires conclusive result')
    f=fact(r['project'],r['kind'],r['native'],g,rp,'candidate' if d['verdict']=='ELIGIBLE' else 'support')
    return dict(metric=KINDS[r['kind']],scope='local:'+r['project'],kind=r['kind'],group=g,native=identity(r),fact=pin(f),decision=dp,verdict=d['verdict'],boundary=bp,authority=authority,epoch=r['epoch'])
def journal_retain(j,r,rp,d,dp,bp,authority,at):
    """Use existing Journal evidence channel and real observed Git anchor.
    Never fabricate a numeric repo for a local project. No schema migration.
    Standalone receipts can remain in existing Recovery local evidence until
    DES approves a real catalogue anchor or a compatible Journal contract.
    """
    q=qualify(r,rp,d,dp,bp,authority,at);a=d['anchor']
    require(type(j) is Journal and a is not None,'existing Journal anchor required')
    require(j.checkpoint(a['repository'],'commit') is not None and any(x['rid']==a['head'] for x in j.rows(a['repository'],'commit')),'unobserved Journal anchor')
    record=dict(receipt=rp,decision=dp,identity=q['native'],fact=q['fact'])
    with j.tx():
        rows=j.evidence(a['repository'],'commit',a['head'],CHANNEL)
        for old in rows:
            v=json.loads(old['record'])
            if v['identity']==q['native']:
                require(v==record,'conflicting receipt identity');return q
        j.append_evidence(a['repository'],'commit',a['head'],CHANNEL,at,record)
    return q

def atomic_write(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def capture(spec,artifact,toolchain,outdir,argv,*,stdout=None):
    """Wrap one existing delivery, revision or complete test-session command.
    Callers keep native ID across retries. A reservation blocks blind replay
    after interruption; original logs remain with the normal runner.
    """
    require(set(spec)=={'project','kind','native','epoch','mandate','role','source'} and argv and digest(toolchain),'capture inputs')
    env=dict(os=platform.system(),arch=platform.machine(),toolchain=toolchain)
    start=now();before=file_hash(artifact) if spec['kind']=='revision' else None
    tested=file_hash(artifact) if spec['kind']=='test' else None
    receipt(spec,tested,'0'*64,before,start,start,'INCONCLUSIVE',env)
    root=Path(outdir);require(root.is_dir() and not root.is_symlink() and stat.S_IMODE(root.stat().st_mode)&0o077==0,'existing private evidence directory required (0700)')
    key=group(spec['project'],spec['kind'],spec['native'])
    target=root/(key+'.json');pending=root/(key+'.pending')
    if target.exists():
        r=validate(load(target));require(all(r[k]==v for k,v in spec.items()) and r['environment']==env,'receipt identity conflict')
        return r
    atomic_write(pending,encode(dict(identity=key,spec=pin(spec),started_at=start)))
    h=hashlib.sha256()
    with subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
        for data in iter(lambda:proc.stdout.read(65536),b''):
            h.update(data)
            if stdout is not None:stdout.write(data);stdout.flush()
        code=proc.wait()
    artifact_sha=file_hash(artifact) if Path(artifact).is_file() else None
    outcome='PASS' if code==0 else 'FAIL' if code>0 else 'INCONCLUSIVE'
    if spec['kind']=='test' and artifact_sha!=tested:outcome='INCONCLUSIVE'
    r=receipt(spec,artifact_sha,h.hexdigest(),before,start,now(),outcome,env)
    # A complete immutable receipt is written before clearing the reservation.
    atomic_write(target,encode(r));pending.unlink()
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spec',required=True);p.add_argument('--artifact',required=True);p.add_argument('--toolchain-sha256',required=True);p.add_argument('--evidence-dir',required=True);p.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args();argv=a.command[1:] if a.command and a.command[0]=='--' else a.command
    r=capture(load(a.spec),a.artifact,a.toolchain_sha256,a.evidence_dir,argv,stdout=sys.stdout.buffer)
    print('MC02_LOCAL_OBSERVED '+pin(r),file=sys.stderr)
    return 0 if r['outcome']=='PASS' else 1 if r['outcome']=='FAIL' else 2
if __name__=='__main__':raise SystemExit(main())
