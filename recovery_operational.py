"""Bounded public-state acquisition and projection. No private archive input."""
from copy import deepcopy
import re

from adapters import Adapter
from des_snapshot import metric
from memory import instant, require
from operational_snapshot import DES_REGISTRY_CANDIDATE, HISTORICAL, _validate, ident, parse
from recovery_cycle import snapshot_projection
from recovery_git import sealed, unseal
from recovery_standing import classify_commit
from recovery_workflow import qualitative_projects, reaches
from snapshot_provider import encode, fields, hex64, sha
from fc08_github_writer import _informational

PROVIDER_ID = '1471968926'
FC08_PIN = 'c03474f2111219fc9a6cf46559047a09f50aaaf38af7ad8b8638cfa70c5ef079'
FC08_COMMIT = '9f47a9f9501ab21c8c95ffa9a47f66f31158ca64'
FC08_POLICY = 'FC08-INFORMATIONAL/1'
POLICY = 'DES-RECOVERY/1'
STORAGE = 'refs/heads/storage'
STATE_PATH = 'checkpoint.json'
SNAPSHOT = 'snapshots/current.json'
HISTORY = dict(zip(HISTORICAL, (19, 1370, 119, 201, 27, 33)))
GITHUB_KINDS = dict(commit='COMMITS', release='RELEASES', pr='MERGES', run='BUILDS')
LOCAL_KINDS = dict(build='BUILDS', revision='REVISIONS', test='TEST SESSIONS')
ALLOWED = {
    rid: ('commit', 'release', 'pr') if item[1] == 'DES' else ('commit', 'release', 'run')
    for rid, item in DES_REGISTRY_CANDIDATE.items()
}


PAGES_WORKFLOWS = {'1366402920': 355928915, '1383674086': 365848393, '1427040556': 390569397}


def oid(value):
    require(type(value) is str and re.fullmatch('[a-f0-9]{40}', value), 'invalid commit')


def number_id(value):
    require(type(value) is str and re.fullmatch('[1-9][0-9]{0,19}', value), 'invalid native ID')


def permitted(source, kind, native):
    require(type(kind) is str and type(source) is str, 'invalid scope')
    if kind in LOCAL_KINDS:
        ident(source)
        ident(native)
        require(source not in ALLOWED and not source.isdecimal(), 'local namespace')
    else:
        require(source in ALLOWED and kind in ALLOWED[source], 'source not allowed')
        (oid if kind == 'commit' else number_id)(native)


def authority(raw, trusted_pin):
    a = parse(raw, trusted_pin, limit=256 * 1024)
    fields(a, 'schema seed des_head frontier bounds decisions local' +
           (' merge_boundary' if 'merge_boundary' in a else ''))
    require(a['schema'] == POLICY and a['seed'] == FC08_PIN, 'authority contract')
    oid(a['des_head'])
    require(set(a['frontier']) == set(ALLOWED), 'frontier inventory')
    for anchor in a['frontier'].values():
        oid(anchor)
    require(set(a['bounds']) == set(HISTORICAL), 'metric boundary inventory')
    for b in a['bounds'].values():
        fields(b, 'proof represented covered')
        if b['proof'] is not None:
            hex64(b['proof'])
        else:
            require(not b['covered'], 'missing coverage evidence')
        for key in ('represented', 'covered'):
            require(type(b[key]) is list and b[key] == sorted(set(b[key])), 'boundary identities')
            for item in b[key]:
                hex64(item)
    if 'merge_boundary' in a:
        boundary = a['merge_boundary']
        fields(boundary, 'schema frontier start historical')
        require(boundary['schema'] == 'des-merges-boundary/1' and
                boundary['frontier'] == a['frontier']['1478953693'], 'MERGES boundary binding')
        oid(boundary['start'])
        require(type(boundary['historical']) is dict, 'MERGES historical inventory')
        for native, proof in boundary['historical'].items():
            number_id(native)
            hex64(proof)
        bound = a['bounds']['MERGES']
        require(bound['proof'] == sha(encode(boundary)) and not bound['covered'] and
                set(bound['represented']) <= {group('1478953693', 'pr', native)
                                              for native in boundary['historical']}, 'MERGES boundary proof')
    keys = set()
    for row in a['decisions']:
        fields(row, 'fact disposition proof')
        hex64(row['fact'])
        hex64(row['proof'])
        require(row['disposition'] in ('ELIGIBLE', 'EXCLUDED') and row['fact'] not in keys,
                'duplicate or invalid qualified decision')
        keys.add(row['fact'])
    for row in a['local']:
        fields(row, 'source kind native artifact dedup')
        require(row['kind'] in LOCAL_KINDS, 'local evidence kind')
        permitted(row['source'], row['kind'], row['native'])
        hex64(row['artifact'])
        if row['kind'] == 'build':
            hex64(row['dedup'])
        else:
            require(row['dedup'] is None, 'unexpected local crosswalk')
    return a


