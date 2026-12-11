import copy
import unittest
from mc01_candidate import *
from test_mc01_candidate import R,T0,T1,T2,A,B,C,M,X,H,grant,graph,pr,boundary,cover,evaluate

D, N, Z = (x*40 for x in '789')
T3='2027-01-02T00:00:00Z'
T4='2027-02-01T00:00:00Z'

def next_graph(g):
    d=copy.deepcopy(g.doc); d['tip']=N; d['rows'].update({D:[M],N:[M,D]})
    return Graph(d,pin(d))

def next_pr(g):
    p=pr(g);p.update(base=M,head=D,merge=N,receipt_base=M,receipt_head=D,pr='2',inventory=pin([D]),manifest='a'*64,receipt='b'*64)
    p['commits']={D:dict(parents=[M],author=OWNER,committer=OWNER,bot=False,mixed=False,signature='unsigned',disposition='MANDATE_COVERED')}
    return p

def qualification(g,p,e): return qualify_pr(g,p,pin(p),e,pin(e))
def rows(q,g): return [((R,'commit'),commit_row(v,g)) for v in q.values()]
def archive(kind,p,e,at=T1): return dict(kind=kind,proof=p,enrollment=e,at=at)
def renewal(e): return dict(e,start=T2,expires=T4,authority='a'*64,boundary='b'*64,verifier='c'*64)

