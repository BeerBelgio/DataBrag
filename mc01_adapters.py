"""Read-only acquisition seam for MC01-I2; no configured producer authority.

Uses the existing Recovery Adapter and GitHubProofs instances supplied by the
isolated harness. Pins are derived only after independent acquisition, never
from a notice. Cross-repo AG03/AG04 replacement is not yet enrolled.
"""
import hashlib
import json
import re
from mc01_candidate import (Blocked, DES, OWNER, SOURCES, Graph, checked, commit_row,
                            enrolled, group, oid, pin, qualify_pr, qualify_release,
                            qualify_personal, require)

LOCATORS = {'1366402920':'BeerBelgio/beerbelgio.github.io',
            '1383674086':'BeerBelgio/index-html', '1427040556':'BeerBelgio/b4-m4l',
            DES:'BeerBelgio/Digital-EcoSystem'}


def guard(adapter):
    require(adapter.repo in LOCATORS and adapter.name == LOCATORS[adapter.repo], 'source locator')
    g = adapter.guard()
    p = g['payload']
    require(g['id'] == adapter.repo and p['full_name'] == adapter.name and
            p['private'] is False and p['archived'] is False and p['default_branch'] == 'main', 'source guard')
    return g


def reaches(adapter, ancestor, tip):
    require(oid(ancestor) and oid(tip), 'invalid ancestry anchor')
    if ancestor == tip:
        return True
    m = adapter.get(adapter.base + '/compare/' + ancestor + '...' + tip, per_page=1, page=1).body
    return (m.get('base_commit', {}).get('sha') == ancestor and
            m.get('merge_base_commit', {}).get('sha') == ancestor and
            m.get('status') == 'ahead' and m.get('behind_by') == 0)


def acquire_graph(adapter, start, *, expected_tip=None):
    """Full bounded compare, stable repository and head, explicit old parents.

    Compare pagination is provided by Recovery Adapter.pages (cap, unique
    identities, total, Link and metadata consistency). No date-only frontier.
    """
    before = guard(adapter)
    tip = adapter.head()
    require(oid(start) and oid(tip) and (expected_tip is None or expected_tip == tip), 'tip mismatch')
    rows = {}
    if start != tip:
        objects, m = adapter.pages(adapter.base + '/compare/' + start + '...' + tip,
                                  envelope='commits', key='sha')
        require(m['base_commit']['sha'] == m['merge_base_commit']['sha'] == start and
                m['status'] == 'ahead' and m['behind_by'] == 0 and
                m['ahead_by'] == m['total_commits'] == len(objects), 'incomplete compare')
        for c in objects:
            require(oid(c['sha']) and c['sha'] not in rows, 'duplicate graph identity')
            parents = [p['sha'] for p in c['parents']]
            # Independently retrieve immutable object; compare inventory is not
            # allowed to supply a different parent list or a truncated object.
            actual = adapter.get(adapter.base + '/commits/' + c['sha']).body
            require(actual['sha'] == c['sha'] and [p['sha'] for p in actual['parents']] == parents, 'Git object drift')
            rows[c['sha']] = parents
    known = {start} | {p for parents in rows.values() for p in parents if p not in rows}
    require(all(reaches(adapter, p, start) for p in known), 'unproved old parent')
    require(adapter.head() == tip and guard(adapter) == before, 'source moved during compare')
    doc = dict(repository=adapter.repo, start=start, tip=tip, known=sorted(known), rows=rows)
    return Graph(doc, pin(doc))


def branch_object(c, parents):
    v = c['commit']['verification']; a = c.get('author') or {}; b = c.get('committer') or {}
    signature = ('valid' if v.get('verified') is True and v.get('reason') == 'valid' else
                 'unsigned' if v.get('verified') is False and v.get('reason') == 'unsigned' and v.get('signature') is None else 'invalid')
    name = str((c['commit'].get('author') or {}).get('name', ''))
    message = c['commit'].get('message')
    require(isinstance(message, str), 'missing commit message')
    return dict(parents=parents, author=a.get('id'), committer=b.get('id'),
                bot=a.get('type')=='Bot' or b.get('type')=='Bot' or bool(re.search(r'\[bot\]', str(a.get('login',''))+' '+name, re.I)),
                mixed=(a.get('type')!='User' or b.get('type')!='User' or bool(re.search(r'^Co-authored-by\s*:',message,re.I|re.M))),
                signature=signature, disposition='MANDATE_COVERED')