def fact(source, kind, native, group, proof, status):
    permitted(source, kind, native)
    require(status in ('candidate', 'support'), 'observation status')
    hex64(group)
    hex64(proof)
    return dict(source=source, kind=kind, native=native, group=group, proof=proof, status=status)


def group(source, kind, native):
    return sha(encode([source, kind, native]))



def merge_domain(adapter, boundary, head, rows):
    """Complete first-parent graph and stable PR inventory, not timestamps."""
    frontier, start = boundary['frontier'], boundary['start']
    graph = {}
    if head != frontier:
        commits, meta = adapter.pages(adapter.base + '/compare/' + frontier + '...' + head,
                                      envelope='commits', key='sha')
        require(meta['base_commit']['sha'] == meta['merge_base_commit']['sha'] == frontier and
                meta['status'] == 'ahead' and meta['behind_by'] == 0 and
                meta['ahead_by'] == meta['total_commits'] == len(commits), 'MERGES graph coverage')
        for commit in commits:
            key = commit['sha']
            oid(key)
            parents = [parent['sha'] for parent in commit['parents']]
            require(parents and key not in graph and key != frontier, 'MERGES graph object')
            for parent in parents:
                oid(parent)
            graph[key] = parents
    chain = []
    cursor = head
    while cursor != frontier:
        require(cursor in graph and cursor not in chain, 'MERGES first-parent coverage')
        chain.append(cursor)
        cursor = graph[cursor][0]
    require(start == frontier or start in chain, 'MERGES exercise anchor')
    prospective_chain = chain if start == frontier else chain[:chain.index(start)]
    transition_chain = set(chain) - set(prospective_chain)
    new_merges = {commit for commit in prospective_chain if len(graph[commit]) != 1}
    bridge_merges = {commit for commit in transition_chain if len(graph[commit]) != 1}
    historical = boundary['historical']
    seen_history, seen_new, seen_bridge, seen_native, seen_merges = set(), set(), set(), set(), set()
    eligible = set()
    for row in rows:
        if row['base']['ref'] != 'main' or not row['merged_at']:
            continue
        native, merged = str(row['id']), row['merge_commit_sha']
        number_id(native)
        oid(merged)
        require(native not in seen_native and merged not in seen_merges, 'MERGES duplicate identity')
        seen_native.add(native)
        seen_merges.add(merged)
        evidence = [native, row['number'], row['base']['sha'], row['head']['sha'], merged, row['merged_at']]
        proof = sha(encode(evidence))
        if native in historical:
            require(proof == historical[native] and merged not in prospective_chain,
                    'MERGES historical fact drift')
            seen_history.add(native)
            if merged in graph:
                require(merged in bridge_merges and graph[merged] == [row['base']['sha'], row['head']['sha']],
                        'MERGES transition lineage')
                seen_bridge.add(merged)
            continue
        # Separate complete inventory from qualification. A stale base is
        # observable only for a proved first-parent advance past that base.
        # It never reaches the eligibility path, even with a cached receipt.
        declared, tip = row['base']['sha'], row['head']['sha']
        oid(declared)
        oid(tip)
        require(merged in new_merges and len(graph[merged]) == 2 and
                graph[merged][1] == tip,
                'MERGES prospective lineage')
        seen_new.add(merged)
        actual = graph[merged][0]
        if actual != declared:
            # A linear topic based on the recorded main, with only other
            # two-parent integrations intervening. No absent or side base.
            older = chain[chain.index(merged) + 1:] + [frontier]
            require(declared in older and all(len(graph[x]) == 2
                    for x in older[:older.index(declared)]), 'MERGES unrelated base')
            # No topic object may have already entered through the intervening
            # main history. Missing or cyclic topic edges are not recoverable.
            integrated, stack = set(), [actual]
            while stack:
                node = stack.pop()
                if node in integrated or node == declared or node not in graph:
                    continue
                integrated.add(node)
                stack.extend(graph[node])
            require(tip != declared, 'MERGES empty topic')
            cursor, visited = tip, set()
            while cursor != declared:
                require(cursor in graph and cursor not in chain and cursor not in visited and cursor not in integrated
                        and len(graph[cursor]) == 1, 'MERGES unproved topic')
                visited.add(cursor)
                cursor = graph[cursor][0]
            continue
        eligible.add(native)
    require(seen_history == set(historical) and seen_new == new_merges and seen_bridge == bridge_merges,
            'MERGES incomplete inventory')
    return eligible


