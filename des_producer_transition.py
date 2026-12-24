"""Owner-reviewed DES-only producer transition. No evidence issuance or writes.

The document is part of the reviewed provider tree. The independent runtime
control pins that provider and the full new trust document. Old receipts and
the cross-repository verifier remain unchanged.
"""
import json
from pathlib import Path
from mc01_candidate import DES, digest, native_id, oid, pin, require
from recovery_workflow import POLICY, PROBE, PROBE_SCRIPT, VERIFIER, DOCUMENT_CI

PATHS = dict(policy=POLICY, caller=PROBE, probe=PROBE_SCRIPT,
             verifier=VERIFIER, document_ci=DOCUMENT_CI)


def transition():
    d = json.loads(Path(__file__).with_name('DES-PRODUCER-TRANSITION.json').read_text())
    require(set(d) == {'schema','repository','reference','start','transition_proof',
                       'producer','merges_no_credit','merge_boundary'}
            and d['schema'] == 'des-producer-transition/1' and d['repository'] == DES
            and oid(d['reference']) and oid(d['start']) and digest(d['transition_proof'])
            and digest(d['merge_boundary']) and set(d['producer']) == set(PATHS)
            and all(digest(x) for x in d['producer'].values())
            and type(d['merges_no_credit']) is dict and d['merges_no_credit'], 'DES transition shape')
    for native, row in d['merges_no_credit'].items():
        require(native_id(native) and set(row) == {'number','fact'}
                and type(row['number']) is int and row['number'] > 0
                and digest(row['fact']), 'DES historic disposition shape')
    require(len({x['number'] for x in d['merges_no_credit'].values()})
            == len(d['merges_no_credit']), 'DES historic disposition alias')
    return d


def source_bytes(read, d):
    from hashlib import sha256
    for name, path in PATHS.items():
        raw = read(d['reference'], path)
        require(type(raw) is bytes and sha256(raw).hexdigest() == d['producer'][name],
                'DES transitioned producer bytes')


def extend_trust(old, d):
    # The original X2 source pins (including the old DES receipt) are never
    # rewritten. The three cross-repository sources retain their original
    # central_ref, caller, policy, probe and reusable workflow.
    from copy import deepcopy
    t = deepcopy(old)
    require(t['schema'] == 'mc01-commits-producer-pins/1', 'original X2 trust required')
    t.update(schema='mc01-commits-producer-pins/2', des_ref=d['reference'],
             des_transition=d['transition_proof'])
    t['sources'][DES].update(d['producer'])
    return t


def check_des_config(trust, row):
    if trust['schema'] == 'mc01-commits-producer-pins/2':
        require(row['anchor'] == trust['des_ref'] and row['transition_proof'] == trust['des_transition']
                and row['caller'] == trust['sources'][DES]['caller'], 'DES transition owner binding')


def successor(previous, lane, candidate, trust, d):
    """Prepare an owner review candidate; this is NOT a technical rebind.
    Only the DES producer and its exact prefix change. No grant is issued
    here, and caller must independently verify the previous owner control.
    """
    from copy import deepcopy
    from mc01_candidate import OWNER
    require(previous['owner']==OWNER and previous['lane']=='COMMITS'
            and previous['status']=='ENABLED' and not lane['revoked']
            and pin(previous)==lane['config'] and previous['generation']==lane['generation']
            and oid(candidate) and candidate!=previous['candidate']
            and trust['schema']=='mc01-commits-producer-pins/2'
            and trust['des_ref']==d['reference'] and trust['des_transition']==d['transition_proof']
            and all(trust['sources'][DES][k]==v for k,v in d['producer'].items()),
            'DES owner successor binding')
    new=deepcopy(previous)
    new.update(generation=lane['generation']+1, previous=lane['config'],
               candidate=candidate, trust=pin(trust))
    new['sources'][DES].update(anchor=d['reference'],transition_proof=d['transition_proof'],
                               policy=d['producer']['policy'],caller=d['producer']['caller'],
                               verifier=d['producer']['verifier'])
    check_des_config(trust,new['sources'][DES])
    return new
