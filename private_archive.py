"""Offline whole-journal logical archive prototype; private, not a public projection.
Returns private bytes; restores a fresh Journal in memory or on disk. No network.
Caller must supply the independently trusted manifest digest on restore.
"""
import hashlib, json, os, shutil, sqlite3, stat
from pathlib import Path
from contextlib import closing, contextmanager
from types import SimpleNamespace
from evidence import Journal, REMOVAL_RECEIPT_CHANNEL, REMOVAL_CORRELATIONS, validate_removal_input
from memory import require, digest, validate_scope, validate_resource, instant

TABLES = ('checkpoints','resources','observations','deliveries','approvals','corrections','coverage','evidence_log')
SCHEMA = 'private-journal-archive/0.2'
ENGINE = '0.8.0'
READ_ENGINES = ('0.6.0', '0.7.0', '0.7.1', ENGINE)
MAX_ROWS = 200_000
LIMIT = 64 * 1024 * 1024

def enc(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
def sha(data): return hashlib.sha256(data).hexdigest()
def decode(line):
    def pairs(items):
        d = dict(items); require(len(d)==len(items),'duplicate JSON key'); return d
    try:
        obj=json.loads(line,object_pairs_hook=pairs)
        require(enc(obj)==line,'noncanonical JSON'); return obj
    except (ValueError,TypeError,UnicodeError,RecursionError,OverflowError):
        raise ValueError('invalid archive JSON') from None

def schema(db):
    return [list(x) for x in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")]

def expected_schema():
    j=Journal(':memory:')
    try:return schema(j.db)
    finally:j.close()

def validate_removal_receipt(db,row,record,obs,scopes,seen,linked):
    # Logical schema 0.2 is unchanged; receipts add semantics to a private
    # channel. Older deliveries without receipts remain valid and incomplete.
    require(type(record)==dict and set(record)=={'input','input_sha256','correlation','reason','proof_observation_seq','absence_observation_seq'},'invalid receipt fields')
    require(row['record']==enc(record).decode('utf-8'),'noncanonical receipt')
    repo,kind,rid,at=row['repo'],row['kind'],row['rid'],row['observed_at']
    original=record['input']; validate_removal_input(repo,kind,original,at)
    require(original['id']==rid,'receipt resource mismatch')
    require(instant(at)<=instant(scopes[(repo,kind)][1]),'receipt beyond checkpoint')
    require(record['input_sha256']==digest(original),'receipt input digest mismatch')
    key=(repo,kind,original['delivery_id']); require(key not in seen,'duplicate receipt delivery'); seen.add(key)
    delivery=db.execute('SELECT fingerprint FROM deliveries WHERE repo=? AND kind=? AND eid=?',key).fetchone()
    require(delivery is not None and delivery[0]==record['input_sha256'],'receipt delivery mismatch')
    c=record['correlation']; reason=record['reason']
    require(type(c)==str and c in REMOVAL_CORRELATIONS and type(reason)==str and reason in REMOVAL_CORRELATIONS[c],'invalid correlation outcome')
    proof=record['proof_observation_seq']; absence=record['absence_observation_seq']
    require(c!='REVIEW_REQUIRED' or proof is None,'ambiguous receipt cannot link a proof transition')
    require(c=='REVIEW_REQUIRED' or absence is None,'unexpected independent absence link')
    require(c!='NO_PRIOR_OBSERVATION' or proof is not None,'missing unknown-resource observation')
    for seq in (proof,absence):
        if seq is None: continue
        require(type(seq)==int and seq in obs and seq not in linked,'invalid receipt observation link'); linked.add(seq)
        target=obs[seq]
        require((target['repo'],target['kind'],target['rid'],target['observed_at'])==(repo,kind,rid,at),'receipt observation scope/time mismatch')
        if seq==proof:
            action='REMOVAL_WITHOUT_PRIOR_OBSERVATION' if c=='NO_PRIOR_OBSERVATION' else ('REVIEW_REQUIRED' if kind in {'repository','release'} else 'UNREACHABLE' if kind=='commit' else 'REMOVED')
            require(target['action']==action and target['source_at']==original['source_at'] and json.loads(target['evidence'])==original['evidence'],'receipt proof observation mismatch')
        else:
            action='UNREACHABLE' if kind=='commit' else 'REVIEW_REQUIRED'
            require(target['action']==action and target['source_at'] is None and json.loads(target['evidence'])=={'ref':'verified-complete-enumeration','verified':True},'receipt absence observation mismatch')

def validate(db):
    require(schema(db)==expected_schema(),'unsupported journal schema')
    require([r[0] for r in db.execute('PRAGMA integrity_check')]==['ok'],'SQLite integrity failure')
    require(not list(db.execute('PRAGMA foreign_key_check')),'foreign key failure')
    scopes={(r[0],r[1]):(r[2],r[3]) for r in db.execute('SELECT repo,kind,revision,cutoff FROM checkpoints')}
    for (repo,kind),(rev,cutoff) in scopes.items():
        validate_scope(repo,kind); instant(cutoff); require(type(rev)==int and 0<rev<=MAX_ROWS,'invalid checkpoint')
        rows=list(db.execute('SELECT revision,record FROM coverage WHERE repo=? AND kind=? ORDER BY revision',(repo,kind)))
        require([r[0] for r in rows]==list(range(1,rev+1)),'coverage gap')
        times=[instant(json.loads(r[1])['until']) for r in rows]
        require(times==sorted(times) and json.loads(rows[-1][1])['until']==cutoff,'coverage cutoff mismatch')
    for t in ('resources','observations','deliveries','coverage','evidence_log'):
        require(all(tuple(r) in scopes for r in db.execute('SELECT DISTINCT repo,kind FROM '+t)),'orphan scope')
    obs={}; last={}
    for r in db.execute('SELECT * FROM observations ORDER BY seq'):
        r=dict(r); k=(r['repo'],r['kind'],r['rid']); validate_resource(r['kind'],r['rid']); instant(r['observed_at'])
        if r['source_at'] is not None: instant(r['source_at'])
        require(r['previous_seq']==last.get(k),'invalid observation chain'); last[k]=r['seq']; obs[r['seq']]=r
        for field in ('payload','evidence'): require(isinstance(json.loads(r[field]),dict),'invalid observation JSON')
    for r in db.execute('SELECT * FROM resources'):
        r=dict(r); k=(r['repo'],r['kind'],r['rid']); require(k in last,'resource lacks history')
        require(r['state'] in ('PRESENT','REMOVED','UNREACHABLE','REVIEW_REQUIRED'),'invalid resource state')
        instant(r['first_seen']); instant(r['last_seen']); require(instant(r['first_seen'])<=instant(r['last_seen']),'invalid seen order')
        require(r['payload']==obs[last[k]]['payload'],'resource payload differs from latest observation')
    for r in db.execute('SELECT * FROM approvals'):
        require(r['observation_seq'] in obs and r['fingerprint']==digest(obs[r['observation_seq']]),'approval fingerprint mismatch')
    for r in db.execute('SELECT * FROM corrections'):
        require(r['observation_seq'] in obs,'correction target missing');instant(r['recorded_at'])
    seen=set(); linked=set()
    for r in db.execute('SELECT * FROM evidence_log'):
        record=json.loads(r['record']); require(r['fingerprint']==digest(record),'evidence fingerprint mismatch');instant(r['observed_at'])
        if r['channel']==REMOVAL_RECEIPT_CHANNEL:validate_removal_receipt(db,r,record,obs,scopes,seen,linked)

def export_private(journal, *, confirm_private=False):
    require(confirm_private is True,'explicit private export required')
    db=journal.db; require(not db.in_transaction,'active transaction')
    db.execute('BEGIN')
    try:
        validate(db); records=[];counts={};size=0
        for t in TABLES:
            counts[t]=0
            for r in db.execute('SELECT rowid,* FROM '+t+' ORDER BY rowid'):
                record=enc({'table':t,'row':list(r)})+b'\n'
                size+=len(record); require(size<=LIMIT and len(records)<MAX_ROWS,'archive limit')
                records.append(record); counts[t]+=1
        data=b''.join(records);require(len(data)<=LIMIT,'archive size limit')
        manifest=enc({'schema':SCHEMA,'visibility':'PRIVATE','engine_version':ENGINE,'schema_sha256':sha(enc(schema(db))),'counts':counts,'data_sha256':sha(data),'data_bytes':len(data),'overlap':journal.overlap,'limitations':['LOGICAL_ROWS_ONLY','NO_ORIGINAL_WIRE_BODIES','NOT_EXHAUSTIVE_HISTORY','NO_SOURCE_AUTHENTICATION','NOT_ENCRYPTED']})+b'\n'
        db.execute('COMMIT');return data,manifest
    except BaseException:
        db.execute('ROLLBACK');raise

def _expected_reexport(data, manifest):
    # Only the writer-version marker changes on legacy import. All logical
    # rows and other manifest fields must still match exactly.
    m=decode(manifest[:-1])
    m['engine_version']=ENGINE
    return data,enc(m)+b'\n'

def restore_private(data,manifest,*,trusted_manifest_sha256):
    require(type(data)==bytes and type(manifest)==bytes and len(data)<=LIMIT and len(manifest)<=16384,'archive size/type limit')
    require(isinstance(trusted_manifest_sha256,str) and sha(manifest)==trusted_manifest_sha256,'untrusted manifest')
    require(manifest.endswith(b'\n'),'invalid manifest framing');m=decode(manifest[:-1])
    require(type(m)==dict and set(m)=={'schema','visibility','engine_version','schema_sha256','counts','data_sha256','data_bytes','overlap','limitations'},'invalid manifest fields')
    require(m['schema']==SCHEMA and m['visibility']=='PRIVATE' and m['engine_version'] in READ_ENGINES,'unsupported archive')
    require(m['schema_sha256']==sha(enc(expected_schema())),'unsupported schema')
    require(m['data_sha256']==sha(data) and m['data_bytes']==len(data),'archive checksum/length mismatch')
    require(type(m['counts'])==dict and set(m['counts'])==set(TABLES) and all(type(n)==int and n>=0 for n in m['counts'].values()),'invalid counts')
    require(sum(m['counts'].values())<=MAX_ROWS,'archive row limit')
    require(not data or data.endswith(b'\n'),'invalid archive framing')
    j=Journal(':memory:',overlap=m['overlap']);db=j.db
    try:
        counts={t:0 for t in TABLES};last_table=-1;last_id=0
        with j.tx():
            for line in data.splitlines():
                rec=decode(line);require(type(rec)==dict and set(rec)=={'table','row'} and rec['table'] in TABLES,'invalid row record')
                t=rec['table'];row=rec['row'];idx=TABLES.index(t)
                if idx!=last_table:require(idx>last_table,'table order');last_table=idx;last_id=0
                cols=list(db.execute('PRAGMA table_info('+t+')'))
                require(type(row)==list and len(row)==len(cols)+1 and type(row[0])==int and row[0]>last_id,'row shape/order')
                last_id=row[0]
                for val,col in zip(row[1:],cols):
                    require(val is None or (type(val)==int if col[2]=='INTEGER' else type(val)==str),'row type mismatch')
                # The INTEGER PRIMARY KEY aliases rowid; ensure both agree.
                for pos,col in enumerate(cols):
                    if col[2]=='INTEGER' and col[5]==1 and t in ('observations','evidence_log'):require(row[pos+1]==row[0],'rowid alias mismatch')
                db.execute('INSERT INTO '+t+'(rowid,'+','.join(c[1] for c in cols)+') VALUES('+','.join('?' for _ in row)+')',row)
                counts[t]+=1;require(counts[t]<=m['counts'][t],'excess archive rows')
            require(counts==m['counts'],'archive row count mismatch');validate(db)
        require(export_private(j,confirm_private=True)==_expected_reexport(data,manifest),'archive roundtrip differs')
        return j
    except BaseException:
        j.close();raise


@contextmanager
def _restore_stage_connection(path, *, read_only=False):
    # The stage is a private, exclusively reserved local file. Do not construct
    # a disk Journal here: Journal deliberately selects WAL for ongoing use.
    mode = 'ro' if read_only else 'rw'
    with closing(sqlite3.connect(path.as_uri()+'?mode='+mode, uri=True,
                                 timeout=5, isolation_level=None)) as db:
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        if read_only:
            require(db.execute('PRAGMA journal_mode').fetchone()[0]=='delete',
                    'restore stage not in DELETE mode')
        else:
            require(db.execute('PRAGMA journal_mode=DELETE').fetchone()[0]=='delete',
                    'restore stage DELETE mode unavailable')
            db.execute('PRAGMA synchronous=FULL')
            require(db.execute('PRAGMA synchronous').fetchone()[0]==2,
                    'restore stage FULL synchronous unavailable')
        yield db


def _require_no_stage_sidecars(stage):
    require(not any(p.exists() or p.is_symlink() for p in
                    (Path(str(stage)+suffix) for suffix in ('-wal','-shm','-journal'))),
            'unexpected SQLite sidecars')


def restore_to_directory(data, manifest, *, trusted_manifest_sha256, destination, source_root):
    """Restore to a new 0700 directory outside the source checkout.

    The parent must already be private. Never overwrite a destination. Validate
    in memory first, then re-open and compare the private archive from disk.
    Cooperative local filesystem only; no concurrent writers to destination.
    On process death before final rename, do not use the incomplete directory.
    Return the path to the restored journal; restore-manifest.json records the
    original overlap and receipt (not a live manifest after further acquisition).
    """
    require(os.name=='posix','POSIX private storage required')
    dest=Path(destination).absolute(); parent=dest.parent.resolve(strict=True)
    root=Path(source_root).resolve(strict=True)
    require(root.is_dir() and parent.is_dir() and parent.stat().st_uid==os.getuid() and stat.S_IMODE(parent.stat().st_mode)&0o077==0,'private parent required')
    dest=parent/dest.name
    require(dest!=root and not dest.is_relative_to(root),'restore outside source tree required')
    require(not dest.exists() and not dest.is_symlink(),'destination already exists')
    with closing(restore_private(data,manifest,trusted_manifest_sha256=trusted_manifest_sha256)) as restored:
        dest.mkdir(mode=0o700)  # exclusive reservation; no existing directory touched
        try:
            stage=dest/'.restore-incomplete.sqlite'; final=dest/'journal.sqlite'
            fd=os.open(stage,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
            with _restore_stage_connection(stage) as db:
                restored.db.backup(db)
                require(db.execute('PRAGMA journal_mode').fetchone()[0]=='delete',
                        'restore stage mode changed during backup')
                target=SimpleNamespace(db=db,overlap=restored.overlap)
                require(export_private(target,confirm_private=True)==_expected_reexport(data,manifest),'disk copy differs')
            _require_no_stage_sidecars(stage)
            with _restore_stage_connection(stage,read_only=True) as db:
                reopened=SimpleNamespace(db=db,overlap=restored.overlap)
                require(export_private(reopened,confirm_private=True)==_expected_reexport(data,manifest),'reopened archive differs')
            _require_no_stage_sidecars(stage)
            fd=os.open(dest/'restore-manifest.json',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(manifest)
            require(not final.exists() and not final.is_symlink(),'unexpected destination file')
            os.rename(stage,final)  # publish only after close/re-open checks
            return final
        except BaseException:
            shutil.rmtree(dest)
            raise