def github_facts(adapter, kind, frontier, *, rules=None, signatures=None, workflow=None,
                 standing_rules=None, records=None, migration=None):
    """Bound observations to one allowed source and kind, with Git ancestry proof."""
    source = adapter.repo
    configured = workflow.sources.get(source, {}) if workflow else {}
    pages_workflow = configured.get('pages', PAGES_WORKFLOWS.get(source))
    before = adapter.guard()['payload']
    require(before['full_name'] == DES_REGISTRY_CANDIDATE[source][0] and
            before['private'] is False and before['default_branch'] == 'main', 'source drift')
    head = adapter.head()
    first_parent = set()
    if kind == 'commit':
        if head == frontier:
            rows = []
        else:
            rows, meta = adapter.pages(adapter.base + '/compare/' + frontier + '...' + head,
                                       envelope='commits', key='sha')
            require(meta['base_commit']['sha'] == frontier and meta['merge_base_commit']['sha'] == frontier
                    and meta['status'] == 'ahead' and meta['behind_by'] == 0
                    and meta['ahead_by'] == len(rows), 'frontier not proved')
            graph = {r['sha']: [p['sha'] for p in r['parents']] for r in rows}
            # Git compare establishes reachability from the independently pinned
            # frontier. Side-branch parents can already be in the frontier history.
            require(head in graph and frontier not in graph, 'commit coverage')
            if rules:
                cursor = head
                while cursor in graph and cursor not in first_parent and graph[cursor]:
                    first_parent.add(cursor)
                    cursor = graph[cursor][0]
                if cursor != frontier:
                    # Reachable side history remains observable even when the
                    # approved frontier is absent from the first-parent chain.
                    first_parent.clear()
    elif kind == 'release':
        route = adapter.base + '/releases'
        rows = adapter.stable(lambda: adapter.pages(route)[0])
    elif kind == 'pr':
        rows = adapter.stable(lambda: adapter.pages(
            adapter.base + '/pulls', state='all', sort='updated', direction='desc')[0])
    else:
        require(kind == 'run', 'source kind')
        route = adapter.base + f'/actions/workflows/{pages_workflow}/runs'
        rows = adapter.stable(lambda: adapter.pages(route, envelope='workflow_runs')[0])
    boundary = migration.get('merge_boundary') if migration and kind == 'pr' else None
    domain = merge_domain(adapter, boundary, head, rows) if boundary else None
    out, assessments = [], {}
    for row in rows:
        native = row['sha'] if kind == 'commit' else str(row['id'])
        if kind == 'commit':
            association = row.get('author')
            status = 'candidate' if association and association.get('type') == 'User' else 'support'
            evidence = [native, [p['sha'] for p in row['parents']]]
            identity = native
        elif kind == 'release':
            status = 'candidate' if row['draft'] is False and row['prerelease'] is False and row['published_at'] else 'support'
            evidence = [native, row['tag_name'], row['published_at'], row['draft'], row['prerelease']]
            identity = row['tag_name']
        elif kind == 'pr':
            if row['base']['ref'] != 'main' or not row['merged_at']:
                continue
            status = 'candidate'
            evidence = [native, row['number'], row['base']['sha'], row['head']['sha'],
                        row['merge_commit_sha'], row['merged_at']]
            identity = native
        else:
            require(row['workflow_id'] == pages_workflow, 'unexpected Pages workflow')
            if row['head_branch'] != 'main':
                continue
            status = 'candidate' if row['conclusion'] == 'success' and row['status'] == 'completed' else 'support'
            evidence = [native, row['head_sha'], row['workflow_id'], row['run_attempt'], row['conclusion']]
            identity = row['head_sha']
        item = fact(source, kind, native, group(source, kind, identity), sha(encode(evidence)), status)
        if rules and kind == 'commit':
            verdict, proof = classify_commit(row, source=source, on_first_parent=native in first_parent,
                                             doc=rules, lookup=signatures)
            if verdict != 'EXCLUDED':
                item['status'] = 'candidate'
            assessments[sha(encode(item))] = dict(verdict=verdict, proof=proof, rule='owner-signed-commit')
        elif rules and kind == 'run' and status == 'candidate':
            if row['run_attempt'] == 1 and (row.get('head_repository') or {}).get('id') == int(source):
                assessments[sha(encode(item))] = dict(
                    verdict='PARENT', proof=group(source, 'commit', identity), rule='qualified-pages')
        # Exact owner-reviewed OLD no-credit facts only. Never infer an
        # exclusion from a missing/failed probe. The full graph and factual
        # inventory are still verified, and the original fact is retained.
        dispositions = getattr(workflow, 'merge_exclusions', {}) if domain is not None else {}
        disposed = native in dispositions
        if disposed:
            require(dispositions[native] == {'number': row['number'], 'fact': sha(encode(item))},
                    'DES historic disposition drift')
        if (domain is not None and native not in domain and
                native not in boundary['historical']):
            # Still a candidate in the exhaustive set. The all-or-nothing
            # projection retains its last good value pending explicit review.
            key = sha(encode(item))
            require(key not in (records or {}).get('decisions', {}), 'MERGES stale base had prior decision')
            print('MERGES review: pre-merge base differs from first parent; PR', row['number'])
        if (workflow and standing_rules and kind == 'pr' and not disposed and
                (domain is None or native in domain) and
                instant(row['merged_at']) >= instant(standing_rules['valid_from']) and
                (domain is None or instant(row['merged_at']) < instant(standing_rules['expires'])) and
                'merge' in standing_rules['sources'].get(source, ()) and
                migration['bounds']['MERGES']['proof'] is not None and
                item['group'] not in migration['bounds']['MERGES']['represented']):
            key = sha(encode(item))
            archive = records['decisions'].get(key)
            if archive is None:
                pr, provenance = workflow.pull(adapter, row, head)
                if provenance:
                    store_provenance(records, provenance)
                    archive = workflow.merge(adapter, pr, head)
                    if archive:
                        declaration = archive['merge']['execution']
                        converted = {'OWNER': 'OWNER', 'OWNER_DELEGATED': 'DELEGATED'}
                        store_provenance(records, dict(provenance, execution=converted[declaration]))
                        records['decisions'][key] = archive
            if archive:
                assessments[key] = dict(verdict='ELIGIBLE', proof=sha(encode(archive)), rule='workflow-merge')
        out.append(item)
    require(adapter.head() == head and adapter.guard()['payload'] == before, 'source moved during observation')
    return head, sorted(out, key=lambda x: x['native']), assessments


