"""PRIVATE OFFLINE experimental acquisition register. No network or production paths."""
import hashlib, json, sqlite3
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager

class Blocked(ValueError): pass

def require(ok, message):
    if not ok: raise Blocked(message)

def canonical(x): return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
def digest(x): return hashlib.sha256(canonical(x).encode()).hexdigest()
def instant(x):
    try:
        require(isinstance(x,str) and x.endswith('Z'), 'UTC required')
        d=datetime.fromisoformat(x[:-1]+'+00:00')
        require(d.tzinfo==timezone.utc and d.isoformat(timespec='seconds').replace('+00:00','Z')==x, 'canonical second UTC required')
        return d
    except (ValueError, TypeError, AttributeError) as e: raise Blocked('invalid UTC checkpoint') from e

def iso(d): return d.isoformat(timespec='seconds').replace('+00:00','Z')
KINDS={'commit','branch','pr','release','run','repository'}
REMOVALS={'UNREACHABLE','REMOVED','REVIEW_REQUIRED'}
# Resource ID is source-provided stable identity, not a display name or title.
# Commit=SHA; branch=full ref; PR/release/run=numeric ID as string; repository=stable ID.
def validate_scope(repo,kind):
    require(isinstance(repo,str) and repo.isdecimal() and int(repo)>0, 'stable repo ID required')
    require(kind in KINDS,'unsupported source kind')
def validate_resource(kind,rid):
    require(isinstance(rid,str) and rid and len(rid)<=1024,'invalid resource ID')
    if kind=='commit': require(len(rid)==40 and all(c in '0123456789abcdef' for c in rid),'invalid SHA')
    if kind=='branch': require(rid.startswith('refs/heads/') and len(rid)>11,'invalid branch ref')
    if kind in {'pr','release','run','repository'}: require(rid.isdecimal() and int(rid)>0,'numeric source ID required')

