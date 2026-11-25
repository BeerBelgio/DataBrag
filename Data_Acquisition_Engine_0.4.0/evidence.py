"""Generic evidence and coverage journal. No source-specific attribution policy."""
import json, os, stat, sqlite3
from pathlib import Path
from contextlib import contextmanager, closing
from memory import Memory, require, instant, digest, canonical, validate_resource, validate_scope, Blocked

def receipt_facts(receipts):
    # Timings and quota are measurement metadata, not evidence identity.
    return [{k:r[k] for k in ('request_sha256','status','bytes','sha256')} for r in receipts]

class Journal(Memory):
    def __init__(self,path,*,source_root=None,overlap=300):
        require(type(overlap)==int and 0<=overlap<=86400,'invalid overlap')
        self.overlap=overlap
        if str(path)!=':memory:':
            require(source_root is not None,'explicit source root required')
            p=Path(path).absolute();root=Path(source_root).resolve();parent=p.parent.resolve()
            require(parent!=root and not parent.is_relative_to(root),'database must be outside source tree')
            require(parent.is_dir() and not p.is_symlink(),'invalid private database path')
            require(os.name=='posix' and stat.S_IMODE(parent.stat().st_mode)&0o077==0,'private directory (0700) required')
            for candidate in (p,Path(str(p)+'-wal'),Path(str(p)+'-shm')):
                if candidate.exists() or candidate.is_symlink():require(not candidate.is_symlink() and candidate.is_file() and candidate.stat().st_nlink==1 and stat.S_IMODE(candidate.stat().st_mode)&0o077==0,'unsafe database file')
            if not p.exists():
                fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
            # Do not implicitly upgrade a populated earlier experimental database.
            with closing(sqlite3.connect(str(p))) as probe:
                tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                require(not tables or {'coverage','evidence_log'}<=tables,'explicit migration required; use a fresh database')
        super().__init__(path)
        self.db.executescript('''CREATE TABLE IF NOT EXISTS coverage(repo TEXT,kind TEXT,revision INTEGER,record TEXT,PRIMARY KEY(repo,kind,revision));
        CREATE TABLE IF NOT EXISTS evidence_log(seq INTEGER PRIMARY KEY,repo TEXT,kind TEXT,rid TEXT,channel TEXT,observed_at TEXT,fingerprint TEXT,record TEXT);
        CREATE INDEX IF NOT EXISTS evidence_scope ON evidence_log(repo,kind,rid,channel,seq);''')
    @contextmanager
    def tx(self):
        if not self.db.in_transaction:
            with super().tx():yield
        else:
            self.db.execute('SAVEPOINT nested_apply')
            try:yield;self.db.execute('RELEASE nested_apply')
            except BaseException:
                self.db.execute('ROLLBACK TO nested_apply');self.db.execute('RELEASE nested_apply');raise
    def window(self,repo,kind,upper,overlap=None):return super().window(repo,kind,upper,self.overlap if overlap is None else overlap)
    def snapshot(self):
        out=super().snapshot()
        for t in ('coverage','evidence_log'):out[t]=[list(r) for r in self.db.execute('SELECT * FROM '+t+' ORDER BY rowid')]
        return out
    def coverage(self,repo,kind):return [json.loads(r[0]) for r in self.db.execute('SELECT record FROM coverage WHERE repo=? AND kind=? ORDER BY revision',(repo,kind))]
    def evidence(self,repo,kind,rid,channel):return [dict(r) for r in self.db.execute('SELECT * FROM evidence_log WHERE repo=? AND kind=? AND rid=? AND channel=? ORDER BY seq',(repo,kind,rid,channel))]
    def append_evidence(self,repo,kind,rid,channel,at,record):
        require(self.db.in_transaction,'evidence requires transaction');validate_scope(repo,kind);instant(at);validate_resource(kind,rid);fp=digest(record)
        old=self.evidence(repo,kind,rid,channel)
        if old:
            require(instant(at)>=instant(old[-1]['observed_at']),'stale evidence')
            require(at!=old[-1]['observed_at'] or fp==old[-1]['fingerprint'],'same-time evidence conflict')
            if fp==old[-1]['fingerprint']:return
        self.db.execute('INSERT INTO evidence_log(repo,kind,rid,channel,observed_at,fingerprint,record) VALUES(?,?,?,?,?,?,?)',(repo,kind,rid,channel,at,fp,canonical(record)))
    def apply_observed(self,repo,kind,batch,coverage,*,fault=False):
        with self.tx():
            cp=self.apply(repo,kind,**batch)
            for r in batch['rows']:
                if kind=='commit':self.append_evidence(repo,kind,r['id'],'account_association',batch['until'],r['evidence']['account_association'])
            self.db.execute('INSERT INTO coverage VALUES(?,?,?,?)',(repo,kind,cp['revision'],canonical(coverage)))
            require(not fault,'injected evidence transaction failure')
        return cp
    def sync(self,adapter,kind,until,*,full=False,fault=False):
        w=self.window(adapter.repo,kind,until);offset=len(getattr(adapter.transport,'receipts',[]))
        try:batch=adapter.collect(self,kind,until,full=full)
        except (KeyError,TypeError,AttributeError,IndexError) as e:raise Blocked('invalid/partial response') from e
        require(w['expected']==batch['expected'],'checkpoint changed during collection')
        if kind=='run':
            prior={r['rid']:json.loads(r['payload']) for r in self.rows(adapter.repo,kind)}
            for r in batch['rows']:
                old=prior.get(r['id']);require(not old or r['payload']['run_attempt']>=old['run_attempt'],'run attempt regression')
        coverage={'until':until,'since':None if batch['complete'] else w['since'],'scope':'ENUMERATION' if batch['complete'] else ('PINNED_MAIN_ANCESTRY' if kind=='commit' else 'UPDATED_WINDOW'), 'quality':'OBSERVED_NOT_EXHAUSTIVE_HISTORY','gaps':['BETWEEN_POLLS','ACCESS_VISIBILITY','API_NOT_SNAPSHOT_ISOLATED']+(['LATE_OUTSIDE_WINDOW'] if kind=='pr' and not batch['complete'] else []),'count':len(batch['rows']),'anchor':batch['anchor'],'identity_refresh':'EXPLICIT_ONLY' if kind=='commit' else None,'transport_receipts':getattr(adapter.transport,'receipts',[])[offset:]}
        return self.apply_observed(adapter.repo,kind,batch,coverage,fault=fault)
    def refresh_commit(self,adapter,sha,at):
        """Explicit re-observation, not automatic credit; never rewrite Git metadata."""
        validate_resource('commit',sha);instant(at);cp=self.checkpoint(adapter.repo,'commit')
        require(cp['cutoff'] and instant(at)>=instant(cp['cutoff']),'stale refresh')
        old=next((r for r in self.rows(adapter.repo,'commit') if r['rid']==sha),None);require(old is not None,'unknown commit')
        offset=len(getattr(adapter.transport,'receipts',[]));start=adapter.guard()
        def read():
            raw=adapter.get(adapter.base+'/commits/'+sha).body
            r=adapter.row('commit',raw,at);require(r['id']==sha and canonical(r['payload'])==old['payload'],'immutable commit drift')
            return r['evidence']['account_association']
        account=adapter.stable(read);require(adapter.guard()==start,'repository drift')
        with self.tx():
            require(self.checkpoint(adapter.repo,'commit')==cp,'stale checkpoint')
            self.append_evidence(adapter.repo,'commit',sha,'account_association',at,account)
            receipts=receipt_facts(getattr(adapter.transport,'receipts',[])[offset:])
            if receipts:self.append_evidence(adapter.repo,'commit',sha,'account_refresh_receipts',at,{'receipts':receipts,'association_sha256':digest(account)})
        return account