def retain(previous, rows, *, incremental):
    """Keep minimized facts and distinguish disappearance from mutation."""
    before = {item['native']: item for item in previous['facts']} if previous else {}
    active = dict(before) if incremental else {}
    active.update((item['native'], item) for item in rows)
    retired = {sha(encode(item)): item for item in previous.get('retired', [])} if previous else {}
    for native, old in before.items():
        new = active.get(native)
        if old != new:
            record = dict(observation=old, reason='ABSENT' if new is None else 'MODIFIED')
            retired[sha(encode(record))] = record
    return [active[key] for key in sorted(active)], [retired[key] for key in sorted(retired)]


def metric_name(row):
    return GITHUB_KINDS.get(row['kind']) or LOCAL_KINDS[row['kind']]


def validate_snapshot(raw, pin):
    doc = _validate(parse(raw, pin), False, POLICY)
    require({(s['source_id'], s['kind']) for s in doc['sources']} ==
            {(rid, k) for rid in ALLOWED for k in ('repository', 'commit', 'release')}, 'snapshot registry')
    for name in HISTORICAL:
        current = doc['metrics'][name]
        require(current['mode'] in ('BASELINE_DELTA', 'BASELINE_ONLY') and
                current['baseline']['value'] == HISTORY[name], 'baseline continuity')
    require(doc['metrics']['ACTIVITIES']['mode'] == 'FULL', 'catalog activity mode')
    return doc


def read_state(files):
    state = unseal(files[STATE_PATH])
    base_fields = 'schema authority cutover scopes local snapshot public_head public_pin credits review'
    extra = (' workflow_evidence' if 'workflow_evidence' in state else '')
    fields(state, (base_fields + ' standing assessments' if 'standing' in state else base_fields) + extra +
           (' merge_boundary' if 'merge_boundary' in state else ''))
    if 'merge_boundary' in state:
        hex64(state['merge_boundary'])
    if extra:
        fields(state['workflow_evidence'], 'decisions collaboration' + (' qualitative' if 'qualitative' in state['workflow_evidence'] else ''))
        for fp, proof in state['workflow_evidence']['decisions'].items():
            hex64(fp)
            require(set(proof) in ({'release'}, {'merge', 'receipt'}), 'workflow proof shape')
        for key, record in state['workflow_evidence']['collaboration'].items():
            fields(record, 'repository pr number head merge execution accepted_by_owner')
            require(key == group(record['repository'], 'collaboration', record['pr']) and
                    record['repository'] in ALLOWED and record['execution'] in
                    ('OWNER', 'DELEGATED', 'EXTERNAL', 'MIXED', 'AMBIGUOUS') and
                    type(record['accepted_by_owner']) is bool, 'collaboration proof')
            oid(record['head'])
            oid(record['merge'])
            number_id(record['pr'])
        if 'qualitative' in state['workflow_evidence']:
            from collab01_productive import validate_custody
            validate_custody(state['workflow_evidence'], state['authority'])
    if 'standing' in state:
        hex64(state['standing'])
        for fp, assessment in state['assessments'].items():
            hex64(fp)
            fields(assessment, 'verdict proof rule')
            require(assessment['rule'] in ('owner-signed-commit', 'qualified-pages', 'workflow-release', 'workflow-merge') and
                    assessment['verdict'] in ('ELIGIBLE', 'REVIEW', 'EXCLUDED', 'PARENT'), 'standing result')
            if assessment['verdict'] in ('ELIGIBLE', 'PARENT'):
                hex64(assessment['proof'])
            else:
                require(assessment['proof'] in ('bot', 'lineage-or-account', 'mixed-or-unknown',
                                                'no-signature', 'signature-not-authorized'), 'review code')
    require(state['schema'] == POLICY, 'state version')
    for key in ('authority', 'cutover', 'snapshot'):
        hex64(state[key])
    validate_snapshot(files[SNAPSHOT], state['snapshot'])
    oid(state['public_head'])
    hex64(state['public_pin'])
    require(set(state['credits']) == set(state['review']) == set(HISTORICAL), 'metric state')
    for key in HISTORICAL:
        require(type(state['review'][key]) is int and state['review'][key] >= 0, 'review count')
        for identity, approved in state['credits'][key].items():
            hex64(identity)
            fields(approved, 'fact decision native')
            hex64(approved['fact'])
            hex64(approved['decision'])
            hex64(approved['native'])
    all_rows = []
    for rid, inventory in state['scopes'].items():
        require(rid in ALLOWED and set(inventory) <= set(ALLOWED[rid]), 'state source scope')
        for kind, scope in inventory.items():
            fields(scope, 'head at facts retired' if 'retired' in scope else 'head at facts')
            for record in scope.get('retired', []):
                fields(record, 'observation reason')
                require(record['reason'] in ('ABSENT', 'MODIFIED'), 'invalid observation history')
                historical = record['observation']
                fields(historical, 'source kind native group proof status')
                require((rid, kind) == (historical['source'], historical['kind']), 'historical source scope')
                fact(**historical)
            oid(scope['head'])
            instant(scope['at'])
            for row in scope['facts']:
                fields(row, 'source kind native group proof status')
                require((rid, kind) == (row['source'], row['kind']), 'fact scope')
                all_rows.append(row)
    for row in state['local']:
        fields(row, 'source kind native group proof status')
        require(row['kind'] in LOCAL_KINDS, 'state local scope')
        all_rows.append(row)
    ids = set()
    for row in all_rows:
        fact(**row)
        key = (row['source'], row['kind'], row['native'])
        require(key not in ids, 'duplicate state identity')
        ids.add(key)
    return state