class Memory:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=5,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS checkpoints(repo TEXT,kind TEXT,revision INTEGER,cutoff TEXT,anchor TEXT,
          PRIMARY KEY(repo,kind));
        CREATE TABLE IF NOT EXISTS resources(repo TEXT,kind TEXT,rid TEXT,state TEXT,payload TEXT,first_seen TEXT,last_seen TEXT,source_at TEXT,
          PRIMARY KEY(repo,kind,rid));
        CREATE TABLE IF NOT EXISTS observations(seq INTEGER PRIMARY KEY,repo TEXT,kind TEXT,rid TEXT,action TEXT,
          observed_at TEXT,source_at TEXT,payload TEXT,evidence TEXT,previous_seq INTEGER,
          UNIQUE(repo,kind,rid,seq));
        CREATE TABLE IF NOT EXISTS deliveries(repo TEXT,kind TEXT,eid TEXT,fingerprint TEXT,PRIMARY KEY(repo,kind,eid));
        CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY,observation_seq INTEGER REFERENCES observations(seq),
          fingerprint TEXT,decision TEXT);
        CREATE TABLE IF NOT EXISTS corrections(id TEXT PRIMARY KEY,observation_seq INTEGER REFERENCES observations(seq),
          approved_ref TEXT,reason TEXT,recorded_at TEXT);
        ''')
    def close(self): self.db.close()
    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK');raise
    def checkpoint(self,repo,kind):
        validate_scope(repo,kind)
        r=self.db.execute('SELECT revision,cutoff,anchor FROM checkpoints WHERE repo=? AND kind=?',(repo,kind)).fetchone()
        return dict(r) if r else {'revision':0,'cutoff':None,'anchor':None}
    def window(self,repo,kind,upper,overlap=300):
        c=self.checkpoint(repo,kind); u=instant(upper)
        require(isinstance(overlap,int) and 0<=overlap<=86400,'invalid overlap')
        require(not c['cutoff'] or u>=instant(c['cutoff']),'time regression')
        return {'expected':c['revision'],'since':iso(instant(c['cutoff'])-timedelta(seconds=overlap)) if c['cutoff'] else None,'until':upper,'anchor':c['anchor']}
    def rows(self,repo,kind):
        return [dict(x) for x in self.db.execute('SELECT * FROM resources WHERE repo=? AND kind=? ORDER BY rid',(repo,kind))]
    def history(self,repo,kind):
        return [dict(x) for x in self.db.execute('SELECT * FROM observations WHERE repo=? AND kind=? ORDER BY seq',(repo,kind))]
    def snapshot(self):
        return {t:[list(r) for r in self.db.execute('SELECT * FROM '+t+' ORDER BY rowid')] for t in ['checkpoints','resources','observations','deliveries','approvals','corrections']}
    def _record(self,repo,kind,rid,action,at,source_at,payload,evidence):
        prior=self.db.execute('SELECT max(seq) FROM observations WHERE repo=? AND kind=? AND rid=?',(repo,kind,rid)).fetchone()[0]
        return self.db.execute('INSERT INTO observations(repo,kind,rid,action,observed_at,source_at,payload,evidence,previous_seq) VALUES(?,?,?,?,?,?,?,?,?)',
            (repo,kind,rid,action,at,source_at,canonical(payload),canonical(evidence),prior)).lastrowid
    def apply(self,repo,kind,*,expected,until,rows,complete=False,enumeration_verified=False,anchor=None,
              removals=(),source_ok=True,stable=True,fault=None):
        """Apply only a validated bounded source result; caller supplies coverage proof.
        complete means entire exact scope, never just a complete time-window page set.
        Explicit removal requires source evidence, not absence in delta.
        Stable is a mock/adapter assertion, not itself proof of real API consistency.
        """
        validate_scope(repo,kind);instant(until)
        require(source_ok and stable,'source failure or drift')
        require(not complete or enumeration_verified,'complete scan lacks coverage verification')
        require(isinstance(expected,int) and expected>=0,'invalid checkpoint revision')
        require(isinstance(rows,list) and isinstance(removals,(tuple,list)),'invalid source result')
        if kind=='commit': validate_resource(kind,anchor)
        else: require(anchor is None,'anchor only valid for commit scope')
        ids=set(); gone=set()
        for r in rows:
            require(isinstance(r,dict) and set(r)=={'id','payload','source_at','evidence'},'invalid observation fields')
            validate_resource(kind,r['id']);require(r['id'] not in ids,'duplicate resource in batch');ids.add(r['id'])
            require(isinstance(r['payload'],dict) and r['payload'],'missing payload')
            if kind=='repository': require(r['id']==repo,'repository scope mismatch')
            if r['source_at'] is not None: require(instant(r['source_at'])<=instant(until),'future source observation')
            elif kind!='commit': require(complete,'mutable delta lacks source timestamp; reconcile')
            require(isinstance(r['evidence'],dict) and r['evidence'].get('ref'),'missing evidence reference')
        for r in removals:
            require(isinstance(r,dict) and set(r)=={'id','delivery_id','source_at','evidence'},'invalid removal fields')
            validate_resource(kind,r['id']);require(r['id'] not in ids and r['id'] not in gone,'conflicting removal');gone.add(r['id'])
            require(isinstance(r['delivery_id'],str) and r['delivery_id'],'missing stable delivery ID')
            if r['source_at'] is not None: require(instant(r['source_at'])<=instant(until),'future removal')
            require(isinstance(r['evidence'],dict) and r['evidence'].get('ref') and r['evidence'].get('verified') is True,'unverified removal')
            self._validate_explicit_removal(repo,kind,r,until)
        with self.tx():
            cp=self.checkpoint(repo,kind)
            require(cp['revision']==expected,'stale checkpoint; reacquire')
            require(not cp['cutoff'] or instant(until)>=instant(cp['cutoff']),'checkpoint regression')
            current={r['rid']:r for r in self.rows(repo,kind)}
            require(expected>0 or complete,'initial acquisition requires complete verified scope')
            for r in rows:
                rid=r['id']; p=canonical(r['payload']); old=current.get(rid)
                # Older data in an overlapping query cannot overwrite newer versions.
                if old:
                    last=old['source_at']
                    if last and r['source_at'] and instant(r['source_at'])<instant(last):
                        if old['state']!='PRESENT' or old['payload']!=p: raise Blocked('stale resource version; reconcile')
                    if last and r['source_at']==last and old['payload']!=p and not complete:
                        raise Blocked('same-second conflicting version; reconcile')
                    if old['state']!='PRESENT':
                        latest=self.db.execute('SELECT source_at,observed_at FROM observations WHERE repo=? AND kind=? AND rid=? ORDER BY seq DESC LIMIT 1',(repo,kind,rid)).fetchone()
                        if not complete and latest and (not latest[0] or not r['source_at'] or instant(r['source_at'])<=instant(latest[0])): raise Blocked('stale or unorderable reappearance; reconcile')
                    if kind=='commit' and old['payload']!=p: raise Blocked('immutable Git metadata drift')
                action='FIRST_OBSERVED' if not old else 'REAPPEARED' if old['state']!='PRESENT' else 'UPDATED' if old['payload']!=p or (old['source_at'] and r['source_at'] and instant(r['source_at'])>instant(old['source_at'])) else None
                if action:self._record(repo,kind,rid,action,until,r['source_at'],r['payload'],r['evidence'])
                version=max([x for x in (r['source_at'],old['source_at'] if old else None) if x],default=None)
                self.db.execute('INSERT INTO resources VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(repo,kind,rid) DO UPDATE SET state=excluded.state,payload=excluded.payload,last_seen=excluded.last_seen,source_at=excluded.source_at',
                    (repo,kind,rid,'PRESENT',p,until,until,version))
            # Absence in a delta is never deletion. Complete scan supports absence observation,
            # not exact deletion time or cause. Repository/release disappearance needs review.
            if complete:
                gone_ids=set(current)-ids-gone
                for rid in sorted(gone_ids):
                    if current[rid]['state']=='PRESENT': self._remove(repo,kind,rid,until,None,{'ref':'verified-complete-enumeration','verified':True},explicit=False)
            for r in removals:
                rid=r['id'];eid=r['delivery_id'];finger=digest(r)
                prev=self.db.execute('SELECT fingerprint FROM deliveries WHERE repo=? AND kind=? AND eid=?',(repo,kind,eid)).fetchone()
                old=current.get(rid)
                if prev:
                    require(prev[0]==finger,'delivery fingerprint conflict')
                    self._replay_explicit_removal(repo,kind,r,until,old,complete)
                    continue
                self._apply_explicit_removal(repo,kind,r,until,old,complete)
                self.db.execute('INSERT INTO deliveries VALUES(?,?,?,?)',(repo,kind,eid,finger))
            if fault=='before_checkpoint': raise Blocked('injected interruption')
            self.db.execute('INSERT INTO checkpoints VALUES(?,?,?,?,?) ON CONFLICT(repo,kind) DO UPDATE SET revision=excluded.revision,cutoff=excluded.cutoff,anchor=excluded.anchor',
                (repo,kind,expected+1,until,anchor))
            if fault=='after_checkpoint': raise Blocked('injected interruption')
        return self.checkpoint(repo,kind)
    def _validate_explicit_removal(self,repo,kind,record,until):
        # Low-level Memory retains its original experimental contract.
        pass
    def _replay_explicit_removal(self,repo,kind,record,until,old,complete):
        pass
    def _apply_explicit_removal(self,repo,kind,record,until,old,complete):
        if old:
            last=old['source_at']
            if last and record['source_at'] and instant(record['source_at'])<instant(last): raise Blocked('stale removal; reconcile')
        return self._remove(repo,kind,record['id'],until,record['source_at'],record['evidence'],explicit=True)
    def _remove(self,repo,kind,rid,at,source_at,evidence,explicit):
        old=self.db.execute('SELECT * FROM resources WHERE repo=? AND kind=? AND rid=?',(repo,kind,rid)).fetchone()
        # A removal of an unobserved object does not invent its creation or credit.
        if kind in {'repository','release'}: state='REVIEW_REQUIRED'
        elif kind=='commit': state='UNREACHABLE' # not proof Git object deleted
        elif explicit: state='REMOVED'
        else: state='REVIEW_REQUIRED' # absence != verified deletion, including PRs
        action=state if old else 'REMOVAL_WITHOUT_PRIOR_OBSERVATION'
        if old and old['state']==state:return # a second delivery is evidence, not another lifecycle transition
        payload=json.loads(old['payload']) if old else {}
        seq=self._record(repo,kind,rid,action,at,source_at,payload,evidence)
        if old:
            version=max([x for x in (old['source_at'],source_at) if x],default=None)
            self.db.execute('UPDATE resources SET state=?,last_seen=?,source_at=? WHERE repo=? AND kind=? AND rid=?',(state,at,version,repo,kind,rid))
        return seq
    def approve(self,seq,decision_id,decision):
        # Generic fixture sentinel for existing approved decision retention; not an attribution policy.
        with self.tx():
            row=self.db.execute('SELECT * FROM observations WHERE seq=?',(seq,)).fetchone();require(row is not None,'missing evidence')
            f=digest(dict(row));p=canonical(decision)
            old=self.db.execute('SELECT * FROM approvals WHERE id=?',(decision_id,)).fetchone()
            if old: require(old['observation_seq']==seq and old['fingerprint']==f and old['decision']==p,'approved decision immutable');return
            self.db.execute('INSERT INTO approvals VALUES(?,?,?,?)',(decision_id,seq,f,p))
    def correct(self,seq,correction_id,approved_ref,reason,at):
        instant(at);require(all(isinstance(x,str) and x.strip() for x in (correction_id,approved_ref,reason)),'explicit correction required')
        with self.tx():
            row=self.db.execute('SELECT * FROM observations WHERE seq=?',(seq,)).fetchone();require(row is not None,'missing original observation')
            old=self.db.execute('SELECT * FROM corrections WHERE id=?',(correction_id,)).fetchone()
            values=(correction_id,seq,approved_ref,reason,at)
            if old: require(tuple(old)==values,'correction conflict');return
            self.db.execute('INSERT INTO corrections VALUES(?,?,?,?,?)',values)
    def view(self,repo,kind):
        rows=self.rows(repo,kind)
        corrected={r[0] for r in self.db.execute('SELECT observation_seq FROM corrections')}
        history=self.history(repo,kind)
        corrected_ids={r['rid'] for r in history if r['seq'] in corrected}
        return {'historical_observations':[dict(r,corrected=r['seq'] in corrected) for r in history],
                'current_resources':rows,'present_ids':[r['rid'] for r in rows if r['state']=='PRESENT'],
                'correction_review_ids':sorted(corrected_ids),
                'review_ids':[r['rid'] for r in rows if r['state']=='REVIEW_REQUIRED'], 'checkpoint':self.checkpoint(repo,kind)}
