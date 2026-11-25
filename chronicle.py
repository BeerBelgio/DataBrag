"""Read-only minimized consumer projection. Not a lossless archive or import format."""
import hashlib, hmac, json, re
from datetime import datetime, timezone

KINDS = {'commit','pr','branch','release','run','repository'}
ACTIONS = {'FIRST_OBSERVED','UPDATED','REAPPEARED','REMOVED','UNREACHABLE','REVIEW_REQUIRED','REMOVAL_WITHOUT_PRIOR_OBSERVATION'}
MAX_RECORDS = 100_000
MAX_BYTES = 32 * 1024 * 1024
GAPS = {'BETWEEN_POLLS','ACCESS_VISIBILITY','API_NOT_SNAPSHOT_ISOLATED','LATE_OUTSIDE_WINDOW'}

def check(ok):
    if not ok: raise ValueError('Invalid or unsupported projection input')

def timecheck(value):
    check(isinstance(value,str))
    try: d=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError: raise ValueError("Invalid time") from None
    check(d.tzinfo==timezone.utc and d.isoformat(timespec="seconds").replace("+00:00","Z")==value)

def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')

def token(key, *parts):
    return hmac.new(key, encode(parts), hashlib.sha256).hexdigest()

def project(db, scopes, *, key=None, lineage=None, mode="pseudonymous"):
    """Return NDJSON and manifest bytes from one SQLite read snapshot.

    lineage is a persistent caller-assigned identifier for this database lineage.
    key is a caller-supplied secret unique to the consumer; never exported.
    Caller explicitly selects source scopes; no automatic all-scope export.
    Local mode exposes numeric repository IDs and archive-local references,
    but never raw resource IDs or payloads. Local IDs are not cross-archive IDs.
    """
    check(mode in {"pseudonymous", "local"})
    if mode == "pseudonymous":
        check(isinstance(key, bytes) and len(key)>=32 and isinstance(lineage,str) and 0<len(lineage)<=256)
    else:
        check(key is None and lineage is None)
    check(isinstance(scopes,(list,tuple)) and 0<len(scopes)<=1000)
    check(all(isinstance(s,(tuple,list)) and len(s)==2 and isinstance(s[0],str) and re.fullmatch(r"[1-9][0-9]{0,19}",s[0]) is not None and s[1] in KINDS for s in scopes))
    scopes=sorted(set(map(tuple,scopes)))
    check(not db.in_transaction)
    records=[]; coverage=[]
    def ident(domain,*parts):return token(key,lineage,domain,*parts)
    def append(record):
        check(len(records)<MAX_RECORDS)
        records.append(record)
    windows=0
    db.execute('BEGIN')
    try:
        for repo,kind in scopes:
            cp=db.execute('SELECT revision,cutoff FROM checkpoints WHERE repo=? AND kind=?',(repo,kind)).fetchone()
            check(cp is not None and type(cp[0]) is int and 0<cp[0]<=MAX_RECORDS-windows)
            timecheck(cp[1])
            scope=ident('scope',repo,kind) if mode=='pseudonymous' else f'repo:{repo}:{kind}'
            rows=db.execute('SELECT seq,rid,action,observed_at,source_at,previous_seq FROM observations WHERE repo=? AND kind=? ORDER BY seq',(repo,kind))
            known={}; first={}; last={}; ids={}
            for seq,rid,action,at,source_at,prior in rows:
                check(type(seq) is int and seq>0 and action in ACTIONS and prior==last.get(rid))
                timecheck(at)
                if source_at is not None: timecheck(source_at)
                check(at<=cp[1] and (source_at is None or source_at<=at))
                known[seq]=rid; last[rid]=seq; first.setdefault(rid,seq)
                ids[seq]=ident('observation',seq) if mode=='pseudonymous' else f'observation:{seq}'
                resource=ident('resource',repo,kind,rid) if mode=='pseudonymous' else f'resource:{first[rid]}'
                append({'type':'observation','scope':scope,'kind':kind,'id':ids[seq],'resource':resource,'action':action,'observed_at':at,'source_at':source_at,'previous':ids[prior] if prior is not None else None})
            for ordinal,(cid,seq,at) in enumerate(db.execute('SELECT c.id,c.observation_seq,c.recorded_at FROM corrections c JOIN observations o ON o.seq=c.observation_seq WHERE o.repo=? AND o.kind=? ORDER BY c.recorded_at,c.id',(repo,kind)),1):
                check(seq in known)
                timecheck(at)
                append({'type':'correction','scope':scope,'kind':kind,'id':ident('correction',cid) if mode=='pseudonymous' else f'{scope}:correction:{ordinal}','target':ids[seq],'recorded_at':at})
            entries=[]
            for rev,raw in db.execute('SELECT revision,record FROM coverage WHERE repo=? AND kind=? ORDER BY revision',(repo,kind)):
                windows+=1; check(windows<=MAX_RECORDS)
                r=json.loads(raw); check(r['scope'] in {'ENUMERATION','PINNED_MAIN_ANCESTRY','UPDATED_WINDOW'} and r['quality']=='OBSERVED_NOT_EXHAUSTIVE_HISTORY' and set(r['gaps'])<=GAPS)
                timecheck(r['until'])
                if r['since'] is not None:
                    timecheck(r['since']); check(r['since']<=r['until'])
                check(not entries or entries[-1]['until']<=r['until'])
                entries.append({'revision':rev,'scope':r['scope'],'quality':r['quality'],'gaps':sorted(set(r['gaps'])),'since':r['since'],'until':r['until']})
            check(bool(entries) and [x['revision'] for x in entries]==list(range(1,cp[0]+1)) and entries[-1]['until']==cp[1])
            coverage.append({'scope':scope,'kind':kind,'revision':cp[0],'cutoff':cp[1],'windows':entries})
        data=b''.join(encode(r)+b'\n' for r in records)
        manifest=encode({'schema':'chronicle-projection/0.2','mode':mode,'lineage':ident('lineage') if mode=='pseudonymous' else None,'record_count':len(records),'data_sha256':hashlib.sha256(data).hexdigest(),'coverage':coverage,'limitations':['NOT_LOSSLESS','NOT_AN_IMPORT_FORMAT','NO_RAW_EVIDENCE','NOT_EXHAUSTIVE_HISTORY','NOT_ANONYMOUS']+(['PSEUDONYMOUS_NOT_ANONYMOUS'] if mode=='pseudonymous' else ['LOCAL_REFERENCES_ONLY'])})+b'\n'
        check(len(data)+len(manifest)<=MAX_BYTES)
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK');raise
    return data,manifest


def verify(data, manifest, *, expected_manifest_sha256):
    """Check a projection against an independently trusted manifest digest.

    Not an authentication mechanism or importer. A matching digest does not
    establish source truth. The expected digest must come from a trusted channel.
    """
    check(isinstance(data,bytes) and isinstance(manifest,bytes) and len(data)+len(manifest)<=MAX_BYTES)
    check(isinstance(expected_manifest_sha256,str) and re.fullmatch(r"[0-9a-f]{64}",expected_manifest_sha256) is not None and hmac.compare_digest(hashlib.sha256(manifest).hexdigest(),expected_manifest_sha256))
    try:
        m=json.loads(manifest)
        check(isinstance(m,dict) and m.get('schema')=='chronicle-projection/0.2' and m.get('mode') in {'pseudonymous','local'})
        check(m.get('data_sha256')==hashlib.sha256(data).hexdigest())
        check(type(m.get('record_count')) is int and 0<=m['record_count']<=MAX_RECORDS and m['record_count']==len(data.splitlines()))
        return True
    except (ValueError,TypeError,UnicodeError):
        raise ValueError('Invalid projection manifest') from None