def prepare(files, seed, a, pin, transport, notice, catalog, at, *, standing=None, signatures=None, workflow=None, qualitative=None):
    """Only minimized facts are durable. Policy evidence comes from independent DES authority."""
    baseline = _informational(seed, FC08_PIN)
    cutoff = sha(encode(dict(seed=a['seed'], frontier=a['frontier'])))
    boundary = a.get('merge_boundary')
    boundary_pin = sha(encode(boundary)) if boundary else None
    if files:
        prior = read_state(files)
        require('merge_boundary' not in prior or prior['merge_boundary'] == boundary_pin,
                'MERGES boundary changed; checkpoint held')
        require(prior['cutover'] == cutoff, 'cutover changed')
        scopes, local = deepcopy(prior['scopes']), prior['local']
        require(standing is not None or 'standing' not in prior, 'standing authority revoked; checkpoint held')
        require(workflow is not None or not prior.get('workflow_evidence'),
                'workflow evidence paused; checkpoint held')
    else:
        prior = None
        require(not notice, 'bootstrap requires reconcile')
        scopes, local = {}, []
    rules, standing_pin = standing if standing is not None else (None, None)
    if rules:
        require(signatures is not None and rules['migration'] == pin and
                instant(rules['valid_from']) <= instant(at) < instant(rules['expires']),
                'standing authority inactive')
    same_grant = rules and prior is not None and prior.get('standing') == standing_pin
    assessments = dict(prior.get('assessments', {})) if same_grant else {}
    records = deepcopy((prior or {}).get('workflow_evidence', dict(decisions={}, collaboration={})))
    wanted = [(rid, kind) for rid in sorted(ALLOWED) for kind in ALLOWED[rid]]
    if notice:
        require(not rules or same_grant, 'new standing authority requires owner reconciliation')
        require(not boundary or (prior and prior.get('merge_boundary') == boundary_pin and prior['authority'] == pin),
                'MERGES boundary requires owner reconciliation')
        fields(notice, 'source kind native')
        route_kind = {'pages-head': 'run', 'collaboration': 'commit'}.get(notice['kind'], notice['kind'])
        selected = notice['source'], route_kind
        if notice['kind'] == 'collaboration':
            number_id(notice['native'])
            require(workflow is not None, 'collaboration evidence route disabled')
        elif notice['kind'] == 'pages-head':
            oid(notice['native'])
        else:
            permitted(*selected, notice['native'])
        require(selected in wanted, 'notice source')
        wanted = [item for item in wanted if item[0] == selected[0]]
    for rid, kind in wanted:
        adapter = Adapter(transport, rid, DES_REGISTRY_CANDIDATE[rid][0], max_pages=20)
        previous = scopes.setdefault(rid, {}).get(kind)
        enabled = rules and ('commit' if kind == 'commit' else 'pages') in rules['sources'].get(rid, ())
        enabled = enabled and kind in ('commit', 'run')
        incremental = kind == 'commit' and previous is not None and (not enabled or same_grant)
        anchor = previous['head'] if incremental else a['frontier'][rid]
        head, rows, found = github_facts(adapter, kind, anchor,
                                        rules=rules if enabled else None, signatures=signatures,
                                        workflow=workflow, standing_rules=rules, records=records, migration=a)
        if previous is not None:
            require(instant(at) >= instant(previous['at']), 'observation clock regressed')
            if previous['head'] != head and not incremental:
                _, ancestry = adapter.pages(adapter.base + '/compare/' + previous['head'] + '...' + head,
                                            envelope='commits', key='sha')
                require(ancestry['status'] == 'ahead' and ancestry['behind_by'] == 0 and
                        ancestry['base_commit']['sha'] == previous['head'], 'observed anchor regressed')
        kept, retired = retain(previous, rows, incremental=incremental)
        scopes[rid][kind] = dict(head=head, at=at, facts=kept, retired=retired)
        assessments.update(found)
        options = rules['sources'].get(rid, ()) if rules else ()
        if workflow and kind in ('release', 'run'):
            standing_evidence(workflow, adapter, kind, options, rules, head, kept, records,
                              assessments, a, signatures)
    if workflow and rules:
        for rid in sorted({rid for rid, _ in wanted}):
            if 'collaboration' not in rules['sources'].get(rid, ()) or rid == '1478953693':
                continue
            adapter = Adapter(transport, rid, DES_REGISTRY_CANDIDATE[rid][0], max_pages=20)
            collect_collaboration(workflow, adapter, scopes[rid]['commit']['head'], records,
                                  rules, signatures)
    if notice and notice['kind'] not in ('release', 'collaboration'):
        observed = scopes[selected[0]][selected[1]]['facts']
        if notice['kind'] == 'pages-head':
            expected_group = group(selected[0], 'run', notice['native'])
            require(any(row['group'] == expected_group and row['status'] == 'candidate' for row in observed),
                    'Pages success not observed; reconcile')
        else:
            require(any(row['native'] == notice['native'] for row in observed), 'notice fact not found; reconcile')

    seen = {(r['source'], r['kind'], r['native']): r for r in local}
    for item in a['local']:
        key = item['source'], item['kind'], item['native']
        row = fact(*key, item['dedup'] or group(*key), item['artifact'], 'candidate')
        require(key not in seen or seen[key] == row, 'local evidence conflict')
        seen[key] = row
    local = [seen[k] for k in sorted(seen)]
    rows = local + [row for inventory in scopes.values() for cell in inventory.values() for row in cell['facts']]
    decisions = {r['fact']: r for r in a['decisions']}
    metrics, review = {}, {}
    credits = deepcopy(prior['credits']) if prior else {name:{} for name in HISTORICAL}
    old = validate_snapshot(files[SNAPSHOT], prior['snapshot']) if prior else None
    for name in HISTORICAL:
        bound = a['bounds'][name]
        accepted = credits[name]
        require(not set(accepted).intersection(bound['represented']), 'migration boundary overlaps credited group')
        selected = [r for r in rows if metric_name(r) == name and r['status'] == 'candidate']

        if name == 'MERGES' and boundary:
            historical = boundary['historical']
            history_review = sum(r['native'] in historical and r['group'] not in bound['represented']
                                 for r in selected)
            prospective = {sha(encode(r)): r for r in selected if r['native'] not in historical}
            active = (workflow is not None and rules and 'merge' in rules['sources'].get('1478953693', ()) and
                      ('1478953693', 'pr') in wanted)
            by_group = {r['group']: fp for fp, r in prospective.items()}
            require(all(by_group.get(key) == value['fact'] for key, value in accepted.items()),
                    'MERGES credited fact drift')
            pending = {fp for fp, r in prospective.items() if r['group'] not in accepted}
            dispositions = getattr(workflow, 'merge_exclusions', {})
            if dispositions:
                require(getattr(workflow, 'merge_boundary_pin', None) == boundary_pin,
                        'DES historic disposition boundary')
                observed = {r['native']: fp for fp, r in prospective.items()}
                require(all(observed.get(n) == x['fact'] and x['fact'] in pending
                            for n, x in dispositions.items()), 'DES historic disposition incomplete or credited')
                disposed = {x['fact'] for x in dispositions.values()}
                require(len(disposed) == len(dispositions), 'DES historic disposition duplicate')
                pending -= disposed
            qualified = {fp for fp in pending if active and assessments.get(fp, {}).get('verdict') == 'ELIGIBLE'
                         and assessments[fp]['rule'] == 'workflow-merge'
                         and fp in records['decisions'] and 'merge' in records['decisions'][fp]}
            # Entire prospective domain must be covered and qualified. A single
            # unresolved fact holds the prior value; no partial adoption.
            complete = active and pending == qualified
            if complete:
                for fp in sorted(qualified):
                    r = prospective[fp]
                    accepted[r['group']] = dict(fact=fp, decision=sha(encode([standing_pin, assessments[fp]])),
                                               native=group(r['source'], r['kind'], r['native']))
                pending.clear()
            review[name] = history_review + len(pending)
            base = dict(baseline['metrics'][name]['baseline'], policy=POLICY)
            if complete:
                groups = sorted(accepted)
                metrics[name] = metric(base['value'] + len(groups), 'BASELINE_DELTA', base['scope'],
                                       [bound, groups], baseline=base, delta=len(groups))
            elif old and old['metrics'][name]['mode'] == 'BASELINE_DELTA':
                metrics[name] = old['metrics'][name]
            else:
                metrics[name] = metric(base['value'], 'BASELINE_ONLY', base['scope'], base, baseline=base)
            continue
        # A reviewed manifest binds the entire prospective fact set. A changed
        # observation can remain in review without revoking an earlier decision.
        prospective = {sha(encode(r)): r for r in selected if r['group'] not in bound['represented']}
        approved = (set(prospective) == set(bound['covered']) and
                    set(prospective) <= decisions.keys() and bound['proof'] is not None)
        pending = set(prospective)
        added = False
        for fp, r in sorted(prospective.items()):
            ordinary = assessments.get(fp)
            if ordinary and ordinary['verdict'] == 'EXCLUDED':
                pending.discard(fp)
                continue
            if (ordinary and bound['proof'] is not None and
                    (ordinary['verdict'] == 'ELIGIBLE' or
                     ordinary['verdict'] == 'PARENT' and ordinary['proof'] in credits['COMMITS'])):
                decision_pin = sha(encode([standing_pin, ordinary]))
            elif approved and decisions[fp]['disposition'] == 'ELIGIBLE':
                decision_pin = decisions[fp]['proof']
            else:
                if approved or r['group'] in accepted and accepted[r['group']]['fact'] == fp:
                    pending.discard(fp)
                continue
            pending.discard(fp)
            identity = group(r['source'], r['kind'], r['native'])
            require(not any(previous['native'] == identity and key != r['group']
                            for key, previous in accepted.items()), 'native identity changed credit group')
            if r['group'] not in accepted:
                accepted[r['group']] = dict(fact=fp, decision=decision_pin, native=identity)
                added = True
        review[name] = len(pending)
        base = dict(baseline['metrics'][name]['baseline'], policy=POLICY)
        if approved or added:
            groups = sorted(accepted)
            metrics[name] = metric(base['value'] + len(groups), 'BASELINE_DELTA', base['scope'],
                                   [bound, groups], baseline=base, delta=len(groups))
        elif old and old['metrics'][name]['mode'] == 'BASELINE_DELTA':
            metrics[name] = old['metrics'][name]
        else:
            metrics[name] = metric(base['value'], 'BASELINE_ONLY', base['scope'], base, baseline=base)

    projects, activities = catalog
    if qualitative is not None:
        require(workflow is not None and notice is None, 'qualitative full observation only')
        records = qualitative(records, scopes)
    if workflow:
        projects = qualitative_projects(projects, records['collaboration'].values(), workflow.sources)
    metrics['PROJECTS'] = metric(len(projects), 'FULL', 'des-catalog', projects)
    metrics['ACTIVITIES'] = metric(len(activities), 'FULL', 'des-catalog', activities)
    if prior is None:
        source_rows = baseline['sources']
    else:
        source_rows = old['sources']
    result = []
    for source in source_rows:
        row = dict(source)
        rid = row['source_id']
        anchor = scopes[rid]['commit']['head']
        # Only the observations explicitly verified above alter the anchor.
        row.update(cutoff=max(cell['at'] for cell in scopes[rid].values()))
        if row['kind'] == 'commit':
            row.update(anchor=anchor)
        result.append(row)
    top = max(s['cutoff'] for s in result)
    raw = encode(dict(baseline, policy=POLICY, cutoff=top, sources=result, metrics=metrics, projects=projects))
    new_doc = validate_snapshot(raw, sha(raw))
    same = prior is not None and snapshot_projection(old) == snapshot_projection(new_doc)
    output = files[SNAPSHOT] if same else raw
    state = dict(schema=POLICY, authority=pin, cutover=cutoff, scopes=scopes, local=local,
                 snapshot=sha(output), public_head=prior['public_head'] if prior else FC08_COMMIT,
                 public_pin=prior['public_pin'] if prior else FC08_PIN, credits=credits, review=review)
    if boundary:
        state['merge_boundary'] = boundary_pin
    if rules:
        state.update(standing=standing_pin, assessments=assessments)
    if workflow or (prior and 'workflow_evidence' in prior):
        state['workflow_evidence'] = records
    if same and state['authority'] == prior['authority'] and state.get('standing') == prior.get('standing'):
        def observed(s):
            return {rid:{k:(cell['head'], cell['facts'], cell.get('retired', [])) for k, cell in inventory.items()}
                    for rid, inventory in s['scopes'].items()}
        if (state.get('merge_boundary') == prior.get('merge_boundary') and
                state.get('workflow_evidence') == prior.get('workflow_evidence') and
                observed(state) == observed(prior) and
                all(state[key] == prior[key] for key in ('local', 'credits', 'review')) and state.get('assessments') == prior.get('assessments')):
            return files
    candidate = {STATE_PATH: sealed(state), SNAPSHOT: output}
    read_state(candidate)
    return candidate


