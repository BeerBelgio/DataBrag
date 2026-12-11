"""Independent read-only reproduction of the historical attribution rule.
No code from the historical collector is executed. No raw membership exported.
"""
import hashlib
import json
from collections import Counter
from mc01_candidate import require, Blocked

MAP = {'github.releases':'RELEASES','github.human_commits':'COMMITS',
       'des.merged_prs':'MERGES','github.successful_deploys':'BUILDS',
       'local.device_build':'BUILDS','collab.local_patch_revisions':'REVISIONS',
       'collab.test_sessions':'TEST SESSIONS'}
ROLE = {'OWNER','OWNER_DELEGATED','EXTERNAL','MIXED','UNKNOWN'}
ELIGIBLE = {'OWNER','OWNER_DELEGATED'}

def key(e):
    require(e['metric'] in MAP and all(isinstance(e[k],str) and e[k] and '|' not in e[k] for k in ('source','id')), 'event identity')
    return '|'.join(e[k] for k in ('metric','source','id'))

def fingerprint(e):
    return hashlib.sha256(json.dumps([e[k] for k in ('metric','source','id','occurred_at','time_quality')],
        ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def archive(doc):
    require(doc['schema_version']=='0.1.0' and doc['visibility']=='PRIVATE', 'archive contract')
    d={key(e):e for e in doc['events']}
    require(len(d)==len(doc['events']), 'duplicate canonical event')
    return d

def replay(frozen,current,ledger,technical,runtime,queue):
    old,now=archive(frozen),archive(current)
    require(set(old)<=set(now), 'truncated cohort')
    require(ledger['schema_version']=='0.1.0' and ledger['visibility']=='PRIVATE' and
            ledger['policy']=='OWNER_ONLY_SHADOW_CANDIDATE_V1', 'ledger contract')
    decisions={}
    for d in ledger['decisions']:
        k=d['event_key']; role=d['responsibility']; parents=d.get('parents',[])
        require(k in now and k not in decisions and role in ROLE and
                d['source_event_sha256']==fingerprint(now[k]) and d['eligible_personal'] is (role in ELIGIBLE), 'decision binding')
        require(role not in ELIGIBLE or bool(d['evidence_refs']), 'missing evidence')
        require(role!='OWNER_DELEGATED' or all(d.get(x) for x in ('mandate_ref','delivery_ref','acceptance_ref')), 'delegation evidence')
        require(role!='OWNER' or bool(d.get('owner_work_ref')), 'owner evidence')
        require(len(set(parents))==len(parents) and all(p in now and p!=k for p in parents), 'invalid lineage')
        require(not (role in ELIGIBLE and now[k]['metric'] in ('des.merged_prs','github.releases')) or bool(parents), 'missing causal parent')
        decisions[k]=d
    memo={}
    def evaluate(k,stack):
        if k in memo:return memo[k]
        require(k not in stack, 'causal cycle')
        e=now[k];d=decisions.get(k);att=k in old and fingerprint(old[k])==fingerprint(e)
        role=d['responsibility'] if d else ('HISTORIC_OWNER_SCOPE_ATTESTED' if att else 'UNKNOWN')
        ok=d['eligible_personal'] if d else att
        stack=stack|{k}
        if e['metric']=='github.successful_deploys':
            parent='github.human_commits|'+e['source']+'|'+e['id']
            require(not att or parent in now, 'historical deploy missing parent')
            ok=ok and parent in now and evaluate(parent,stack)[1]
        if ok and d:
            ok=all(evaluate(p,stack)[1] for p in d.get('parents',[]))
        memo[k]=(role,ok);return memo[k]
    actual=Counter();counts=Counter();roles=Counter();by_metric={};held={};members={}
    for k,e in now.items():
        role,ok=evaluate(k,set());m=MAP[e['metric']];actual[m]+=1;roles[role]+=1
        if ok:
            counts[m]+=1;by_metric.setdefault(m,Counter())[role]+=1;members[k]=e
        else:held[k]=dict(event_key=k,metric=e['metric'],reason=role,source_event_sha256=fingerprint(e))
    expected={x['event_key']:x for field in ('pending_review','excluded_external','blocked_lineage') for x in queue[field]}
    require(held==expected, 'sealed queue mismatch')
    for m in set(MAP.values()):
        require(actual[m]==technical[m]==runtime['counters']['technical'][m] and
                counts[m]==runtime['counters']['owner_only'][m], 'sealed projection mismatch')
    require(dict(roles)==runtime['responsibility_breakdown'], 'sealed role mismatch')
    return {'represented':members,'review':held,'counts':dict(counts),'roles':dict(roles),
            'by_metric':{m:dict(v) for m,v in by_metric.items()},'decisions':len(decisions)}
