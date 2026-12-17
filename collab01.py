"""COLLAB-01 isolated qualitative preview; no production entrypoint or writer.

The separate authority is intentionally ISOLATED_NO_CREDIT only.
Neither a timestamp nor a provenance record grants numeric credit.
"""
from copy import deepcopy
from adapters import Adapter
from des_snapshot import metric
from memory import instant, require
from operational_snapshot import parse
from recovery_operational import store_provenance, oid, number_id
from mc01_prod_milestone import validate_snapshot
from recovery_workflow import OWNER, provenance_record, qualitative_projects, reaches
from snapshot_provider import encode, fields, sha

SOURCES = {
    '1366402920': {'locator': 'BeerBelgio/beerbelgio.github.io', 'project': 'hub-sonodgtl'},
    '1383674086': {'locator': 'BeerBelgio/index-html', 'project': 'index-html'},
    '1427040556': {'locator': 'BeerBelgio/b4-m4l', 'project': 'b4-m4l'},
}
PROJECTION_SOURCES = dict(SOURCES, **{'1478953693': {'project': 'digital-ecosystem'}})
SCHEMA = 'des-collab01-isolated/1'


def authority(raw, trusted_pin, at):
    g = parse(raw, trusted_pin, limit=16384)
    fields(g, 'schema scope owner valid_from expires prospective_since sources historical')
    require(g['schema'] == SCHEMA and g['scope'] == 'ISOLATED_NO_CREDIT' and g['owner'] == OWNER,
            'isolated authority only')
    require(instant(g['valid_from']) <= instant(at) < instant(g['expires']) and
            instant(g['valid_from']) <= instant(g['prospective_since']) <= instant(at), 'authority window')
    require(type(g['sources']) is list and g['sources'] == sorted(set(g['sources'])) and
            g['sources'] and set(g['sources']) <= set(SOURCES), 'qualitative scope')
    require(type(g['historical']) is list and len(g['historical']) <= 64, 'historical bound')
    seen = set()
    for x in g['historical']:
        fields(x, 'repository pr number head merge fork merged_at')
        require(x['repository'] in g['sources'] and type(x['number']) is int and x['number'] > 0,
                'historical source')
        number_id(x['pr']); number_id(x['fork']); oid(x['head']); oid(x['merge'])
        require(x['fork'] != x['repository'] and instant(x['merged_at']) < instant(g['prospective_since']),
                'historical boundary')
        key = (x['repository'], x['pr'])
        require(key not in seen, 'duplicate historical identity'); seen.add(key)
    return g


def facts(pr):
    # Exclude mutable prose, accounts' names and other unused data.
    return dict(id=pr.get('id'), number=pr.get('number'), state=pr.get('state'),
                draft=pr.get('draft'), merged=pr.get('merged'), merged_at=pr.get('merged_at'),
                merge_commit_sha=pr.get('merge_commit_sha'),
                base=pr.get('base', {}).get('ref'),
                repository=(pr.get('base', {}).get('repo') or {}).get('id'),
                fork=(pr.get('head', {}).get('repo') or {}).get('id'),
                head=pr.get('head', {}).get('sha'),
                author=(pr.get('user') or {}).get('id'),
                author_type=(pr.get('user') or {}).get('type'),
                merger=(pr.get('merged_by') or {}).get('id'))


def external(f):
    return (f['state'] == 'closed' and f['draft'] is False and f['merged'] is True and
            f['base'] == 'main' and f['merger'] == OWNER and
            type(f['author']) is int and f['author'] > 0 and f['author'] != OWNER and
            f['author_type'] == 'User' and type(f['fork']) is int and f['fork'] > 0 and
            type(f['repository']) is int and f['fork'] != f['repository'])


