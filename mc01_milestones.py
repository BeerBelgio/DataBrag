"""R2 milestone contract, preparation only. No writer, authority or live entrypoint.

Do not change the R1 source registry or reinterpret historical snapshots.
A matching pin binds bytes, not native provenance. Native acquisition and the
future central B2 adapter are independent gates. This module cannot authorize
or dispatch a GitHub publication.
"""
from copy import deepcopy
from mc01_candidate import checked, digest, native_id, oid, pin, require, utc
from des_snapshot import metric

REGISTRY = {
    '1366402920': 'BeerBelgio/beerbelgio.github.io',
    '1383674086': 'BeerBelgio/index-html',
    '1427040556': 'BeerBelgio/b4-m4l',
    '1432354652': 'BeerBelgio/beerbelgio',
    '1456893713': 'BeerBelgio/email-signatures',
    '1471968926': 'BeerBelgio/DataBrag',
    '1472046653': 'BeerBelgio/DiGEST',
    '1478953693': 'BeerBelgio/Digital-EcoSystem',
}
EXCLUDED = {'1420481523': 'HISTORICAL_PRIVATE', '1494780982': 'PILOT_NO_CREDIT'}
INDEX = '1383674086'
DES = '1478953693'
INVENTORY = 'mc01-milestone-inventory/1'
BOUNDARY = 'mc01-milestone-boundary/1'
STATE = 'mc01-milestone-preparation/1'
SCOPE = 'PREPARATION_ONLY_NO_CREDIT'
BASIS = 'releases-milestones'


def identity(repo, release):
    require(repo in REGISTRY and native_id(release), 'explicit milestone identity')
    return pin([repo, 'milestone', release])


def tag_identity(repo, tag):
    require(repo in REGISTRY and type(tag) is str and 0 < len(tag) <= 1024
            and all(ord(x) >= 32 and ord(x) != 127 for x in tag), 'tag identity')
    return pin([repo, 'tag', tag])


def source_checked(repo, source):
    require(repo in REGISTRY and set(source) == {'locator','head','releases','tags'}
            and source['locator'] == REGISTRY[repo] and oid(source['head']), 'source identity')
    tags = source['tags']; rows = source['releases']
    require(type(tags) is dict and type(rows) is list, 'inventory shape')
    for tag, ref in tags.items():
        tag_identity(repo, tag)
        require(set(ref) == {'type','sha','target'} and ref['type'] in ('commit','tag')
                and oid(ref['sha']) and oid(ref['target'])
                and (ref['type'] != 'commit' or ref['sha'] == ref['target']), 'tag object')
    ids, seen_tags = set(), set()
    for row in rows:
        require(set(row) == {'id','tag','draft','prerelease','published_at'}
                and native_id(row['id']) and type(row['draft']) is bool
                and type(row['prerelease']) is bool, 'native release shape')
        tag_identity(repo, row['tag'])
        require(row['id'] not in ids and row['tag'] not in seen_tags, 'duplicate release/tag')
        ids.add(row['id']); seen_tags.add(row['tag'])
        if row['published_at'] is not None: utc(row['published_at'])
        if not row['draft']:
            require(row['published_at'] is not None and row['tag'] in tags, 'published tag missing')
    require(rows == sorted(rows, key=lambda x: int(x['id'])), 'canonical release order')
    return source


def inventory_checked(doc):
    require(set(doc) == {'schema','sources'} and doc['schema'] == INVENTORY
            and set(doc['sources']) == set(REGISTRY), 'exact eight-source inventory')
    for repo, source in doc['sources'].items(): source_checked(repo, source)
    return doc


def stable_inventory(first, second):
    inventory_checked(first); inventory_checked(second)
    require(first == second, 'inventory drift; do not seal')
    return deepcopy(first)


def counts(doc):
    inventory_checked(doc)
    result = {}
    for repo, source in doc['sources'].items():
        rows = [x for x in source['releases'] if not x['draft']]
        result[repo] = {'release': sum(not x['prerelease'] for x in rows),
                        'prerelease': sum(x['prerelease'] for x in rows),
                        'draft': sum(x['draft'] for x in source['releases']),
                        'tags': len(source['tags'])}
    return result


