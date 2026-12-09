"""Prospective aggregation and isolated Git checkpoint for hosted qualification.

Decision and scope receipts are independently pinned inputs. This seam accepts
only synthetic inputs. It does not import historical journals or credentials.
"""
from pathlib import Path
import re

from adapters import Adapter
from des_snapshot import metric
from memory import digest, instant, require, validate_resource
from operational_snapshot import HISTORICAL, SYNTHETIC_POLICY, decode, ident, parse, qualified_group, registry
from snapshot_output import _Writer, git, local_remote
from snapshot_provider import encode, fields, hex64, sha

LOCAL_KINDS = {
    'BUILDS': 'build_delivered',
    'REVISIONS': 'local_patch_revision',
    'TEST SESSIONS': 'test_session',
}
STATE_REF = 'refs/heads/qualification-storage'
STATE_PATH = 'checkpoint.json'


def observe_notice(journal, transport, registry_doc, notice, cutoff):
    """Treat a wake-up as a locator, not evidence or a claim to credit."""
    fields(notice, 'source kind native')
    sources = registry(registry_doc)
    source = sources.get(notice['source'])
    kind = notice['kind']
    require(source is not None and kind in source['kinds'], 'notice scope')
    validate_resource(kind, notice['native'])
    require(transport._token is None and transport._exchange != transport._https,
            'only offline qualification transport')
    adapter = Adapter(transport, source['id'], source['locator'])
    with journal.tx():
        start = adapter.guard()
        require(start['payload']['full_name'] == source['locator'] and
                start['payload']['default_branch'] == 'main', 'notice repository identity')
        checkpoint = journal.sync(adapter, kind, cutoff)
        matches = [r for r in journal.rows(source['id'], kind) if r['rid'] == notice['native']]
        require(len(matches) == 1, 'notified fact missing from observation')
        require(adapter.guard() == start, 'notice repository drift')
        return checkpoint, matches[0]['state']

def item_key(row):
    return [row['metric'], row['source'], row['kind'], row['native']]


def event_group(row, sources, facts, local):
    kind = row['kind']
    if kind in LOCAL_KINDS.values():
        fields(row, 'metric source kind native at fact_sha256 evidence_sha256 disposition')
        require(LOCAL_KINDS.get(row['metric']) == kind, 'local metric mismatch')
        fact = local.get((row['source'], kind, row['native']))
        require(fact is not None and digest(fact) == row['fact_sha256'], 'local fact binding')
        require(fact['state'] == 'VERIFIED' and fact['evidence_sha256'] == row['evidence_sha256'],
                'local verification missing')
        require(instant(fact['at']) == instant(row['at']), 'local event time')
        return row['source'], kind, row['native']
    return qualified_group(row, sources, facts)


def reproject(seed_raw, seed_pin, prior, *, registry_doc, facts, coverage,
              local_rows, authority_raw, authority_pin, at):
    """Use complete *prospective* scope, without requiring full legacy rows."""
    seed = decode(seed_raw, seed_pin)
    sources = registry(registry_doc)
    authority = parse(authority_raw, authority_pin)
    fields(authority, 'synthetic scope_sha256 boundaries decisions projects activities')
    require(authority['synthetic'] is True, 'synthetic authority required')
    require(authority['scope_sha256'] == digest([registry_doc, facts, coverage, local_rows]),
            'scope receipt does not bind observations')
    require(isinstance(coverage, list) and coverage, 'coverage required')
    seen_scopes = {(s['source_id'], s['kind']) for s in coverage}
    require(len(seen_scopes) == len(coverage) and seen_scopes ==
            {(rid, k) for rid, source in sources.items() for k in source['kinds']},
            'incomplete coverage')
    require(set(facts) == set(sources) and all(set(facts[rid]) == set(s['kinds'])
            for rid, s in sources.items()), 'incomplete fact inventory')
    require(max(instant(s['cutoff']) for s in coverage) == instant(at), 'scope cutoff mismatch')
    local = {}
    for fact in local_rows:
        fields(fact, 'source kind native at state evidence_sha256')
        ident(fact['source'])
        ident(fact['native'])
        hex64(fact['evidence_sha256'])
        require(fact['kind'] in LOCAL_KINDS.values() and instant(fact['at']) <= instant(at),
                'invalid local observation')
        key = (fact['source'], fact['kind'], fact['native'])
        require(key not in local, 'duplicate local fact')
        local[key] = fact

    bounds = authority['boundaries']
    require(set(bounds) == set(HISTORICAL), 'boundary inventory')
    accepted = {tuple(item_key(row)): row for row in prior}
    for name in HISTORICAL:
        fields(bounds[name], 'anchor groups covered_sha256')
        ident(bounds[name]['anchor'])
        hex64(bounds[name]['covered_sha256'])
        require(bounds[name]['groups'] == sorted(set(bounds[name]['groups'])),
                'boundary groups must be unique and sorted')
        for pin in bounds[name]['groups']:
            hex64(pin)
    for row in authority['decisions']:
        require(row['metric'] in HISTORICAL and instant(row['at']) <= instant(at), 'decision scope')
        require(row['disposition'] in ('ELIGIBLE', 'EXCLUDED', 'SUPPORT', 'REVIEW', 'MAINTENANCE'),
                'decision disposition')
        hex64(row['evidence_sha256'])
        group = event_group(row, sources, facts, local)
        if row['disposition'] != 'ELIGIBLE':
            group = None
        entry = dict(row, group=digest(list(group)) if group else None)
        key = tuple(item_key(entry))
        require(key not in accepted or accepted[key] == entry, 'conflicting decision')
        accepted[key] = entry

    metrics = {}
    for name in HISTORICAL:
        b = seed['metrics'][name]['baseline']
        require(b is not None, 'expected preserved baseline')
        boundary = bounds[name]
        groups = sorted({row['group'] for row in accepted.values()
                         if row['metric'] == name and row['group'] is not None})
        require(not set(groups).intersection(boundary['groups']), 'baseline overlap')
        require(boundary['covered_sha256'] == digest([authority['scope_sha256'], name,
                                                       boundary['anchor'], boundary['groups'],
                                                       groups]),
                'positive prospective coverage not qualified')
        metrics[name] = metric(b['value'] + len(groups), 'BASELINE_DELTA', b['scope'],
                               [b, boundary['anchor'], groups], baseline=b, delta=len(groups))
    projects = authority['projects']
    activities = authority['activities']
    require(activities == sorted(set(activities)), 'activity identity collision')
    for activity in activities:
        ident(activity)
    metrics['PROJECTS'] = metric(len(projects), 'FULL', 'des-catalog', projects)
    metrics['ACTIVITIES'] = metric(len(activities), 'FULL', 'des-catalog', activities)
    raw = encode(dict(seed, cutoff=at, sources=coverage, metrics=metrics, projects=projects))
    decode(raw, sha(raw))
    return raw, [accepted[key] for key in sorted(accepted)]