def inspect(adapter, number, main, at, historical=None, listed=None, since=None, *, evidence=False):
    path = adapter.base + '/pulls/' + str(number)
    pr = adapter.get(path).body
    f = facts(pr)
    require(f == facts(adapter.get(path).body), 'PR detail drift')
    require(f['number'] == number and str(f['repository']) == adapter.repo, 'PR identity')
    if listed is not None:
        require(all(f[k] == listed[k] for k in ('id', 'number', 'head', 'merge_commit_sha', 'merged_at', 'repository', 'fork', 'author', 'base')),
                'list/detail drift')
    if historical is not None:
        require(f['id'] == int(historical['pr']) and f['head'] == historical['head'] and
                f['merge_commit_sha'] == historical['merge'] and f['merged_at'] == historical['merged_at'] and
                str(f['fork']) == historical['fork'], 'historical evidence drift')
        require(external(f), 'historical collaboration not qualified')
    elif not external(f):
        return None
    if since is not None:
        require(instant(since) <= instant(f['merged_at']), 'prospective boundary')
    require(instant(f['merged_at']) <= instant(at), 'future merge')
    number_id(str(f['id'])); oid(f['head']); oid(f['merge_commit_sha'])
    record = provenance_record(adapter.repo, pr, pr, f['merge_commit_sha'])
    require(record and record['execution'] == 'EXTERNAL' and record['accepted_by_owner'], 'provenance')
    require(reaches(adapter, f['merge_commit_sha'], main), 'merge not reachable')
    proof = dict(merged_at=f['merged_at'], fork=str(f['fork']))
    return (record, proof) if evidence else record


def scan(adapter, main, since, at, *, evidence=False):
    def recent():
        rows, _ = adapter.pages(adapter.base + '/pulls', state='all', sort='updated', direction='desc',
            stop=lambda rows: bool(rows and instant(rows[-1]['updated_at']) < instant(since)))
        return [facts(x) for x in rows if x.get('merged_at') and x.get('base', {}).get('ref') == 'main'
                and instant(since) <= instant(x['merged_at']) <= instant(at)]
    rows = adapter.stable(recent)
    result = []
    for row in rows:
        # Owner-delegated/same-repo activity and bots never light a flower.
        if row['author'] == OWNER or row['author_type'] != 'User' or row['repository'] == row['fork']:
            continue
        record = inspect(adapter, row['number'], main, at, listed=row, since=since, evidence=evidence)
        if record is not None:
            result.append(record)
    return result


def preview(raw, pin, records, authority_raw, authority_pin, at, transport, heads):
    """Return a new local snapshot and provenance registry; no durable writes."""
    doc = validate_snapshot(raw, pin)
    g = authority(authority_raw, authority_pin, at)
    require(instant(doc['cutoff']) <= instant(at), 'snapshot from future')
    require(set(heads) == set(g['sources']), 'exact qualitative heads')
    require(all(x['project'] in {p['id'] for p in doc['projects']} for r, x in SOURCES.items()
                if r in g['sources']), 'missing project mapping')
    out = deepcopy(records)
    fields(out, 'decisions collaboration')
    for record, _, _ in collect_records(g, at, transport, heads):
        store_provenance(out, record)
    result = deepcopy(doc)
    result['projects'] = qualitative_projects(doc['projects'], out['collaboration'].values(), PROJECTION_SOURCES)
    if result['projects'] != doc['projects']:
        result['metrics']['PROJECTS'] = metric(len(result['projects']), 'FULL', 'des-catalog', result['projects'])
    require(all(result['metrics'][k]['value'] == v['value'] for k, v in doc['metrics'].items()) and
            all(result['metrics'][k] == v for k, v in doc['metrics'].items() if k != 'PROJECTS') and
            out['decisions'] == records['decisions'], 'numeric or decision drift')
    candidate = encode(result)
    validate_snapshot(candidate, sha(candidate))
    # Cutoff intentionally unchanged: this is NOT a publishable successor.
    return candidate, out

def collect_records(g, at, transport, heads, *, retained_historical=()):
    """Read only, shared by isolated preview and independently authorized Intake."""
    require(set(heads) == set(g['sources']), 'exact qualitative heads')
    out = []
    for rid in g['sources']:
        a = Adapter(transport, rid, SOURCES[rid]['locator'], max_pages=20)
        payload = a.guard()['payload']
        require(payload['private'] is False and payload['default_branch'] == 'main' and
                payload['full_name'].lower() == SOURCES[rid]['locator'].lower(), 'source guard')
        main = heads[rid]; oid(main)
        require(a.head() == main, 'source head drift')
        for x in g['historical']:
            if x['repository'] == rid and (rid,x['pr']) not in retained_historical:
                record, proof = inspect(a, x['number'], main, at, historical=x, evidence=True)
                out.append((record, proof, 'HISTORICAL'))
        for record, proof in scan(a, main, g['prospective_since'], at, evidence=True):
            out.append((record, proof, 'PROSPECTIVE'))
        require(a.head() == main, 'source head drift')
    return out
