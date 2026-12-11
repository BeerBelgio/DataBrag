import unittest
from types import SimpleNamespace
from mc01_candidate import Graph, pin, group, Blocked, project, BASE
from mc01_prospective import (append_transition, transition_from_checkpoint, freeze_transition,
    commit_boundary, release_boundary, release_coverage, require_marker_descendants)
R='1383674086';A='a'*40;B='b'*40;C='c'*40;D='d'*40;AT='2026-12-11T12:00:00Z';START='2026-12-11T11:00:00Z'
class Peer:
    repo=R;name='BeerBelgio/index-html';base='/repos/'+name
    def __init__(self,head=B,rows=()):self.tip=head;self.rows=list(rows)
    def guard(self):return dict(id=R,payload=dict(full_name=self.name,private=False,archived=False,default_branch='main'))
    def head(self):return self.tip
    def pages(self,*a,**k):return self.rows,None
    def stable(self,read):return read()

def graph(rows,tip=B,known=(A,)):
    d=dict(repository=R,start=A,tip=tip,rows=rows,known=list(known));return Graph(d,pin(d))
def row(sha,proof=None):return dict(repository=R,kind='commit',group=group(R,'commit',sha),native=sha,proof=proof or pin(sha),status='candidate')
class Boundary(unittest.TestCase):
    def test_archive_cumulative(self):
        x=append_transition({},[row(B)]);y=append_transition(x,[row(C),row(B,pin('changed'))]);self.assertEqual(len(y),3);self.assertEqual(y[pin(row(B))],x[pin(row(B))]);self.assertEqual(append_transition(y,[row(B)]),y)
    def test_marker_disjunction(self):self.assertTrue(require_marker_descendants(graph({B:[A]})))
    def test_pre_marker_sidebranch(self):
        g=graph({B:[D],C:[A,B]},C,(A,D))
        with self.assertRaises(Blocked):require_marker_descendants(g)
    def test_commit_boundary_partition(self):
        h=dict(repository=R,kind='commit',represented=[A],review=[C],archive_scope_proof=pin('independent fixture'));t=append_transition({},[row(A),row(C),row(B)])
        s=commit_boundary(Peer(),B,h,t,historical_pin=pin(h),transition_pin=pin(t));self.assertEqual(s['transition'],[group(R,'commit',B)])
        with self.assertRaises(Blocked):commit_boundary(Peer(),B,h,t,historical_pin='0'*64,transition_pin=pin(t))
    def test_retired_preserved(self):
        r=row(B);f=dict(source=r.pop('repository'),**r);core={'scopes':{R:{'commit':{'facts':[],'retired':[{'observation':f,'reason':'ABSENT'}]}}}}
        self.assertEqual(len(transition_from_checkpoint(core)),1)
    def test_release_boundary_and_positive_zero(self):
        h=dict(repository=R,represented=[group(R,'release','old')],review=[],other_groups=[group(R,'release','deleted')],native_ids=['1'],archive_scope_proof=pin('fixture history'))
        boot=dict(repository=R,head=A,tags=['old','reserved'],releases=[dict(id='1',tag='old')],observation_proof=pin('fixture bootstrap'))
        t={};s,denied=release_boundary(R,A,h,pin(h),boot,pin(boot),t,pin(t));self.assertIn(group(R,'release','deleted'),s['transition']);self.assertIn(group(R,'release','reserved'),s['transition']);self.assertEqual(denied,['1'])
        bp=pin(s);a=dict(repository=R,boundary=bp,head=B,start=START,at=AT,continuity_proof=pin('independently approved fixture'),events=[])
        cov=release_coverage(Peer(),graph({B:[A]}),s,bp,boot,pin(boot),denied,a,pin(a),{},AT);self.assertTrue(cov['complete']);self.assertEqual(cov['rows'],[])
        for change in (dict(continuity_proof=None),dict(head=C)):
            bad=dict(a,**change)
            with self.assertRaises(Blocked):release_coverage(Peer(),graph({B:[A]}),s,bp,boot,pin(boot),denied,bad,pin(bad),{},AT)
    def test_release_deleted_or_unobserved_holds(self):
        s=dict(repository=R,kind='release',start=A,represented=[],review=[],transition=[]);bp=pin(s);boot=dict(repository=R,head=A,tags=[],releases=[])
        a=dict(repository=R,boundary=bp,head=B,start=START,at=AT,continuity_proof=pin('fixture'),events=[dict(id='2',tag='new',target=B,at=AT)])
        with self.assertRaises(Blocked):release_coverage(Peer(),graph({B:[A]}),s,bp,boot,pin(boot),[],a,pin(a),{},AT)
        a['events']=[];live=[dict(id=2,draft=False,prerelease=False,published_at=AT,tag_name='new')]
        with self.assertRaises(Blocked):release_coverage(Peer(rows=live),graph({B:[A]}),s,bp,boot,pin(boot),[],a,pin(a),{},AT)
    def test_release_reused_tag_holds(self):
        s=dict(repository=R,kind='release',start=A,represented=[],review=[],transition=[group(R,'release','old')]);bp=pin(s);boot=dict(repository=R,head=A,tags=[],releases=[])
        event=dict(id='2',tag='old',target=B,at=AT);a=dict(repository=R,boundary=bp,head=B,start=START,at=AT,continuity_proof=pin('fixture'),events=[event]);live=[dict(id=2,draft=False,prerelease=False,published_at=AT,tag_name='old')]
        q=dict(native='2',identity='old',group=group(R,'release','old'),verdict='ELIGIBLE',fingerprint=pin([R,'2','old',B,AT]))
        with self.assertRaises(Blocked):release_coverage(Peer(rows=live),graph({B:[A]}),s,bp,boot,pin(boot),[],a,pin(a),{'2':q},AT)

