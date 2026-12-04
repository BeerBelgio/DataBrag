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

class _Writer:
    def __init__(self, branch, run, decoder=decode, semantics=semantic):
        self.branch = branch
        self.run = run
        self.decode = decoder
        self.semantic = semantics

    def ref(self,work,address):
        rows=self.run(work,'ls-remote','--refs',address,self.branch).decode().splitlines()
        require(len(rows)<=1,'ambiguous output ref')
        if not rows:return None
        oid,name=rows[0].split('\t')
        require(name==self.branch,'wrong ref')
        return oid

    def read(self,work,address,expected,expected_pin):
        """Pin commit and exact snapshot bytes independently of mutable branch tip."""
        require(self.ref(work,address)==expected,'stale output ref')
        self.run(work,'fetch','--no-tags',address,expected)
        raw=self.output_file(work,expected)
        return raw,self.decode(raw,expected_pin)

    def output_file(self,work,oid):
        rows=self.run(work,'ls-tree','-r',oid).decode().splitlines()
        require(len(rows)==1 and rows[0].startswith('100644 blob ') and rows[0].endswith('\t'+PATH),'output allowlist')
        return self.run(work,'show',oid+':'+PATH)

    def transition(self,work,address,expected,previous_pin,candidate,candidate_pin):
        new=self.decode(candidate,candidate_pin)
        require(self.ref(work,address)==expected,'stale expected head')
        if expected is not None:
            raw,old=self.read(work,address,expected,previous_pin)
            # Compare per-source cutoff, not just global max; require same scope.
            a={(s['source_id'],s['kind']):s['cutoff'] for s in old['sources']}
            b={(s['source_id'],s['kind']):s['cutoff'] for s in new['sources']}
            require(a.keys()==b.keys(),'scope change requires separate authority')
            require(all(instant(b[k])>=instant(a[k]) for k in a),'regressed source cutoff')
            require(old['policy']==new['policy'],'policy change')
            if self.semantic(new)==self.semantic(old):
                return 'NOOP'
            require(instant(new['cutoff'])>instant(old['cutoff']),'conflicting cutoff')
        else:
            require(previous_pin is None,'unexpected seed pin')
        return 'UPDATED'

    def prepare(self,work,address,expected,previous_pin,candidate,candidate_pin):
        if self.transition(work,address,expected,previous_pin,candidate,candidate_pin)=='NOOP':
            return None
        blob=self.run(work,'hash-object','-w','--stdin',data=candidate).decode().strip()
        sub=self.run(work,'mktree',data=('100644 blob '+blob+'\tcurrent.json\n').encode()).decode().strip()
        tree=self.run(work,'mktree',data=('040000 tree '+sub+'\tsnapshots\n').encode()).decode().strip()
        args=['commit-tree',tree]
        if expected is not None:args+=['-p',expected]
        oid=self.run(work,*args,data=b'FC08 snapshot output\n').decode().strip()
        return oid

    def publish(self,work,address,expected,oid,previous_pin,candidate,candidate_pin):
        """Separate exact-parent non-force push: server rejects sibling races.
        For seed, absent-ref race fails because unrelated root is non-fast-forward.
        No force push, auto-retry, or real GitHub credentials.
        """
        action=self.transition(work,address,expected,previous_pin,candidate,candidate_pin)
        if action=='NOOP':
            require(oid is None,'unexpected commit for no-op')
            require(self.ref(work,address)==expected,'stale NOOP')
            return 'NOOP'
        require(type(oid) is str and len(oid)==40,'missing prepared commit')
        parents=self.run(work,'rev-list','--parents','-n','1',oid).decode().split()
        require(parents==([oid] if expected is None else [oid,expected]),'not direct successor')
        raw=self.output_file(work,oid)
        require(raw==candidate and sha(raw)==candidate_pin,'candidate substitution')
        self.decode(raw,candidate_pin)
        require(self.ref(work,address)==expected,'stale expected head')
        self.run(work,'push','--porcelain',address,oid+':'+self.branch)
        self.read(work,address,oid,candidate_pin)
        require(self.ref(work,address)==oid,'uncertain concurrent outcome')
        return 'UPDATED'


_local = _Writer(REF,git)

def ref(work,remote):
    return _local.ref(work,local_remote(remote))

def read(work,remote,expected,expected_pin):
    return _local.read(work,local_remote(remote),expected,expected_pin)

def output_file(work,oid):
    return _local.output_file(work,oid)

def transition(work,remote,expected,previous_pin,candidate,candidate_pin):
    return _local.transition(work,local_remote(remote),expected,previous_pin,candidate,candidate_pin)

def prepare(work,remote,expected,previous_pin,candidate,candidate_pin):
    return _local.prepare(work,local_remote(remote),expected,previous_pin,candidate,candidate_pin)

def publish(work,remote,expected,oid,previous_pin,candidate,candidate_pin):
    return _local.publish(work,local_remote(remote),expected,oid,previous_pin,candidate,candidate_pin)