def reservation(doc):
    inventory_checked(doc)
    ids, tags = {}, {}
    for repo, source in doc['sources'].items():
        for row in source['releases']:
            key = identity(repo, row['id'])
            ids[key] = {'repository':repo, 'release':row['id'], 'initial':deepcopy(row),
                        'classification':'BOOTSTRAP_RESERVED_NO_CREDIT'}
            tags[tag_identity(repo,row['tag'])] = {'repository':repo,'tag':row['tag']}
        for tag in source['tags']:
            tags[tag_identity(repo,tag)] = {'repository':repo,'tag':tag}
    return {'ids':ids,'tags':tags}


def boundary_proposal(first, second, observed_at, legacy_metric, *, visibility):
    """Never a productive approval. Caller must independently verify provenance.
    Connector reads are useful but cannot prove visibility of drafts.
    The owner-authenticated M5 scan supplies a stronger separate evidence class.
    """
    doc = stable_inventory(first, second); utc(observed_at)
    require(visibility in ('CONNECTOR_VISIBLE','OWNER_READBACK','SYNTHETIC_FIXTURE'), 'evidence class')
    require(legacy_metric['baseline']['value'] == 19 and legacy_metric['mode'] == 'BASELINE_ONLY'
            and legacy_metric['value'] == 19 and legacy_metric['delta'] is None, 'historical zero required')
    for source in doc['sources'].values():
        require(all(r['published_at'] is None or utc(r['published_at']) <= utc(observed_at)
                    for r in source['releases']), 'future release')
    c = counts(doc); total = sum(v['release'] + v['prerelease'] for v in c.values())
    base = {'id':'mc01-milestones-v2-'+pin(doc)[:16], 'value':total, 'cutoff':observed_at,
            'scope':BASIS,'policy':legacy_metric['baseline']['policy']}
    return {'schema':BOUNDARY,'scope':SCOPE,'visibility':visibility,'inventory':doc,
            'inventory_pin':pin(doc),'historical_metric':deepcopy(legacy_metric),
            'baseline':base,'reservations':reservation(doc),'counts':c,
            'adopted':[], 'authority':None,'enrollment':None,'history_complete':False}


def boundary_checked(b, bp):
    checked(b,bp)
    require(b == boundary_proposal(b['inventory'],b['inventory'],b['baseline']['cutoff'],
                b['historical_metric'],visibility=b['visibility']), 'boundary drift or authorization')
    return b


def initial_state(b,bp):
    boundary_checked(b,bp)
    return {'schema':STATE,'scope':SCOPE,'boundary':deepcopy(b),'boundary_pin':bp,
            'reserved':deepcopy(b['reservations']),'origins':{}}


def state_checked(s):
    require(set(s)=={'schema','scope','boundary','boundary_pin','reserved','origins'}
            and s['schema']==STATE and s['scope']==SCOPE,'preparation state')
    b=boundary_checked(s['boundary'],s['boundary_pin']); base=b['reservations']; res=s['reserved']
    require(set(res)=={'ids','tags'} and all(res[k].get(x)==v for k in base for x,v in base[k].items()),'bootstrap reservation lost')
    for k,row in res['ids'].items():
        require(k==identity(row['repository'],row['release']) and row['initial']['id']==row['release']
                and row['classification'] in ('BOOTSTRAP_RESERVED_NO_CREDIT','ALTERNATIVE_NO_CREDIT','ISOLATED_CREDIT'), 'identity reservation')
        require(tag_identity(row['repository'],row['initial']['tag']) in res['tags'],'reserved tag missing')
    for k,row in res['tags'].items():
        require(k==tag_identity(row['repository'],row['tag']),'tag reservation key')
    require(set(s['origins'])=={k for k,v in res['ids'].items() if v['classification']=='ISOLATED_CREDIT'},'origin inventory')
    for k,o in s['origins'].items():
        require(o['repository']==res['ids'][k]['repository'] and o['release']==res['ids'][k]['release']
                and o['tag']==res['ids'][k]['initial']['tag'] and o['prerelease']==res['ids'][k]['initial']['prerelease'], 'origin drift')
        fixture_checked(o,s['boundary_pin'])
    return s