def acquire_des_pr(adapter, graph, number, proofs, enrollment, enrollment_pin, at):
    """Consume the *existing* AG03/AG04 independent GitHubProofs.merge path.

    It checks original job/log, exact head, pinned policy/verifier/probe/CI,
    authenticated owner merge and trusted DES activation. This seam adds the
    individual commit inventory and graph comparison. Never use a receipt
    supplied by a notice. Cross-repo is intentionally fail-closed here.
    """
    require(adapter.repo == DES and type(number) is int and number > 0 and graph.doc['repository']==DES, 'cross-repo verifier not enrolled')
    before = guard(adapter)
    require(adapter.head() == graph.tip, 'graph no longer current')
    e = enrolled(enrollment, enrollment_pin, DES, 'commit', at)
    pr = adapter.get(adapter.base + '/pulls/' + str(number)).body
    qualified = proofs.merge(adapter, pr, graph.tip)
    require(isinstance(qualified, dict) and set(qualified)=={'merge','receipt'}, 'original AG03 unavailable')
    m = qualified['merge']; receipt = json.loads(qualified['receipt'])
    require(m['number']==number and m['repository']==DES and m['pr']==pr['id'] and
            receipt['policy_sha256']==e['policy'] and receipt['verifier_sha256']==e['verifier'], 'enrollment receipt binding')
    raw = proofs.read_blob(m['head'], 'SYSTEM/ATTRIBUTION/mandates/pr-'+str(number)+'.json')
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==receipt['manifest_sha256'], 'manifest bytes drift')
    declaration=json.loads(raw)
    require(declaration['executor_role']==m['execution'] and declaration['repository_id']==int(DES) and
            declaration['pull_request']==number, 'manifest scope')
    ids=graph.introduced(m['base'],m['head'],m['merge'])
    rows,_=adapter.pages(adapter.base+'/pulls/'+str(number)+'/commits',key='sha')
    require(len(rows)==pr['commits']==len(ids) and {c['sha'] for c in rows}==ids and rows[-1]['sha']==m['head'], 'incomplete PR inventory')
    # Conservative initial lane: a single unambiguous chain from exact base.
    cursor=m['head']; chain=set()
    while cursor!=m['base']:
        require(cursor in ids and cursor not in chain and len(graph.rows[cursor])==1, 'transferred or ambiguous branch')
        chain.add(cursor);cursor=graph.rows[cursor][0]
    require(chain==ids, 'heterogeneous branch')
    commits={}
    for c in rows:
        sha=c['sha'];actual=adapter.get(adapter.base+'/commits/'+sha).body
        parents=graph.rows[sha]
        require(actual['sha']==sha and [x['sha'] for x in actual['parents']]==parents and
                [x['sha'] for x in c['parents']]==parents and branch_object(c,parents)==branch_object(actual,parents), 'PR object mismatch')
        commits[sha]=branch_object(actual,parents)
    p=dict(repository=DES, graph=pin(graph.doc), policy=e['policy'],verifier=e['verifier'],authority=e['authority'],boundary=e['boundary'],
           actor=m['actor'],author=pr['user']['id'],base_repository=str(pr['base']['repo']['id']),head_repository=str(pr['head']['repo']['id']),
           merge_verified=True,receipt_attempt=receipt['run_attempt'],receipt_head=receipt['head'],receipt_base=receipt['base'],
           receipt=hashlib.sha256(qualified['receipt'].encode('ascii')).hexdigest(),manifest=receipt['manifest_sha256'],
           pr=str(m['pr']),mandate=declaration['mandate_ref'],receipt_at=m['probe']['completed_at'],merged_at=m['at'],
           role=declaration['executor_role'],executors=declaration['executors'],collaboration=declaration['collaboration'],
           base=m['base'],head=m['head'],merge=m['merge'],inventory=pin(sorted(ids)),commits=commits)
    require(adapter.head()==graph.tip and guard(adapter)==before,'source moved during PR qualification')
    qualified=qualify_pr(graph,p,pin(p),e,enrollment_pin)
    return qualified, dict(kind='pr',proof={k:v for k,v in p.items() if k!='graph'},enrollment=e,at=at)


