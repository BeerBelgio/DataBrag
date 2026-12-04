"""Conditional publication candidate, exercised only against isolated bare Git.
The production network binding and actual publication remain unauthorized.
"""
import os
import subprocess
from pathlib import Path
from memory import require, instant
from operational_snapshot import decode, semantic
from snapshot_provider import sha, hex64

REF='refs/heads/snapshot-output'
PATH='snapshots/current.json'

def git(cwd,*args,data=None):
    env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
             GIT_AUTHOR_NAME='FC08 synthetic',GIT_AUTHOR_EMAIL='synthetic@example.invalid',
             GIT_COMMITTER_NAME='FC08 synthetic',GIT_COMMITTER_EMAIL='synthetic@example.invalid',
             GIT_TERMINAL_PROMPT='0')
    # Tests do not use ambient Git index or repository overrides.
    for k in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'):
        env.pop(k,None)
    p=subprocess.run(['git','-C',str(cwd),*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,timeout=20)
    require(p.returncode==0,'git operation rejected')
    return p.stdout

def local_remote(path):
    p=Path(path).resolve()
    require(p.is_dir() and git(p,'rev-parse','--is-bare-repository').strip()==b'true','isolated bare remote required')
    return str(p)

def ref(work,remote):
    rows=git(work,'ls-remote','--refs',local_remote(remote),REF).decode().splitlines()
    require(len(rows)<=1,'ambiguous output ref')
    if not rows:return None
    oid,name=rows[0].split('\t')
    require(name==REF,'wrong ref')
    return oid

def read(work,remote,expected,expected_pin):
    """Pin commit and exact snapshot bytes independently of mutable branch tip."""
    require(ref(work,remote)==expected,'stale output ref')
    git(work,'fetch','--no-tags',local_remote(remote),expected)
    output_file(work,expected)
    raw=git(work,'show',expected+':'+PATH)
    return raw,decode(raw,expected_pin)

def output_file(work,oid):
    rows=git(work,'ls-tree','-r',oid).decode().splitlines()
    require(len(rows)==1 and rows[0].startswith('100644 blob ') and rows[0].endswith('\t'+PATH),'output allowlist')
    return git(work,'show',oid+':'+PATH)

def transition(work,remote,expected,previous_pin,candidate,candidate_pin):
    new=decode(candidate,candidate_pin)
    require(ref(work,remote)==expected,'stale expected head')
    if expected is not None:
        raw,old=read(work,remote,expected,previous_pin)
        # Compare per-source cutoff, not just global max; require same scope.
        a={(s['source_id'],s['kind']):s['cutoff'] for s in old['sources']}
        b={(s['source_id'],s['kind']):s['cutoff'] for s in new['sources']}
        require(a.keys()==b.keys(),'scope change requires separate authority')
        require(all(instant(b[k])>=instant(a[k]) for k in a),'regressed source cutoff')
        require(old['policy']==new['policy'],'policy change')
        if semantic(new)==semantic(old):
            return 'NOOP'
        require(instant(new['cutoff'])>instant(old['cutoff']),'conflicting cutoff')
    else:
        require(previous_pin is None,'unexpected seed pin')
    return 'UPDATED'

def prepare(work,remote,expected,previous_pin,candidate,candidate_pin):
    if transition(work,remote,expected,previous_pin,candidate,candidate_pin)=='NOOP':
        return None
    blob=git(work,'hash-object','-w','--stdin',data=candidate).decode().strip()
    sub=git(work,'mktree',data=('100644 blob '+blob+'\tcurrent.json\n').encode()).decode().strip()
    tree=git(work,'mktree',data=('040000 tree '+sub+'\tsnapshots\n').encode()).decode().strip()
    args=['commit-tree',tree]
    if expected is not None:args+=['-p',expected]
    oid=git(work,*args,data=b'FC08 synthetic snapshot output\n').decode().strip()
    return oid

def publish(work,remote,expected,oid,previous_pin,candidate,candidate_pin):
    """Separate exact-parent non-force push: server rejects sibling races.
    For seed, absent-ref race fails because unrelated root is non-fast-forward.
    No force push, auto-retry, or real GitHub credentials.
    """
    action=transition(work,remote,expected,previous_pin,candidate,candidate_pin)
    if action=='NOOP':
        require(oid is None,'unexpected commit for no-op')
        return 'NOOP'
    require(type(oid) is str and len(oid)==40,'missing prepared commit')
    parents=git(work,'rev-list','--parents','-n','1',oid).decode().split()
    require(parents==([oid] if expected is None else [oid,expected]),'not direct successor')
    raw=output_file(work,oid)
    require(raw==candidate and sha(raw)==candidate_pin,'candidate substitution')
    decode(raw,candidate_pin)
    require(ref(work,remote)==expected,'stale expected head')
    git(work,'push','--porcelain',local_remote(remote),oid+':'+REF)
    require(ref(work,remote)==oid,'uncertain concurrent outcome')
    return 'UPDATED'
