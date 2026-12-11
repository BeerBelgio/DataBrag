import copy
import unittest
from mc01_candidate import *

R = '1383674086'
T0, T1, T2 = '2026-12-11T00:00:00Z', '2026-12-12T00:00:00Z', '2027-01-01T00:00:00Z'
A, B, C, M, X = (c * 40 for c in 'abcde')
H = 'f' * 64

def grant(r=R):
    return dict(schema='MC01-ATTRIBUTION-CANDIDATE/1', repository=r, operations=['commit','release','run'],
                policy=H, verifier=H, boundary=H, authority=H, start=T0, expires=T2)

def graph():
    g = dict(repository=R, start=A, tip=M, known=[A], rows={B:[A], C:[B], M:[A,C]})
    return Graph(g,pin(g))

def pr(g):
    return dict(repository=R, graph=pin(g.doc), policy=H, verifier=H, authority=H, boundary=H,
                actor=OWNER, author=OWNER, base_repository=R, head_repository=R, merge_verified=True,
                receipt_attempt=1, receipt_head=C, receipt_base=A, receipt=H, manifest=H, pr='1',
                mandate='fixture', receipt_at=T0, merged_at=T1, role='OWNER_DELEGATED', executors=['Echo'],
                collaboration='NONE_DECLARED', base=A, head=C, merge=M, inventory=pin([B,C]),
                commits={k:dict(parents=g.rows[k], author=OWNER, committer=OWNER, bot=False, mixed=False,
                                signature='unsigned', disposition='MANDATE_COVERED') for k in [B,C]})

def prior_metric(name):
    return dict(value=BASE[name], mode='BASELINE_ONLY', quality='FROZEN', baseline=dict(value=BASE[name]), delta=None)

def boundary(name):
    return dict(schema='mc01-boundary-candidate/1', metric=name, scopes=[dict(repository=r,kind=k,
        represented=[], review=[], transition=[], proof=H, start=A) for r,k in sorted(SCOPES[name])])

def cover(b, rows=()):
    result = {}
    for s in b['scopes']:
        k=(s['repository'],s['kind']); rr = [x for scope,x in rows if scope==k]
        result[k]=dict(repository=k[0],kind=k[1],boundary=pin(b),start=A,complete=True,at=T1,
                       rows=rr,inventory=pin(sorted(x['group'] for x in rr)))
    return result

def evaluate(name,b,c,old=None,m=None):
    return project(name,b,pin(b),c,{k:pin(v) for k,v in c.items()},old or {},m or prior_metric(name),T1)

def row(sha=B, verdict='ELIGIBLE'):
    return ((R,'commit'),dict(group=group(R,'commit',sha),identity=sha,native=sha,
                             fingerprint=H,proof=H,verdict=verdict))