def observe_alternative(s,repo,row):
    """Monotonic reservation. Deletion never removes a credited or seen identity.
    An alternative is never a route to credit, even after re-publication.
    """
    state_checked(s); out=deepcopy(s); require(set(row)=={'id','tag','draft','prerelease','published_at'}
        and type(row['draft']) is bool and type(row['prerelease']) is bool,'observation shape')
    if row['published_at'] is not None: utc(row['published_at'])
    if not row['draft']: require(row['published_at'] is not None,'publication time')
    key=identity(repo,row['id']); tk=tag_identity(repo,row['tag'])
    if key not in out['reserved']['ids']:
        out['reserved']['ids'][key]={'repository':repo,'release':row['id'],'initial':deepcopy(row),
                                    'classification':'ALTERNATIVE_NO_CREDIT'}
    out['reserved']['tags'].setdefault(tk,{'repository':repo,'tag':row['tag']})
    return state_checked(out)


def fixture_checked(o,bp):
    """Deliberately NOT a native receipt verifier. Only qualification fixtures
    can enter this seam. Real R2 integration must validate the R1 B2 durable
    intent, attempt, original native receipt and independent control at CAS.
    """
    require(set(o)=={'schema','scope','boundary','repository','release','tag','target',
                    'prerelease','published_at','journal_pin','receipt_pin'}
            and o['schema']=='mc01-milestone-fixture-origin/1' and o['scope']=='ISOLATED_FIXTURE_ONLY'
            and o['boundary']==bp and oid(o['target']) and type(o['prerelease']) is bool
            and digest(o['journal_pin']) and digest(o['receipt_pin']), 'fixture only; native proof not admitted')
    identity(o['repository'],o['release']);tag_identity(o['repository'],o['tag']);utc(o['published_at'])
    return o


def fixture_adopt(s,o,op,armed,*,fresh):
    """Pure isolated projection, no storage mutation. Not a publisher API."""
    state_checked(s);checked(o,op);fixture_checked(o,s['boundary_pin'])
    require(fresh() is True and type(armed) is list and armed==[o['repository']] and o['repository'] in REGISTRY, 'one armed source/control drift')
    repo=o['repository'];key=identity(repo,o['release']);tk=tag_identity(repo,o['tag'])
    if key in s['origins']:
        require(s['origins'][key]==o,'immutable origin drift')
        return deepcopy(s),'REPLAY'
    require(key not in s['reserved']['ids'] and tk not in s['reserved']['tags'], 'identity or tag reserved')
    require(utc(o['published_at'])>utc(s['boundary']['baseline']['cutoff']), 'retroactive publication')
    out=deepcopy(s);out['origins'][key]=deepcopy(o)
    row={'id':o['release'],'tag':o['tag'],'draft':False,'prerelease':o['prerelease'],'published_at':o['published_at']}
    out['reserved']['ids'][key]={'repository':repo,'release':o['release'],'initial':row,'classification':'ISOLATED_CREDIT'}
    out['reserved']['tags'][tk]={'repository':repo,'tag':o['tag']}
    require(fresh() is True,'control changed before projection')
    return state_checked(out),'ISOLATED_PLUS_ONE'


def project_metric(s):
    state_checked(s);b=s['boundary']['baseline'];delta=len(s['origins'])
    return metric(b['value']+delta,'BASELINE_DELTA',BASIS,
                  {'boundary':s['boundary_pin'],'origins':s['origins']},baseline=deepcopy(b),delta=delta)


def coverage_proposal(b,bp):
    boundary_checked(b,bp)
    return {'schema':'mc01-milestone-coverage-proposal/1','scope':SCOPE,'boundary':bp,
            'sources':{r:{'locator':name,'inventory':'OBSERVED','producer':'NOT_INSTALLED',
                         'enrollment':None,'publisher_grant':None,'native_workflow':None}
                       for r,name in REGISTRY.items()},'armed':[], 'first_candidates':[INDEX,DES],
            'future_source_policy':'EXPLICIT_VERSIONED_OWNER_APPROVAL_ONLY'}