def acquire_release(adapter, graph, native, proofs, enrollment, enrollment_pin, at):
    """Original release receipt, actor, tag and target via existing Recovery.

    Always re-run publication verification against current tag; do not treat
    an archived receipt or mutable release list as current tag proof.
    """
    before=guard(adapter); r=adapter.repo
    require(graph.doc['repository']==r and adapter.head()==graph.tip and isinstance(native,str) and native.isdecimal(), 'release scope')
    e=enrolled(enrollment,enrollment_pin,r,'release',at)
    # The approved source verifier hash must bind the actual reusable workflow
    # bytes selected by GitHubProofs, not a caller-provided digest.
    raw=proofs.read_blob(proofs.pin,'.github/workflows/recovery-source.yml') if proofs.pin else None
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest()==e['verifier'],'release verifier pin')
    row=adapter.get(adapter.base+'/releases/'+native).body
    require(str(row['id'])==native,'release native mismatch')
    a=proofs.publication(adapter,row,graph.tip)
    require(isinstance(a,dict) and a['repository']==r and str(a['release'])==native, 'original publication unavailable')
    source=a['source'];receipt=json.loads(source['receipt'])
    require(receipt==dict(repository=r,actor=OWNER,release=row['id'],tag=row['tag_name'],target=a['target'],at=row['published_at'],run=source['run']), 'release receipt mismatch')
    p=dict(repository=r,release=native,tag=a['tag'],target=a['target'],at=a['at'],actor=a['actor'],attempt=source['github']['attempt'],
           receipt=pin([source['run'],source['job'],source['receipt'],source['reusable_sha']]),verifier=e['verifier'],authority=e['authority'],boundary=e['boundary'])
    observed=dict(repository=r,id=native,tag=row['tag_name'],target=a['target'],draft=row['draft'],prerelease=row['prerelease'],reachable=True,published_at=row['published_at'])
    require(adapter.head()==graph.tip and guard(adapter)==before,'source moved during release qualification')
    return qualify_release(observed,p,pin(p),e,enrollment_pin,at),dict(kind='release',proof=p,enrollment=e,at=at)


def commit_coverage(graph, scope, boundary_pin, qualified, exclusions, at):
    """Exhaustive graph-derived domain. No arbitrary complete flag accepted.

    Exclusions must be independently qualified (not inferred from absence).
    Unclassified objects block the lane; a source with no new objects can
    assert zero only after acquire_graph actually proved start == tip.
    """
    r=graph.doc['repository']
    require(scope['repository']==r and scope['kind']=='commit' and scope['start']==graph.start,'commit boundary scope')
    require(not set(qualified)&set(exclusions) and set(qualified)|set(exclusions)==set(graph.rows),'unresolved graph object')
    out=[commit_row(q,graph) for q in qualified.values()]
    for sha,proof in exclusions.items():
        require(isinstance(proof,str) and re.fullmatch('[a-f0-9]{64}',proof),'exclusion proof')
        out.append(dict(group=group(r,'commit',sha),identity=sha,native=sha,fingerprint=pin([sha,graph.rows[sha]]),proof=proof,verdict='EXCLUDED'))
    require({x['identity'] for x in out}==set(graph.rows),'coverage identity mismatch')
    return dict(repository=r,kind='commit',boundary=boundary_pin,start=graph.start,head=graph.tip,complete=True,at=at,
                rows=sorted(out,key=lambda x:x['group']),inventory=pin(sorted(x['group'] for x in out)))


def acquire_personal(adapter, graph, sha, enrollment, enrollment_pin, standing, standing_pin, lookup, at):
    """Direct OWNER only, using the existing SSH/GPG verifier and grant.

    This is distinct from owner authentication of delegated PRs. The standing
    pin is an independent configuration input, not a signature lookup result.
    """
    from recovery_standing import classify_commit
    from mc01_candidate import utc
    before=guard(adapter);r=adapter.repo;e=enrolled(enrollment,enrollment_pin,r,'commit',at)
    s=checked(standing,standing_pin)
    require(s['schema']=='DES-STANDING/1' and s['migration']==e['authority'] and s['owner']==OWNER and
            'commit' in s['sources'].get(r,()) and s['keys'] and utc(s['valid_from'])<=utc(at)<utc(s['expires']), 'personal standing binding')
    require(graph.doc['repository']==r and adapter.head()==graph.tip and sha in graph.first and len(graph.rows[sha])==1,'personal lineage')
    row=adapter.get(adapter.base+'/commits/'+sha).body
    require(row['sha']==sha and [x['sha'] for x in row['parents']]==graph.rows[sha],'personal object drift')
    verdict,proof=classify_commit(row,source=r,on_first_parent=True,doc=s,lookup=lookup)
    require(verdict=='ELIGIBLE','personal signature not qualified')
    p=dict(repository=r,sha=sha,verdict=verdict,rule='owner-signed-commit',proof=proof,authority=e['authority'],boundary=e['boundary'])
    require(adapter.head()==graph.tip and guard(adapter)==before,'source moved during personal qualification')
    return qualify_personal(r,sha,p,pin(p),e,enrollment_pin,at),dict(kind='personal',proof=p,enrollment=e,at=at,parent=graph.rows[sha][0])