class CandidateTests(unittest.TestCase):
    def test_exact_pr_and_wrapper(self):
        g=graph();p=pr(g);e=grant();q=qualify_pr(g,p,pin(p),e,pin(e))
        self.assertEqual(set(q),{B,C,M});self.assertEqual(q[B]['role'],'OWNER_DELEGATED');self.assertEqual(q[M]['role'],'OWNER')
    def test_manifest_and_regeneration_not_filtered(self):
        g=graph();p=pr(g);e=grant();p['commits'][B]['description']='manifest';p['commits'][C]['description']='regeneration'
        self.assertEqual(len(qualify_pr(g,p,pin(p),e,pin(e))),3)
    def test_mixed_graph_held(self):
        g=graph();p=pr(g);e=grant();p['commits'][B]['mixed']=True
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_bot_held(self):
        g=graph();p=pr(g);e=grant();p['commits'][B]['bot']=True
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_incomplete_pr(self):
        g=graph();p=pr(g);e=grant();del p['commits'][B]
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_wrong_receipt(self):
        g=graph();p=pr(g);e=grant();p['receipt_head']=B
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_wrong_pin(self):
        g=graph();p=pr(g);e=grant()
        with self.assertRaises(Blocked):qualify_pr(g,p,H,e,pin(e))
    def test_squash_review(self):
        g=graph();p=pr(g);e=grant();p['merge']=C
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_missing_graph_edge(self):
        g=copy.deepcopy(graph().doc);g['rows'][B]=[X]
        with self.assertRaises(Blocked):Graph(g,pin(g))
    def test_disconnected_graph(self):
        g=copy.deepcopy(graph().doc);g['rows'][X]=[A]
        with self.assertRaises(Blocked):Graph(g,pin(g))
    def test_expired_enrollment(self):
        g=graph();p=pr(g);e=grant();e['expires']=T1
        with self.assertRaises(Blocked):qualify_pr(g,p,pin(p),e,pin(e))
    def test_personal(self):
        e=grant();d=dict(repository=R,sha=B,verdict='ELIGIBLE',rule='owner-signed-commit',proof=H,authority=H,boundary=H)
        self.assertEqual(qualify_personal(R,B,d,pin(d),e,pin(e),T1)['role'],'OWNER')
    def test_release(self):
        e=grant();r=dict(repository=R,id='5',tag='v1',target=B,draft=False,prerelease=False,reachable=True,published_at=T0)
        p=dict(repository=R,release='5',tag='v1',target=B,at=T0,actor=OWNER,attempt=1,receipt=H,verifier=H,authority=H,boundary=H)
        self.assertEqual(qualify_release(r,p,pin(p),e,pin(e),T1)['group'],group(R,'release','v1'))
        for field,value in [('target',C),('draft',True),('prerelease',True)]:
            with self.assertRaises(Blocked):qualify_release(dict(r,**{field:value}),p,pin(p),e,pin(e),T1)
    def test_pages_without_commit_credit(self):
        e=grant();r=dict(repository=R,workflow=SOURCES[R],head_repository=R,branch='main',head=M,run='9',attempt=1,conclusion='success',status='completed')
        p=dict(repository=R,deployment='10',status='success',run='9',head=M,workflow=SOURCES[R],authority=H,boundary=H,verifier=H,at=T0,provenance=H)
        prov={M:dict(repository=R,sha=M,role='OWNER',proof=H)}
        self.assertEqual(qualify_pages(r,p,pin(p),prov,e,pin(e),T1)['group'],group(R,'run',M))
        with self.assertRaises(Blocked):qualify_pages(dict(r,attempt=2),p,pin(p),prov,e,pin(e),T1)
        with self.assertRaises(Blocked):qualify_pages(r,p,pin(p),{},e,pin(e),T1)
    def test_qualified_zero(self):
        b=boundary('COMMITS');q=evaluate('COMMITS',b,cover(b))
        self.assertEqual(q['status'],'QUALIFIED');self.assertEqual(q['metric']['delta'],0)
    def test_no_coverage_no_zero(self):
        b=boundary('COMMITS');c=cover(b);del c[(R,'commit')]
        self.assertEqual(evaluate('COMMITS',b,c)['status'],'HOLD')
    def test_credit_replay(self):
        b=boundary('COMMITS');c=cover(b,[row()]);q=evaluate('COMMITS',b,c)
        self.assertEqual(q['metric']['value'],1371);self.assertEqual(evaluate('COMMITS',b,c,q['credits'],q['metric']),q)
    def test_duplicate_group(self):
        b=boundary('COMMITS');c=cover(b,[row(),row()]);self.assertEqual(evaluate('COMMITS',b,c)['status'],'HOLD')
    def test_review_holds_all(self):
        b=boundary('COMMITS');c=cover(b,[row(),row(C,'REVIEW')]);self.assertEqual(evaluate('COMMITS',b,c)['status'],'HOLD')
    def test_explicit_exclusion(self):
        b=boundary('COMMITS');c=cover(b,[row(),row(C,'EXCLUDED')]);self.assertEqual(evaluate('COMMITS',b,c)['metric']['value'],1371)
    def test_old_overlap(self):
        b=boundary('COMMITS');s=next(x for x in b['scopes'] if x['repository']==R);s['review']=[group(R,'commit',B)]
        self.assertEqual(evaluate('COMMITS',b,cover(b,[row()]))['status'],'HOLD')
    def test_credited_disappearance(self):
        b=boundary('COMMITS');q=evaluate('COMMITS',b,cover(b,[row()]));z=evaluate('COMMITS',b,cover(b),q['credits'],q['metric'])
        self.assertEqual(z['status'],'HOLD');self.assertEqual(z['credits'],q['credits']);self.assertEqual(z['metric'],q['metric'])
    def test_builds_frozen(self):
        b=boundary('BUILDS');self.assertEqual(evaluate('BUILDS',b,cover(b))['status'],'HOLD')
    def test_isolation(self):
        b=boundary('COMMITS');snap={'metrics':{k:prior_metric(k) for k in BASE}|{'MERGES':{'value':127},'PROJECTS':{'value':10},'ACTIVITIES':{'value':8}}};credits={k:{} for k in BASE}|{'MERGES':{str(i):{'credit':i} for i in range(8)}}
        def fail():raise Blocked('release')
        out,cr=shadow_overlay(snap,credits,{'RELEASES':fail,'COMMITS':lambda:evaluate('COMMITS',b,cover(b,[row()]))})
        self.assertEqual(out['metrics']['MERGES'],snap['metrics']['MERGES']);self.assertEqual(cr['MERGES'],credits['MERGES']);self.assertEqual(out['metrics']['COMMITS']['value'],1371);self.assertEqual(snap['metrics']['COMMITS']['value'],1370)
    def test_boundary_drift(self):
        b=boundary('COMMITS');c=cover(b);s=next(iter(c.values()));s['start']=X
        self.assertEqual(evaluate('COMMITS',b,c)['status'],'HOLD')

    def test_pages_group_dedup(self):
        r=dict(repository=R,identity=M,native='9',group=group(R,'run',M),proof=H,fingerprint=H)
        q=dict(r,native='10');chosen=coalesce_pages([q,r],{})
        self.assertEqual(len(chosen),1);self.assertEqual(chosen[r['group']],r)
        self.assertEqual(coalesce_pages([q,r],{r['group']:q})[r['group']],q)
        with self.assertRaises(Blocked):coalesce_pages([r],{r['group']:q})
    def test_authority_migration_compatibility(self):
        a=dict(seed=H,frontier={R:A},merge_boundary={'start':A},bounds={'MERGES':{'proof':H}})
        b=copy.deepcopy(a);b['bounds']['COMMITS']={'proof':H}
        p=dict(authority=pin(a),cutover=H,merge_boundary=H,standing=H,credits={'MERGES':{'x':{'proof':H}},'COMMITS':{}})
        q=copy.deepcopy(p);q['authority']=pin(b)
        self.assertTrue(migration_guard(a,b,p,q,pin(a),pin(b)))
        q['credits']['MERGES'].clear()
        with self.assertRaises(Blocked):migration_guard(a,b,p,q,pin(a),pin(b))

if __name__=='__main__':unittest.main()