def snapshot_projection(doc):
    """No new snapshot for changes to cutoffs/anchors/evidence alone."""
    return dict(projects=doc['projects'], policy=doc['policy'], synthetic=doc['synthetic'],
                scopes=[{k: v for k, v in s.items() if k not in ('anchor', 'cutoff')}
                        for s in doc['sources']],
                metrics={key: {k: v for k, v in m.items() if k != 'evidence_sha256'}
                         for key, m in doc['metrics'].items()})


class SyntheticStorage:
    """Single-file Git checkpoint on an isolated bare repository.

    The caller stores only fixture data. A production projection requires its
    own public-data allowlist. It must not publish the private export.
    """
    def __init__(self, work, remote):
        self.work = Path(work).resolve()
        target = Path(remote).resolve()
        require(target.is_relative_to(self.work.parent), 'qualification remote outside scratch')
        self.address = local_remote(target)
        require(not git(target, 'remote').strip(), 'qualification remote must not forward')
        self.writer = _Writer(STATE_REF, git)

    def head(self):
        return self.writer.ref(self.work, self.address)

    def load(self, oid):
        require(type(oid) is str and re.fullmatch('[a-f0-9]{40}', oid), 'checkpoint head required')
        git(self.work, 'fetch', '--no-tags', self.address, oid)
        raw_tree = git(self.work, 'ls-tree', '-r', oid).decode().splitlines()
        require(len(raw_tree) == 1 and raw_tree[0].startswith('100644 blob ') and
                raw_tree[0].endswith('\t' + STATE_PATH), 'checkpoint tree')
        raw = git(self.work, 'show', oid + ':' + STATE_PATH)
        envelope = parse(raw, sha(raw), limit=4 * 1024 * 1024)
        fields(envelope, 'state sha256')
        state = envelope['state']
        require(digest(state) == envelope['sha256'] and state.get('synthetic') is True,
                'checkpoint integrity')
        return state

    def save(self, expected, state):
        require(self.head() == expected, 'stale checkpoint')
        require(state.get('synthetic') is True, 'synthetic checkpoint required')
        if expected is not None and state == self.load(expected):
            return expected
        raw = encode(dict(state=state, sha256=digest(state)))
        require(len(raw) <= 4 * 1024 * 1024, 'checkpoint bound')
        blob = git(self.work, 'hash-object', '-w', '--stdin', data=raw).decode().strip()
        tree = git(self.work, 'mktree', data=f'100644 blob {blob}\t{STATE_PATH}\n'.encode()).decode().strip()
        parents = ['-p', expected] if expected else []
        oid = git(self.work, 'commit-tree', tree, *parents,
                  data=b'Operational Recovery synthetic checkpoint\n').decode().strip()
        require(self.head() == expected, 'stale checkpoint')
        git(self.work, 'push', '--porcelain', self.address, oid + ':' + STATE_REF)
        require(self.head() == oid and self.load(oid) == state, 'uncertain checkpoint outcome')
        return oid


def output_intent(previous_raw, next_raw):
    previous = decode(previous_raw, sha(previous_raw))
    candidate = decode(next_raw, sha(next_raw))
    if snapshot_projection(previous) == snapshot_projection(candidate):
        return None
    require(instant(candidate['cutoff']) > instant(previous['cutoff']), 'stale changed snapshot')
    return sha(next_raw)


def reconcile_output(writer, work, address, expected, raw, pin):
    """Determine whether a pending write happened. Never push during recovery."""
    require(sha(raw) == pin, 'candidate bytes drift')
    actual = writer.ref(work, address)
    if actual == expected:
        return None
    require(actual is not None, 'output ref disappeared')
    stored, _ = writer.read(work, address, actual, pin)
    parents = writer.run(work, 'rev-list', '--parents', '-n', '1', actual).decode().split()
    require(stored == raw and parents == [actual, expected], 'unexpected output successor')
    return actual
