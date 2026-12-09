"""Bounded public-state acquisition and projection. No private archive input."""
import re

from adapters import Adapter
from des_snapshot import metric
from memory import instant, require
from operational_snapshot import DES_REGISTRY_CANDIDATE, HISTORICAL, _validate, ident, parse
from recovery_cycle import snapshot_projection
from recovery_git import sealed, unseal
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
    fields(a, 'schema seed des_head frontier bounds decisions local')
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


def github_facts(adapter, kind, frontier):
    """Bound observations to one allowed source and kind, with Git ancestry proof."""
    source = adapter.repo
    before = adapter.guard()['payload']
    require(before['full_name'] == DES_REGISTRY_CANDIDATE[source][0] and
            before['private'] is False and before['default_branch'] == 'main', 'source drift')
    head = adapter.head()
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
    elif kind == 'release':
        route = adapter.base + '/releases'
        rows, _ = adapter.pages(route)
    elif kind == 'pr':
        rows, _ = adapter.pages(adapter.base + '/pulls', state='all', sort='updated', direction='desc')
    else:
        require(kind == 'run', 'source kind')
        rows, _ = adapter.pages(adapter.base + f'/actions/workflows/{PAGES_WORKFLOWS[source]}/runs',
                                envelope='workflow_runs')
    out = []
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
            require(row['workflow_id'] == PAGES_WORKFLOWS[source], 'unexpected Pages workflow')
            if row['head_branch'] != 'main':
                continue
            status = 'candidate' if row['conclusion'] == 'success' and row['status'] == 'completed' else 'support'
            evidence = [native, row['head_sha'], row['workflow_id'], row['run_attempt'], row['conclusion']]
            identity = row['head_sha']
        out.append(fact(source, kind, native, group(source, kind, identity), sha(encode(evidence)), status))
    require(adapter.head() == head and adapter.guard()['payload'] == before, 'source moved during observation')
    return head, sorted(out, key=lambda x: x['native'])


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
    fields(state, 'schema authority cutover scopes local snapshot public_head public_pin credits review')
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
            fields(scope, 'head at facts')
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


def prepare(files, seed, a, pin, transport, notice, catalog, at):
    """Only minimized facts are durable. Policy evidence comes from independent DES authority."""
    baseline = _informational(seed, FC08_PIN)
    cutoff = sha(encode(dict(seed=a['seed'], frontier=a['frontier'])))
    if files:
        prior = read_state(files)
        require(prior['cutover'] == cutoff, 'cutover changed')
        scopes, local = prior['scopes'], prior['local']
    else:
        prior = None
        require(not notice, 'bootstrap requires reconcile')
        scopes, local = {}, []
    wanted = [(rid, kind) for rid in sorted(ALLOWED) for kind in ALLOWED[rid]]
    if notice:
        fields(notice, 'source kind native')
        selected = notice['source'], 'run' if notice['kind'] == 'pages-head' else notice['kind']
        if notice['kind'] == 'pages-head':
            oid(notice['native'])
        else:
            permitted(*selected, notice['native'])
        require(selected in wanted, 'notice source')
        wanted = [item for item in wanted if item[0] == selected[0]]
    for rid, kind in wanted:
        adapter = Adapter(transport, rid, DES_REGISTRY_CANDIDATE[rid][0], max_pages=20)
        head, rows = github_facts(adapter, kind, a['frontier'][rid])
        previous = scopes.setdefault(rid, {}).get(kind)
        if previous is not None:
            require(instant(at) >= instant(previous['at']), 'observation clock regressed')
            if previous['head'] != head:
                _, ancestry = adapter.pages(adapter.base + '/compare/' + previous['head'] + '...' + head,
                                            envelope='commits', key='sha')
                require(ancestry['status'] == 'ahead' and ancestry['behind_by'] == 0 and
                        ancestry['base_commit']['sha'] == previous['head'], 'observed anchor regressed')
        scopes[rid][kind] = dict(head=head, at=at, facts=rows)
    if notice and notice['kind'] != 'release':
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
    credits = prior['credits'] if prior else {name:{} for name in HISTORICAL}
    old = validate_snapshot(files[SNAPSHOT], prior['snapshot']) if prior else None
    for name in HISTORICAL:
        bound = a['bounds'][name]
        accepted = credits[name]
        require(not set(accepted).intersection(bound['represented']), 'migration boundary overlaps credited group')
        selected = [r for r in rows if metric_name(r) == name and r['status'] == 'candidate']
        # A reviewed manifest binds the entire prospective fact set. A changed
        # observation can remain in review without revoking an earlier decision.
        prospective = {sha(encode(r)): r for r in selected if r['group'] not in bound['represented']}
        approved = (set(prospective) == set(bound['covered']) and
                    set(prospective) <= decisions.keys() and bound['proof'] is not None)
        review[name] = sum(fp not in decisions or not approved for fp in prospective)
        base = dict(baseline['metrics'][name]['baseline'], policy=POLICY)
        if approved:
            for fp, r in sorted(prospective.items()):
                decision = decisions[fp]
                if decision['disposition'] == 'ELIGIBLE':
                    identity = group(r['source'], r['kind'], r['native'])
                    require(not any(previous['native'] == identity and key != r['group']
                                    for key, previous in accepted.items()), 'native identity changed credit group')
                    proof = dict(fact=fp, decision=decision['proof'], native=identity)
                    accepted.setdefault(r['group'], proof)
            groups = sorted(accepted)
            metrics[name] = metric(base['value'] + len(groups), 'BASELINE_DELTA', base['scope'],
                                   [bound, groups], baseline=base, delta=len(groups))
        elif old and old['metrics'][name]['mode'] == 'BASELINE_DELTA':
            metrics[name] = old['metrics'][name]
        else:
            metrics[name] = metric(base['value'], 'BASELINE_ONLY', base['scope'], base, baseline=base)

    projects, activities = catalog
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
    if same and state['authority'] == prior['authority']:
        def observed(s):
            return {rid:{k:(cell['head'], cell['facts']) for k, cell in inventory.items()}
                    for rid, inventory in s['scopes'].items()}
        if (observed(state) == observed(prior) and
                all(state[key] == prior[key] for key in ('local', 'credits', 'review'))):
            return files
    candidate = {STATE_PATH: sealed(state), SNAPSHOT: output}
    read_state(candidate)
    return candidate