class StableOriginTests(unittest.TestCase):
    def test_two_successive_prs_and_noop(self):
        g=graph();p=pr(g);e=grant();q1=qualification(g,p,e);b=boundary('COMMITS')
        a=evaluate('COMMITS',b,cover(b,rows(q1,g)))
        self.assertEqual(a['metric']['value'],1373)
        g2=next_graph(g);p2=dict(p,graph=pin(g2.doc));q1_again=qualification(g2,p2,e)
        self.assertEqual(encode(q1_again),encode(q1))
        q2=qualification(g2,next_pr(g2),e);self.assertEqual(set(q2),{D,N})
        c=cover(b,rows(q1_again|q2,g2));z=evaluate('COMMITS',b,c,a['credits'],a['metric'])
        self.assertEqual(z['metric']['value'],1375)
        self.assertEqual(encode({k:z['credits'][k] for k in a['credits']}),encode(a['credits']))
        self.assertEqual(evaluate('COMMITS',b,c,z['credits'],z['metric']),z)
    def test_pr_renewal_preserves_origin(self):
        g=graph();p=pr(g);e=grant();q=qualification(g,p,e);g2=next_graph(g)
        a=archive('pr',{k:v for k,v in p.items() if k!='graph'},e)
        old={group(R,'commit',k):commit_record(v,g) for k,v in q.items()}
        p2=dict(p,graph=pin(g2.doc));new=renewal(e)
        def go(proof=p2, old=old, current=new, apin=pin(a)):
            return replay_origin('pr',a,apin,current,pin(current),T3,observed_proof=proof,observed_pin=pin(proof),accepted=old,graph=g2)
        self.assertEqual(encode(go()),encode(q))
        for changed in [dict(p2,receipt='a'*64),dict(p2,manifest='b'*64),dict(p2,authority=new['authority']),dict(p2,mandate='other')]:
            with self.assertRaises(Blocked):go(changed)
        with self.assertRaises(Blocked):go(old={})
        with self.assertRaises(Blocked):go(current=e)
        with self.assertRaises(Blocked):go(apin=H)
        with self.assertRaises(Blocked):go(None)
    def test_mutated_or_missing_pr_held(self):
        g=graph();p=pr(g);e=grant();q=qualification(g,p,e);b=boundary('COMMITS')
        a=evaluate('COMMITS',b,cover(b,rows(q,g)))
        q_bad=qualification(g,dict(p,receipt='a'*64),e)
        for rr in (rows(q_bad,g),rows(q,g)[:-1]):
            z=evaluate('COMMITS',b,cover(b,rr),a['credits'],a['metric'])
            self.assertEqual(z['status'],'HOLD');self.assertEqual(z['credits'],a['credits'])
    def test_release_renewal_and_metadata(self):
        e=grant();new=renewal(e)
        r=dict(repository=R,id='5',tag='v1',target=B,draft=False,prerelease=False,reachable=True,published_at=T0)
        p=dict(repository=R,release='5',tag='v1',target=B,at=T0,actor=OWNER,attempt=1,receipt=H,verifier=H,authority=H,boundary=H)
        q=qualify_release(r,p,pin(p),e,pin(e),T1);a=archive('release',p,e);old={q['group']:credit_record(q,R,'release')}
        def go(row=r,proof=p):return replay_origin('release',a,pin(a),new,pin(new),T3,observed_proof=proof,observed_pin=pin(proof),accepted=old,row=row)
        self.assertEqual(go(dict(r,observed_at=T3)),q)
        for row in [dict(r,target=C),dict(r,reachable=False),dict(r,id='6'),dict(r,tag='v2'),dict(r,prerelease=True)]:
            with self.assertRaises(Blocked):go(row)
        with self.assertRaises(Blocked):go(proof=dict(p,receipt='b'*64))
    def test_pages_renewal_and_retry(self):
        e=grant();new=renewal(e);r=dict(repository=R,workflow=SOURCES[R],head_repository=R,branch='main',head=M,run='9',attempt=1,conclusion='success',status='completed')
        p=dict(repository=R,deployment='10',status='success',run='9',head=M,workflow=SOURCES[R],authority=H,boundary=H,verifier=H,at=T0,provenance=H)
        prov={M:dict(repository=R,sha=M,role='OWNER',proof=H)};q=qualify_pages(r,p,pin(p),prov,e,pin(e),T1);a=archive('pages',p,e)
        def go(row=r,proof=p,prv=prov):return replay_origin('pages',a,pin(a),new,pin(new),T3,observed_proof=proof,observed_pin=pin(proof),accepted={q['group']:credit_record(q,R,'run')},row=row,provenance=prv)
        self.assertEqual(go(dict(r,observed_at=T3)),q)
        with self.assertRaises(Blocked):go(dict(r,attempt=2))
        with self.assertRaises(Blocked):go(proof=dict(p,deployment='11'))
        with self.assertRaises(Blocked):go(prv={})
    def test_personal_renewal_and_drift(self):
        e=grant();new=renewal(e);g=Graph(dict(repository=R,start=A,tip=B,known=[A],rows={B:[A]}),pin(dict(repository=R,start=A,tip=B,known=[A],rows={B:[A]})))
        p=dict(repository=R,sha=B,verdict='ELIGIBLE',rule='owner-signed-commit',proof=H,authority=H,boundary=H)
        q=qualify_personal(R,B,p,pin(p),e,pin(e),T1);a=archive('personal',p,e)
        doc=dict(repository=R,start=A,tip=C,known=[A],rows={B:[A],C:[B]});g2=Graph(doc,pin(doc))
        old={group(R,'commit',B):commit_record(q,g)}
        def go(proof=p,graph=g2):return replay_origin('personal',a,pin(a),new,pin(new),T3,observed_proof=proof,observed_pin=pin(proof),accepted=old,graph=graph)
        self.assertEqual(go(),q)
        with self.assertRaises(Blocked):go(dict(p,proof='a'*64))
        with self.assertRaises(Blocked):go(graph=None)
    def test_new_boundary_does_not_rewrite_old_credit(self):
        g=graph();p=pr(g);e=grant();q=qualification(g,p,e);b=boundary('COMMITS');a=evaluate('COMMITS',b,cover(b,rows(q,g)))
        # Successor boundary document must be independently qualified; changing its
        # evidence pin alone does not change original fact or decision identities.
        b2=copy.deepcopy(b);b2['scopes'][0]['proof']='a'*64
        z=evaluate('COMMITS',b2,cover(b2,rows(q,g)),a['credits'],a['metric'])
        self.assertEqual(z['status'],'QUALIFIED');self.assertEqual(encode(z['credits']),encode(a['credits']))

if __name__=='__main__':unittest.main()
