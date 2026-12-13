"""Candidate local admission adapter for INDEX Benchmark (TEST SESSIONS).
Pure validation only: no network, no authority issuance, no new ledger.
External pins must be independently approved and actual start evidence must
be obtained from the normal runner; self-generated JSON is NOT authentication.
Canonical encoding matches mc01_candidate.encode. Intended to be reviewed as
an additive delta to MC02 Integrated Preparation 5fd3d0b2..., not a cutover.
"""
import hashlib,json,re
from datetime import datetime
SEAL='3843d74e0e3e4af6431e80b7466e4faa11cc77f2af9c405463f4c117f00426c8'
ARCHIVE='8e125a9b81e8f15f825f611697c230097d2d91eb1d6da42aeacf5a64ff255299'
SEALED_AT='2026-12-13T08:57:08Z'
PROJECT='index-html';PRODUCER='index-benchmark';REPO='1383674086'
OWNER=310602177

def require(ok,reason):
    if not ok:raise ValueError(reason)
def encode(d):return (json.dumps(d,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def pin(d):return sha(encode(d))
def digest(x):return isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x) is not None
def oid(x):return isinstance(x,str) and re.fullmatch('[a-f0-9]{40}',x) is not None
def ident(x):return isinstance(x,str) and re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}',x) is not None
def utc(s):
    require(isinstance(s,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z',s),'UTC')
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def checked(d,p):require(digest(p) and pin(d)==p,'independent pin mismatch');return d
def keys(d,fields):require(type(d) is dict and set(d)==set(fields.split()),'contract fields')
def parse(raw):
    require(type(raw) is bytes and 0<len(raw)<=16*1024*1024,'native report size')
    def pairs(xs):
        d={}
        for k,v in xs:require(k not in d,'duplicate JSON field');d[k]=v
        return d
    def bad(_):raise ValueError('nonfinite JSON')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)

def epoch(doc,dp,registry_pin,at):
    d=checked(doc,dp);keys(d,'schema scope owner project kind producer seal archive registry adapter authority challenge approved_at start expires initial_inventory hosts coordinator role verifier')
    require(d['schema']=='mc02-index-epoch-approval/1' and d['scope']=='ISOLATED_ONLY' and d['owner']==OWNER and d['project']==PROJECT and d['kind']=='test' and d['producer']==PRODUCER,'epoch scope')
    require(d['seal']==SEAL and d['archive']==ARCHIVE and d['registry']==registry_pin and all(digest(d[k]) for k in ('registry','adapter','authority','challenge','initial_inventory','verifier')),'sealed epoch binding')
    require(utc(SEALED_AT)<utc(d['approved_at'])<=utc(d['start'])<=utc(at)<utc(d['expires']),'epoch chronology')
    require(d['role'] in ('OWNER','OWNER_DELEGATED') and type(d['hosts']) is dict and 0<len(d['hosts'])<=4 and d['coordinator'] in d['hosts'],'host inventory')
    for h,v in d['hosts'].items():
        require(ident(h),'host id');keys(v,'os arch toolchain')
        require(v['os']=='Darwin' and v['arch'] in ('arm64','x86_64') and digest(v['toolchain']),'macOS host binding')
    return d

def reservation(e,ep,r,rp,start_proof,sp,at,prior_native=(),prior_reports=()):
    """prior_* are from complete previously retained custody, NOT a directory guess.
    Caller must independently verify epoch and start-proof provenance first.
    """
    checked(e,ep);r=checked(r,rp);s=checked(start_proof,sp)
    keys(r,'schema epoch native mandate source original artifact plans fail_fast at previous nonce')
    require(r['schema']=='mc02-index-session-reservation/1' and r['epoch']==ep and ident(r['native']) and r['native'] not in prior_native and all(digest(r[k]) for k in ('mandate','original','artifact','nonce')) and r['original']!=r['artifact'],'new stable session binding')
    require(r['source']['repository']==REPO and set(r['source'])=={'repository','head'} and oid(r['source']['head']),'tested source')
    require(type(r['plans']) is dict and 0<len(r['plans'])<=len(e['hosts']) and set(r['plans'])<=set(e['hosts']) and all(digest(x) for x in r['plans'].values()) and type(r['fail_fast']) is bool,'declared matrix')
    require(r['previous'] is None or digest(r['previous']),'producer predecessor')
    keys(s,'schema epoch reservation authority verifier at native_start_proof initial_inventory legs')
    require(s['schema']=='mc02-index-native-start/1' and s['epoch']==ep and s['reservation']==rp and s['authority']==e['authority'] and s['verifier']==e['verifier'] and s['initial_inventory']==e['initial_inventory'] and digest(s['native_start_proof']),'pre-event independent evidence')
    require(utc(e['start'])<=utc(r['at'])<=utc(s['at'])<=utc(at)<utc(e['expires']),'postepoch start')
    require(type(s['legs']) is dict and set(s['legs'])==set(r['plans']),'per-host native start proof inventory')
    for host,x in s['legs'].items():
        keys(x,'at proof');require(digest(x['proof']) and utc(s['at'])<=utc(x['at'])<=utc(at),'host prestart proof')
    return r,s

def row_outcome(report,fail_fast):
    plan=report['plan'];results=report['results']
    require(type(plan) is list and 0<len(plan)<=10000 and type(results) is list and len(results)==len(plan),'complete job inventory')
    statuses=[]
    for expected,actual in zip(plan,results):
        require(type(expected) is dict and type(actual) is dict and all(actual.get(k)==v for k,v in expected.items()),'job plan mismatch')
        status=actual.get('status');require(status in ('PASS','FAIL','NOT_RUN'),'nonconclusive job');statuses.append(status)
    if all(x=='PASS' for x in statuses):return 'PASS'
    if 'NOT_RUN' not in statuses and 'FAIL' in statuses:return 'FAIL'
    if fail_fast and 'FAIL' in statuses:
        i=statuses.index('FAIL');require(all(x=='PASS' for x in statuses[:i]) and all(x=='NOT_RUN' for x in statuses[i+1:]),'ambiguous fail-fast');return 'FAIL'
    raise ValueError('incomplete or interrupted session')

def material(e,ep,r,rp,s,sp,raw_reports,at,*,prior_native=(),prior_reports=()):
    """Return minimized observation and exact evidence manifest, NOT VERIFIED.
    The runner's actual native verifier must check P.canonical plan hash,
    staged bytes, browser environment and origin of each export. This layer
    compares those independent declared pins, not arbitrary supplied timestamps.
    """
    reservation(e,ep,r,rp,s,sp,at,prior_native,prior_reports)
    require(set(raw_reports)==set(r['plans']),'missing declared machine leg')
    legs=[];seen=set();begins=[];ends=[]
    for host in sorted(raw_reports):
        raw=raw_reports[host];hp=sha(raw);require(hp not in seen and hp not in prior_reports,'duplicate/old export');seen.add(hp)
        q=parse(raw);m=q['mc02'];keys(m,'schema epoch reservation native host adapter source_head')
        require(m==dict(schema='mc02-index-export/1',epoch=ep,reservation=rp,native=r['native'],host=host,adapter=e['adapter'],source_head=r['source']['head']),'legacy or relabelled export')
        require(q['kind']=='EXPERIMENTAL_LOCAL_ONLY' and q['variant']['originalSha256']==r['original'] and q['variant']['variantSha256']==r['artifact'] and q['planSha256']==r['plans'][host],'artifact/plan binding')
        begin=utc(q['startedAt']);end=utc(q['finishedAt']);require(utc(s['legs'][host]['at'])<=begin<=end<=utc(at)<utc(e['expires']),'native chronology')
        outcome=row_outcome(q,r['fail_fast']);begins.append(begin);ends.append(end)
        legs.append(dict(host=host,report=hp,plan=r['plans'][host],outcome=outcome,started_at=q['startedAt'],completed_at=q['finishedAt'],environment=e['hosts'][host]))
    overall='FAIL' if any(x['outcome']=='FAIL' for x in legs) else 'PASS'
    return dict(schema='mc02-index-evidence/1',epoch=ep,reservation=rp,native=r['native'],start_proof=sp,source=r['source'],artifact=r['artifact'],legs=legs,outcome=overall)

def admit(e,ep,r,rp,evidence,evp,review,vp,receipt,receipt_pin,at):
    """Gate preceding existing mc02_producer.qualify_event/qualify_material.
    Does not replace independent material-byte verification or lane closure.
    """
    checked(e,ep);checked(r,rp);v=checked(evidence,evp);d=checked(review,vp);x=checked(receipt,receipt_pin)
    require(v['schema']=='mc02-index-evidence/1' and v['epoch']==ep and v['reservation']==rp and v['native']==r['native'] and v['source']==r['source'] and v['artifact']==r['artifact'],'evidence/session binding')
    require({y['host'] for y in v['legs']}==set(r['plans']) and len(v['legs'])==len(r['plans']) and v['outcome'] in ('PASS','FAIL'),'complete evidence')
    keys(d,'schema epoch reservation evidence authority verifier native verdict outcome at proof')
    require(d['schema']=='mc02-index-independent-review/1' and d['epoch']==ep and d['reservation']==rp and d['evidence']==evp and d['authority']==e['authority'] and d['verifier']==e['verifier'] and d['native']==r['native'] and d['verdict']=='VERIFIED' and d['outcome']==v['outcome'] and digest(d['proof']),'independent conclusion')
    keys(x,'schema project kind native epoch mandate role source artifact evidence before started_at completed_at outcome environment')
    require(x['schema']=='mc02-local-receipt/1' and x['project']==PROJECT and x['kind']=='test' and x['native']==r['native'] and x['epoch']==ep and x['mandate']==r['mandate'] and x['role']==e['role'] and x['source']==r['source'] and x['artifact']==r['artifact'] and x['evidence']==evp and x['before'] is None and x['outcome']==v['outcome'] and x['environment']==e['hosts'][e['coordinator']],'receipt admission binding')
    require(utc(e['start'])<=utc(r['at'])<=utc(x['started_at'])<=min(utc(y['started_at']) for y in v['legs']) and max(utc(y['completed_at']) for y in v['legs'])<=utc(x['completed_at'])<=utc(d['at'])<=utc(at)<utc(e['expires']),'final review chronology')
    return dict(status='READY_FOR_EXISTING_ISOLATED_QUALIFIER',identity=pin([PROJECT,'test',r['native']]),receipt=receipt_pin,review=vp,evidence=evp,production_credits=0)


def validate_session(epoch_doc,epoch_pin,registry_pin,res,res_pin,start,start_pin,raw_reports,review,review_pin,receipt,receipt_pin,at,*,expected_previous,prior_native,prior_reports):
    """Single required gate for new events; replay goes to existing custody first.
    All trust pins and prior complete inventory must come from the trusted
    caller, not from the untrusted receipt. No new credit is granted here.
    """
    e=epoch(epoch_doc,epoch_pin,registry_pin,at)
    require(res['previous']==expected_previous,'prior producer stream pin')
    evidence=material(e,epoch_pin,res,res_pin,start,start_pin,raw_reports,at,prior_native=prior_native,prior_reports=prior_reports)
    result=admit(e,epoch_pin,res,res_pin,evidence,pin(evidence),review,review_pin,receipt,receipt_pin,at)
    return evidence,result