def store_provenance(records, item):
    key = group(item['repository'], 'collaboration', item['pr'])
    prior = records['collaboration'].get(key)
    require(prior is None or all(prior[k] == item[k] for k in ('number', 'head', 'merge', 'accepted_by_owner')),
            'collaboration lineage changed')
    if prior and prior['execution'] == 'EXTERNAL' and item['execution'] == 'MIXED':
        records['collaboration'][key] = item
        return
    if prior and prior['execution'] != 'AMBIGUOUS':
        require(item['execution'] in ('AMBIGUOUS', prior['execution']) or
                prior['execution'] == 'MIXED' and item['execution'] == 'EXTERNAL',
                'collaboration execution conflict')
        return
    records['collaboration'][key] = item


def collect_collaboration(workflow, adapter, head, records, rules, signatures):
    # Reconciliation observes missing notices within the bounded prospective
    # window. It does not import historical cross-repo PRs for credit.
    require(adapter.guard()['payload']['private'] is False, 'non-public collaboration source')
    since = rules['valid_from']

    def personal(row):
        verdict, _ = classify_commit(row, source=adapter.repo, on_first_parent=True,
                                     doc=rules, lookup=signatures)
        return verdict == 'ELIGIBLE'

    def recent():
        rows, _ = adapter.pages(adapter.base + '/pulls', state='all', sort='updated', direction='desc',
                               stop=lambda rows: bool(rows and instant(rows[-1]['updated_at']) < instant(since)))
        return [r for r in rows if r.get('merged_at') and r['base']['ref'] == 'main'
                and instant(r['merged_at']) >= instant(since)]

    rows = adapter.stable(recent)
    for row in rows:
        key = group(adapter.repo, 'collaboration', str(row['id']))
        previous = records['collaboration'].get(key)
        if previous and (previous['merge'], previous['head']) == (
                row['merge_commit_sha'], row['head']['sha']):
            continue
        _, record = workflow.pull(adapter, row, head, personal=personal)
        if record:
            store_provenance(records, record)
    require(adapter.head() == head, 'collaboration head drift')


