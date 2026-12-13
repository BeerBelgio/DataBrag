"""MC01 isolated shadow kernel. No network, writer, or production entrypoint.

Pins MUST be supplied by an independently authenticated evidence/authority
adapter, never by the observation being qualified. A matching digest binds
bytes; it does not authenticate their producer. Until that adapter and the
boundary crosswalk are qualified this module cannot authorize a LIVE credit.
"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import re

OWNER = 310602177
DES = '1478953693'
SOURCES = {'1366402920': 355928915, '1383674086': 365848393,
           '1427040556': 390569397, DES: None}
BASE = {'RELEASES': 19, 'COMMITS': 1370, 'BUILDS': 201,
        'REVISIONS': 27, 'TEST SESSIONS': 33}
SCOPES = {'COMMITS': {(r, 'commit') for r in SOURCES},
          'RELEASES': {(r, 'release') for r in SOURCES},
          'BUILDS': {(r, 'run') for r in SOURCES if r != DES} | {('local', 'build')}}

class Blocked(ValueError):
    pass

def require(ok, reason):
    if not ok:
        raise Blocked(reason)

def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'),
                       ensure_ascii=False, allow_nan=False) + '\n').encode()

def pin(value):
    return hashlib.sha256(encode(value)).hexdigest()

def group(repo, kind, native):
    return pin([repo, kind, native])

def oid(x):
    return isinstance(x, str) and re.fullmatch('[a-f0-9]{40}', x) is not None

def digest(x):
    return isinstance(x, str) and re.fullmatch('[a-f0-9]{64}', x) is not None

def native_id(x):
    return isinstance(x, str) and re.fullmatch('[1-9][0-9]{0,19}', x) is not None

def utc(x):
    try:
        d = datetime.fromisoformat(x.replace('Z', '+00:00'))
        require(x == d.isoformat(timespec='seconds').replace('+00:00', 'Z') and x.endswith('Z'), 'UTC')
        return d
    except (AttributeError, TypeError, ValueError):
        raise Blocked('UTC') from None

def checked(doc, trusted_pin):
    require(digest(trusted_pin) and pin(doc) == trusted_pin, 'untrusted evidence pin')
    return doc

def enrolled(enrollment, enrollment_pin, repo, operation, at):
    e = checked(enrollment, enrollment_pin)
    require(e['schema'] == 'MC01-ATTRIBUTION-CANDIDATE/1' and repo in SOURCES and
            e['repository'] == repo and operation in e['operations'] and
            digest(e['policy']) and digest(e['verifier']) and digest(e['boundary']) and
            digest(e['authority']) and utc(e['start']) <= utc(at) < utc(e['expires']), 'scope/authority')
    require(operation != 'run' or repo != DES, 'no DES Pages scope')
    return e

class Graph:
    """Complete compare inventory, independently verified against Git objects.

    known is the set of old parents actually referenced by the new graph,
    each independently proved reachable from start; no implicit missing edges.
    """
    def __init__(self, doc, trusted_pin):
        self.doc = checked(doc, trusted_pin)
        self.start, self.tip = doc['start'], doc['tip']
        self.rows, self.known = doc['rows'], set(doc['known'])
        require(oid(self.start) and oid(self.tip) and self.start in self.known and
                all(oid(x) for x in self.known) and len(self.known) == len(doc['known']) and
                not self.known.intersection(self.rows), 'graph anchor')
        for k, parents in self.rows.items():
            require(oid(k) and isinstance(parents, list) and 0 < len(parents) <= 2 and
                    len(set(parents)) == len(parents) and all(oid(p) and (p in self.rows or p in self.known) for p in parents), 'graph edge')
        require(self.ancestors(self.tip) == set(self.rows), 'incomplete/disconnected graph')
        self.first = set()
        cursor = self.tip
        while cursor != self.start:
            require(cursor in self.rows and cursor not in self.first, 'first-parent start')
            self.first.add(cursor)
            cursor = self.rows[cursor][0]

    def ancestors(self, tip):
        seen, visiting = set(), set()
        def visit(k):
            if k in self.known or k in seen:
                return
            require(k in self.rows and k not in visiting, 'missing edge or cycle')
            visiting.add(k)
            for p in self.rows[k]:
                visit(p)
            visiting.remove(k)
            seen.add(k)
        visit(tip)
        return seen

    def introduced(self, base, head, merge):
        require(merge in self.first and self.rows[merge] == [base, head], 'not exact two-parent integration')
        require(base == self.start or base in self.first, 'base not on main')
        return self.ancestors(head) - self.ancestors(base)

def origin_digest(kind, original):
    """Versioned immutable origin. Never hash the advancing coverage graph.

    Original authority and boundary are retained, not rebound to a renewal.
    An authenticated archive must retain the original envelope and enrollment.
    """
    return pin(['mc01-origin/2', kind, original])


def qualify_pr(graph, proof, proof_pin, enrollment, enrollment_pin):
    """Use authenticated receipt/manifest and independent per-object metadata.
    This does not execute AG03 or attest the physical executor of a commit.
    """
    p = checked(proof, proof_pin)
    r = p['repository']
    e = enrolled(enrollment, enrollment_pin, r, 'commit', p['merged_at'])
    require(p['graph'] == pin(graph.doc) and graph.doc['repository'] == r and
            p['policy'] == e['policy'] and p['verifier'] == e['verifier'] and
            p['authority'] == e['authority'] and p['boundary'] == e['boundary'] and
            p['actor'] == OWNER and p['author'] == OWNER and p['base_repository'] == r and
            p['head_repository'] == r and p['merge_verified'] is True and
            p['receipt_attempt'] == 1 and p['receipt_head'] == p['head'] and
            p['receipt_base'] == p['base'] and digest(p['receipt']) and digest(p['manifest']) and
            native_id(p['pr']) and isinstance(p['mandate'], str) and bool(p['mandate']) and
            utc(e['start']) <= utc(p['receipt_at']) < utc(p['merged_at']), 'PR proof binding')
    allowed = {('OWNER', ('BeerBelgio',), 'NONE_DECLARED'),
               ('OWNER_DELEGATED', ('Echo',), 'NONE_DECLARED'),
               ('OWNER_DELEGATED', ('Codex',), 'NONE_DECLARED'),
               ('OWNER_DELEGATED', ('Codex', 'Echo'), 'INTERNAL')}
    require((p['role'], tuple(p['executors']), p['collaboration']) in allowed, 'mixed or unknown declaration')
    ids = graph.introduced(p['base'], p['head'], p['merge'])
    require(bool(ids) and set(p['commits']) == ids and p['inventory'] == pin(sorted(ids)), 'incomplete exact inventory')
    # The current graph pin authenticates observation, not the original PR.
    # All other fields bind the original accepted integration and its proof.
    original = {k: v for k, v in p.items() if k != 'graph'}
    origin = origin_digest('pr', original)
    result = {}
    for sha in sorted(ids):
        c = p['commits'][sha]
        require(c['parents'] == graph.rows[sha] and c['author'] == OWNER and c['committer'] == OWNER and
                c['bot'] is False and c['mixed'] is False and c['signature'] in ('valid', 'unsigned') and
                c['disposition'] == 'MANDATE_COVERED' and len(c['parents']) == 1, 'ambiguous branch object')
        result[sha] = {'repository': r, 'sha': sha, 'role': p['role'], 'proof': pin([origin, sha]), 'kind': 'branch'}
    result[p['merge']] = {'repository': r, 'sha': p['merge'], 'role': 'OWNER', 'proof': pin([origin, p['merge'], sorted(ids)]), 'kind': 'wrapper'}
    return result

def qualify_personal(repo, sha, decision, decision_pin, enrollment, enrollment_pin, at):
    """Bridge from the existing independently evaluated SSH/GPG classifier."""
    e = enrolled(enrollment, enrollment_pin, repo, 'commit', at)
    d = checked(decision, decision_pin)
    require(oid(sha) and d == {'repository': repo, 'sha': sha, 'verdict': 'ELIGIBLE',
            'rule': 'owner-signed-commit', 'proof': d.get('proof'), 'authority': e['authority'],
            'boundary': e['boundary']} and digest(d['proof']), 'personal proof')
    return {'repository': repo, 'sha': sha, 'role': 'OWNER', 'proof': origin_digest('personal', d), 'kind': 'personal'}

def qualify_release(row, original, original_pin, enrollment, enrollment_pin, at):
    p = checked(original, original_pin)
    r = row['repository']
    e = enrolled(enrollment, enrollment_pin, r, 'release', at)
    require(native_id(row['id']) and isinstance(row['tag'], str) and re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}', row['tag']) and
            oid(row['target']) and row['draft'] is False and row['prerelease'] is False and
            row['reachable'] is True and p['repository'] == r and p['release'] == row['id'] and
            p['tag'] == row['tag'] and p['target'] == row['target'] and p['at'] == row['published_at'] and
            p['actor'] == OWNER and p['attempt'] == 1 and digest(p['receipt']) and
            p['verifier'] == e['verifier'] and p['authority'] == e['authority'] and
            p['boundary'] == e['boundary'] and utc(e['start']) <= utc(p['at']) <= utc(at), 'release publication proof')
    return {'group': group(r, 'release', row['tag']), 'native': row['id'], 'identity': row['tag'], 'repository': r, 'fingerprint': pin([r, row['id'], row['tag'], row['target'], row['published_at']]), 'proof': origin_digest('release', p)}

def qualify_pages(row, proof, proof_pin, provenance, enrollment, enrollment_pin, at):
    p = checked(proof, proof_pin)
    r = row['repository']
    e = enrolled(enrollment, enrollment_pin, r, 'run', at)
    require(r != DES and row['workflow'] == SOURCES[r] and row['head_repository'] == r and
            row['branch'] == 'main' and oid(row['head']) and native_id(row['run']) and
            row['attempt'] == 1 and row['conclusion'] == 'success' and row['status'] == 'completed' and
            native_id(p['deployment']) and p['status'] == 'success' and p['repository'] == r and
            p['run'] == row['run'] and p['head'] == row['head'] and p['workflow'] == row['workflow'] and
            p['authority'] == e['authority'] and p['boundary'] == e['boundary'] and
            p['verifier'] == e['verifier'] and utc(e['start']) <= utc(p['at']) <= utc(at), 'Pages deployment proof')
    q = provenance.get(row['head'])
    require(q and q['repository'] == r and q['sha'] == row['head'] and q['role'] in ('OWNER', 'OWNER_DELEGATED') and digest(q['proof']) and
            p['provenance'] == q['proof'], 'Pages provenance')
    return {'group': group(r, 'run', row['head']), 'native': row['run'], 'identity': row['head'], 'repository': r, 'fingerprint': pin([r, row['run'], row['head'], row['workflow'], row['attempt']]), 'proof': origin_digest('pages', p)}


def replay_origin(kind, archive, archive_pin, current, current_pin, observed_at, *,
                  observed_proof, observed_pin, accepted, graph=None, row=None, provenance=None):
    """Revalidate an already accepted original, never grant new historical credit.

    The archive, current enrollment and observed proof pins must come from the
    independently authenticated adapter. `accepted` is the prior credit map,
    read from validated storage, not supplied by an observation. Retain the
    original enrollment at its original decision instant; the successor grant
    gates the current observation, without rebinding the origin.
    """
    a = checked(archive, archive_pin)
    require(a['kind'] == kind and kind in ('pr', 'personal', 'release', 'pages'), 'origin kind')
    original, grant, at = a['proof'], a['enrollment'], a['at']
    r = grant['repository']
    operation = {'pr':'commit','personal':'commit','release':'release','pages':'run'}[kind]
    enrolled(current, current_pin, r, operation, observed_at)
    require(utc(at) <= utc(observed_at), 'origin after observation')
    observed = checked(observed_proof, observed_pin)
    if kind == 'pr':
        require(graph is not None and 'graph' not in original and
                observed == dict(original, graph=pin(graph.doc)), 'origin or observation drift')
        require(utc(original['merged_at']) <= utc(at), 'origin before integration')
        qualified = qualify_pr(graph, observed, observed_pin, grant, pin(grant))
        records = {group(r, 'commit', sha): commit_record(q, graph) for sha, q in qualified.items()}
    else:
        require(observed == original, 'origin drift')
        if kind == 'personal':
            require(graph is not None and graph.doc['repository'] == r and
                    original['sha'] in graph.first and len(graph.rows[original['sha']]) == 1,
                    'personal observation lineage')
            q = qualify_personal(r, original['sha'], original, pin(original), grant, pin(grant), at)
            qualified = q
            records = {group(r, 'commit', q['sha']): commit_record(q, graph)}
        else:
            require(row is not None and row['repository'] == r, 'missing current observation')
            if kind == 'release':
                qualified = qualify_release(row, original, pin(original), grant, pin(grant), at)
            else:
                qualified = qualify_pages(row, original, pin(original), provenance or {}, grant, pin(grant), at)
            records = {qualified['group']: credit_record(qualified, r, operation)}
    require(all(accepted.get(k) == v for k, v in records.items()), 'not an unchanged prior credit')
    return qualified


def credit_record(row, repository, kind):
    return {'fact': row['fingerprint'], 'decision': row['proof'],
            'native': group(repository, kind, row['native'])}


def commit_row(qualified, graph):
    r, sha = qualified['repository'], qualified['sha']
    require(r == graph.doc['repository'] and sha in graph.rows, 'commit observation missing')
    return dict(group=group(r, 'commit', sha), identity=sha, native=sha,
                fingerprint=pin([sha, graph.rows[sha]]), proof=qualified['proof'], verdict='ELIGIBLE')


def commit_record(qualified, graph):
    return credit_record(commit_row(qualified, graph), qualified['repository'], 'commit')


def project(metric, boundary, boundary_pin, coverage, coverage_pins, previous, prior_metric, at):
    """All-or-hold isolated projection. Coverage pins are external trust inputs.

    Each complete scope inventory is bound to the approved start and includes
    every prospective group with an explicit ELIGIBLE/EXCLUDED disposition.
    Adapter qualification of that completeness is a separate, mandatory gate.
    The candidate has NO local acquisition; BUILDS stays frozen.
    """
    prior = deepcopy(previous)
    def hold(reason):
        return {'status': 'HOLD', 'reason': reason, 'credits': prior, 'metric': deepcopy(prior_metric)}
    try:
        require(metric in SCOPES and prior_metric['baseline']['value'] == BASE[metric] and
                prior_metric['value'] == BASE[metric] + len(prior) and
                (prior_metric['delta'] == len(prior) if prior_metric['mode'] == 'BASELINE_DELTA'
                 else prior_metric['mode'] == 'BASELINE_ONLY' and not prior and prior_metric['delta'] is None), 'baseline/credit consistency')
        b = checked(boundary, boundary_pin)
        require(b['metric'] == metric and b['schema'] == 'mc01-boundary-candidate/1', 'boundary schema')
        required = SCOPES[metric]
        scopes = {(x['repository'], x['kind']): x for x in b['scopes']}
        require(set(scopes) == required and len(scopes) == len(b['scopes']), 'incomplete boundary scope')
        require(metric != 'BUILDS', 'local build coverage not qualified')
        require(set(coverage) == set(coverage_pins) == required, 'incomplete coverage scope')
        eligible, excluded = {}, set()
        for scope, s in scopes.items():
            old = set(s['represented']); review = set(s['review']); bridge = set(s['transition'])
            require(all(digest(x) for x in old | review | bridge) and not (old & review or old & bridge or review & bridge) and
                    digest(s['proof']) and oid(s['start']), 'boundary partition')
            c = checked(coverage[scope], coverage_pins[scope])
            require(c['repository'] == scope[0] and c['kind'] == scope[1] and c['boundary'] == boundary_pin and
                    c['start'] == s['start'] and c['complete'] is True and utc(c['at']) == utc(at), 'coverage binding')
            rows = c['rows']; keys = [x['group'] for x in rows]
            require(len(set(keys)) == len(keys) and c['inventory'] == pin(sorted(keys)) and
                    not set(keys).intersection(old | review | bridge), 'domain overlap or incomplete inventory')
            for x in rows:
                g = x['group']
                require((oid(x['identity']) if scope[1] == 'commit' else
                         isinstance(x['identity'], str) and bool(x['identity'])) and
                        (x['native'] == x['identity'] if scope[1] == 'commit' else native_id(x['native'])) and
                        g == group(*scope, x['identity']) and digest(x['fingerprint']) and digest(x['proof']) and
                        g not in eligible and g not in excluded, 'duplicate or invalid group')
                require(x['verdict'] in ('ELIGIBLE', 'EXCLUDED'), 'unresolved prospective fact')
                if x['verdict'] == 'ELIGIBLE':
                    eligible[g] = {'fact': x['fingerprint'], 'decision': x['proof'], 'native': group(*scope, x['native'])}
                else:
                    excluded.add(g)
        require(all(eligible.get(k) == v for k, v in prior.items()), 'credited fact drift')
        require(len({x['native'] for x in eligible.values()}) == len(eligible), 'native alias conflict')
        base = deepcopy(prior_metric['baseline']); keys = sorted(eligible)
        out = dict(prior_metric, value=base['value'] + len(keys), mode='BASELINE_DELTA',
                   quality='QUALIFIED_DISJOINT_DELTA', delta=len(keys),
                   evidence_sha256=hashlib.sha256(encode([boundary_pin, keys])[:-1]).hexdigest())
        return {'status': 'QUALIFIED', 'credits': eligible, 'metric': out}
    except (Blocked, KeyError, TypeError, ValueError, RecursionError):
        return hold('BOUNDARY_OR_EVIDENCE_HOLD')

def shadow_overlay(snapshot, credits, lanes):
    """No mutation or writes. Never pass an unqualified proposal to a writer."""
    out, state = deepcopy(snapshot), deepcopy(credits)
    for name in ('RELEASES', 'COMMITS', 'BUILDS'):
        if name not in lanes:
            continue
        try:
            result = lanes[name]()
            if result['status'] == 'QUALIFIED' and name != 'BUILDS':
                m = result['metric']
                require(all(result['credits'].get(k) == v for k, v in credits[name].items()) and
                        m['baseline'] == snapshot['metrics'][name]['baseline'] and
                        m['mode'] == 'BASELINE_DELTA' and m['delta'] == len(result['credits']) and
                        m['value'] == BASE[name] + len(result['credits']), 'credit loss or projection mismatch')
                out['metrics'][name] = deepcopy(result['metric'])
                state[name] = deepcopy(result['credits'])
        except (Blocked, KeyError, TypeError, ValueError, RecursionError):
            continue
    return out, state


def coalesce_pages(qualified, prior):
    """Dedup only already qualified runs. Preserve the existing chosen proof."""
    groups, runs = {}, {}
    for q in qualified:
        g, n = q['group'], (q['repository'], q['native'])
        require(g == group(q['repository'], 'run', q['identity']) and oid(q['identity']) and
                native_id(q['native']) and digest(q['proof']) and digest(q['fingerprint']), 'Pages group binding')
        require(n not in runs or runs[n] == q, 'run identity conflict')
        runs[n] = q
        groups.setdefault(g, []).append(q)
    selected = {}
    for g, rows in groups.items():
        if g in prior:
            require(prior[g] in rows, 'credited Pages proof drift')
            selected[g] = deepcopy(prior[g])
        else:
            selected[g] = deepcopy(min(rows, key=lambda x: int(x['native'])))
    require(set(prior) <= set(selected), 'credited Pages group missing')
    return selected


def migration_guard(old_authority, new_authority, checkpoint, candidate, old_pin, new_pin):
    """Compatibility check only. No standing renewal, authority mutation or writer."""
    checked(old_authority, old_pin); checked(new_authority, new_pin)
    require(checkpoint['authority'] == old_pin, 'checkpoint authority mismatch')
    for key in ('seed', 'frontier', 'merge_boundary'):
        require(old_authority[key] == new_authority[key], 'existing migration boundary changed')
    require(old_authority['bounds']['MERGES'] == new_authority['bounds']['MERGES'], 'MERGES bounds changed')
    require(candidate['authority'] == new_pin and candidate['cutover'] == checkpoint['cutover'] and
            candidate['merge_boundary'] == checkpoint['merge_boundary'] and
            candidate['credits']['MERGES'] == checkpoint['credits']['MERGES'], 'MERGES compatibility')
    for name, old in checkpoint['credits'].items():
        require(all(candidate['credits'][name].get(k) == v for k,v in old.items()), 'prior credit drift')
    return True