class ArchiveSeal(unittest.TestCase):
    def test_freeze_is_exact_and_complete(self):
        from mc01_candidate import SOURCES
        t=append_transition({},[row(B)]);scopes=[dict(repository=r,kind='commit',start=A,represented=[],review=[],transition=[group(R,'commit',B)] if r==R else [],proof=pin(r)) for r in SOURCES]
        b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',scopes=scopes)
        s=freeze_transition({},t,b,pin(b));self.assertEqual(s['archive'],t)
        b['scopes'][list(SOURCES).index(R)]['transition']=[]
        with self.assertRaises(Blocked):freeze_transition({},t,b,pin(b))
    def test_transition_until_boundary_independent_per_lane(self):
        from mc01_i4_state import advance_archive,SCHEMA
        from mc01_candidate import SOURCES
        def core(sha):
            r=row(sha);f=dict(source=r.pop('repository'),**r)
            return {'scopes':{x:{'commit':{'head':sha,'facts':[f] if x==R else []}} for x in SOURCES}}
        p=dict(schema=SCHEMA,lanes={n:dict(archive={},sealed=None) for n in ('COMMITS','RELEASES','BUILDS')})
        old=core(A);new=core(B);p=advance_archive(p,old,new,{},dict(boundaries={}),AT)
        self.assertEqual(len(p['lanes']['COMMITS']['archive']),2)
        s=[dict(repository=r,kind='commit',start=B,represented=[],review=[],transition=[group(R,'commit',x) for x in (A,B)] if r==R else [],proof=pin(r)) for r in SOURCES]
        b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',scopes=s);a=dict(boundaries={'COMMITS':pin(b)})
        p2=advance_archive(p,new,core(C),{'COMMITS':(b,pin(b))},a,AT)
        self.assertEqual(p2['lanes']['COMMITS']['archive'],p['lanes']['COMMITS']['archive']);self.assertIsNotNone(p2['lanes']['COMMITS']['sealed']);self.assertIsNone(p2['lanes']['RELEASES']['sealed'])
    def test_candidate_grant_pins_legacy(self):
        from mc01_i4_state import grant_checked
        core={k:pin(k) for k in ('authority','standing','cutover','merge_boundary')};a=dict(schema='mc01-prospective-authority-candidate/1',scope='ISOLATED_ONLY',start=START,expires='2026-12-12T00:00:00Z',legacy=core,boundaries={},authority_root=pin('root'),enrollments={})
        self.assertEqual(grant_checked(a,pin(a),core,AT),a)
        with self.assertRaises(Blocked):grant_checked(a,pin(a),dict(core,standing=pin('changed')),AT)
        with self.assertRaises(Blocked):grant_checked(a,pin(a),core,'2026-12-12T00:00:00Z')