def standing_evidence(workflow, adapter, kind, options, rules, head, rows, records,
                      assessments, migration, signatures):
    names = {'release': ('release', 'RELEASES'), 'run': ('pages', 'BUILDS')}
    route, name = names[kind]
    if route not in options:
        return
    bound = migration['bounds'][name]
    if bound['proof'] is None:
        return
    for row in rows:
        key = sha(encode(row))
        if row['status'] != 'candidate' or row['group'] in bound['represented']:
            continue
        archived = records['decisions'].get(key)
        if archived and route in ('merge', 'release'):
            evidence = archived.get(route)
            if evidence and instant(evidence['at']) >= instant(rules['valid_from']):
                assessments[key] = dict(verdict='ELIGIBLE', proof=sha(encode(archived)), rule='workflow-' + route)
            continue
        if kind == 'release':
            raw = adapter.get(adapter.base + '/releases/' + row['native']).body
            identity = group(adapter.repo, kind, raw['tag_name'])
            require(str(raw['id']) == row['native'] and identity == row['group'] and
                    sha(encode([row['native'], raw['tag_name'], raw['published_at'],
                                raw['draft'], raw['prerelease']])) == row['proof'],
                    'release changed after enumeration')
            if instant(raw['published_at']) < instant(rules['valid_from']):
                continue
            proof = workflow.publication(adapter, raw, head)
            if not proof or instant(proof['at']) < instant(rules['valid_from']):
                continue
            archive = {'release': proof}
            for previous in records['decisions'].values():
                prior = previous.get('release')
                if prior and prior['repository'] == proof['repository'] and (
                        prior['tag'] == proof['tag'] or prior['release'] == proof['release']):
                    require(prior == proof, 'release tag or identity conflict')
        else:
            if key not in assessments or assessments[key]['verdict'] != 'PARENT':
                continue
            run = adapter.get(adapter.base + '/actions/runs/' + row['native']).body
            target = run['head_sha']
            require(str(run['id']) == row['native'] and group(adapter.repo, kind, target) == row['group'] and
                    sha(encode([row['native'], target, run['workflow_id'], run['run_attempt'], run['conclusion']]))
                    == row['proof'] and run['head_repository']['id'] == int(adapter.repo) and
                    run['head_branch'] == 'main' and run['status'] == 'completed', 'Pages run drift')
            parent = adapter.get(adapter.base + '/commits/' + target).body
            require(parent['sha'] == target, 'Pages commit drift')
            # Reachable, personally signed provenance can qualify the deployment
            # even if the scope has no COMMITS credit for this head.
            if not reaches(adapter, target, head):
                continue
            verdict, proof = classify_commit(parent, source=adapter.repo, on_first_parent=True,
                                              doc=rules, lookup=signatures)
            if verdict == 'ELIGIBLE':
                assessments[key] = dict(verdict='ELIGIBLE', proof=proof, rule='qualified-pages')
            continue
        records['decisions'][key] = archive
        assessments[key] = dict(verdict='ELIGIBLE', proof=sha(encode(archive)), rule='workflow-' + route)
