import unittest,json,tempfile
from pathlib import Path
from memory import Memory,Blocked
from adapters import Adapter,Response,next_page
from fixture import *
KINDS=['repository','commit','pr','branch','release','run']
def semantic(m,k):
    return ([(r['rid'],r['state'],r['payload'],r['source_at']) for r in m.rows('101',k)],sorted((r['rid'],r['action'],r['source_at'],r['payload']) for r in m.history('101',k)),m.checkpoint('101',k))
class Tests(unittest.TestCase):
    def setUp(self):self.m=Memory(':memory:');self.f=Mock();self.a=Adapter(self.f,101,'demo/project',page_size=2)
    def tearDown(self):self.m.close()
    def sync(self,k,t=T0,**kw):return self.a.sync(self.m,k,t,**kw)
    def blocked(self,k,t=T1,**kw):
        before=self.m.snapshot()
        with self.assertRaises(Blocked):self.sync(k,t,**kw)
        self.assertEqual(before,self.m.snapshot())
    def test_all_six_bootstrap(self):
        for k in KINDS:self.sync(k);self.assertGreater(len(self.m.rows('101',k)),0)
    def test_all_six_equivalence(self):
        for k in KINDS:self.sync(k)
        other=Memory(':memory:'); b=Adapter(Mock(),101,'demo/project',2)
        for k in KINDS:b.sync(other,k,T0,full=True)
        self.f.advance();b.transport.advance()
        for k in KINDS:self.sync(k,T1);b.sync(other,k,T1,full=True);self.assertEqual(semantic(self.m,k),semantic(other,k),k)
        other.close()
    def test_old_dated_commit(self):
        self.sync('commit');self.f.advance();self.sync('commit',T1);self.assertEqual(len(self.m.rows('101','commit')),3);self.assertEqual(self.m.checkpoint('101','commit')['anchor'],C)
    def test_same_head(self):self.sync('commit');self.sync('commit',T1);self.assertEqual(len(self.m.history('101','commit')),2)
    def test_force_push(self):
        self.sync('commit');self.f.head=D;self.f.commits=[commit(D,[A]),commit(A)];self.f.compare=({'status':'diverged','ahead_by':1,'behind_by':1,'total_commits':1,'base_commit':{'sha':B},'merge_base_commit':{'sha':A}},[self.f.commits[0]])
        self.sync('commit',T1);self.assertEqual({r['rid']:r['state'] for r in self.m.rows('101','commit')}[B],'UNREACHABLE')
    def test_missing_parent(self):self.f.commits=[commit(B,[A])];self.blocked('commit',T0)
    def test_compare_truncated(self):
        self.sync('commit');self.f.advance();self.f.compare[0]['total_commits']=2;self.blocked('commit')
    def test_head_drift(self):
        def hook(f,p,q):
            if p.endswith('/commits'):f.head=C;return Response(200,f.commits)
        self.f.hook=hook;self.blocked('commit',T0)
    def test_account_null_preserved(self):self.f.commits[0]['author']=None;self.sync('commit');self.assertIsNone(self.a.accounts[B]['author'])
    def test_pr_merge_and_close(self):
        self.sync('pr');self.f.advance();self.f.prs[1]=pr(2,T1,state='closed',closed_at=T1);self.sync('pr',T1);p={r['rid']:json.loads(r['payload']) for r in self.m.rows('101','pr')};self.assertEqual(p['1']['merged_at'],T1);self.assertIsNone(p['2']['merged_at'])
    def test_pr_overlap(self):self.sync('pr');self.f.prs[0]=pr(1,'2026-11-24T09:58:00Z');self.sync('pr',T1);self.assertEqual(len(self.m.history('101','pr')),3)
    def test_pr_equal_second_conflict(self):
        self.sync('pr');self.f.prs[0]=pr(1,T1);self.sync('pr',T1);self.f.prs[0]['title']='other';self.blocked('pr',T2)
        self.sync('pr',T2,full=True);self.assertEqual(json.loads(self.m.rows('101','pr')[0]['payload'])['title'],'other')
    def test_pr_outside_overlap_reconciliation(self):
        self.sync('pr');self.sync('pr',T1);self.f.prs.append(pr(3,'2026-11-24T10:01:00Z'));self.sync('pr',T2)
        self.assertNotIn('3',self.m.view('101','pr')['present_ids']);self.sync('pr',T2,full=True);self.assertIn('3',self.m.view('101','pr')['present_ids'])
    def test_pr_missing_delta_not_delete(self):self.sync('pr');self.f.prs=[];self.sync('pr',T1);self.assertEqual(len(self.m.view('101','pr')['present_ids']),2)
    def test_pr_full_absence_review(self):self.sync('pr');self.f.prs=[];self.sync('pr',T1,full=True);self.assertEqual(len(self.m.view('101','pr')['review_ids']),2)
    def test_pr_future(self):self.f.prs[0]=pr(1,T2);self.blocked('pr',T1)
    def test_branch_reappearance(self):
        self.sync('branch');self.f.branches.pop();self.sync('branch',T1);self.assertIn('refs/heads/topic',self.m.view('101','branch')['review_ids']);self.f.branches.append(branch('topic',B));self.sync('branch',T2);self.assertEqual(self.m.history('101','branch')[-1]['action'],'REAPPEARED')
    def test_release_edit_not_new(self):self.sync('release');self.f.releases[0]['body']='edit';self.sync('release',T1);self.assertEqual([r['action'] for r in self.m.history('101','release')],['FIRST_OBSERVED','UPDATED'])
    def test_release_missing_review(self):self.sync('release');self.f.releases=[];self.sync('release',T1);self.assertEqual(self.m.view('101','release')['review_ids'],['1'])
    def test_pending_completion_rerun(self):self.sync('run');self.f.advance();self.sync('run',T1);self.assertEqual(len(self.m.rows('101','run')),3);self.assertEqual(json.loads(self.m.rows('101','run')[0]['payload'])['run_attempt'],2)
    def test_attempt_regression(self):self.sync('run');self.f.advance();self.sync('run',T1);self.f.runs[0]=run(1,T2);self.blocked('run',T2)
    def test_action_total_mismatch(self):self.f.hook=lambda f,p,q:Response(200,{'total_count':1001,'workflow_runs':f.runs}) if p.endswith('/actions/runs') else None;self.blocked('run',T0)
    def test_repository_rename(self):self.sync('repository');self.f.repo['full_name']='demo/renamed';self.sync('repository',T1);self.assertEqual(self.m.history('101','repository')[-1]['action'],'UPDATED')
    def test_repository_replaced(self):self.sync('repository');self.f.repo['id']=102;self.blocked('repository')
    def test_http_errors(self):
        for code in [401,403,404,429,500,304,301]:
            self.f.hook=lambda f,p,q:Response(code,{});self.blocked('repository',T0)
    def test_duplicate_page(self):self.f.prs=[pr(1),pr(2),pr(1)];self.blocked('pr',T0)
    def test_page_cap(self):self.a.cap=1;self.f.prs.append(pr(3));self.blocked('pr',T0)
    def test_partial_null(self):self.f.prs[0].pop('merged_at');self.blocked('pr',T0)
    def test_mutable_drift(self):
        def hook(f,p,q):
            if p.endswith('/releases') and sum(x[0]==p for x in f.calls)==2:f.releases[0]['body']='changed'
        self.f.hook=hook;self.blocked('release',T0)
    def test_repository_drift(self):
        def hook(f,p,q):
            if p==BASE and len(f.calls)>1:f.repo['full_name']='demo/renamed'
        self.f.hook=hook;self.blocked('branch',T0)
    def test_cas(self):
        b=self.a.collect(self.m,'pr',T0);self.sync('pr');before=self.m.snapshot()
        with self.assertRaises(Blocked):self.m.apply('101','pr',**b)
        self.assertEqual(before,self.m.snapshot())
    def test_link_repo_id_alias(self):
        self.assertTrue(next_page('<https://api.github.com/repositories/101/pulls?per_page=2&page=2>; rel="next"',BASE+'/pulls',{'per_page':2,'page':1},'101'))
    def test_link_unsafe_or_drift(self):
        for url in ('https://evil.test'+BASE+'/pulls?per_page=2&page=2','https://api.github.com'+BASE+'/pulls?per_page=2&page=3','https://api.github.com/repositories/102/pulls?per_page=2&page=2'):
            with self.assertRaises(Blocked):next_page('<'+url+'>; rel="next"',BASE+'/pulls',{'per_page':2,'page':1},'101')
    def test_transport_timeout(self):
        def hook(*args):raise TimeoutError('fixture timeout')
        self.f.hook=hook;self.blocked('repository',T0)
    def test_branch_removed_proof_in_p02(self):
        self.sync('branch');self.f.branches.pop();batch=self.a.collect(self.m,'branch',T1)
        # External proof is synthetic, not inferred by polling. No live delivery verifier.
        batch['removals']=[{'id':'refs/heads/topic','delivery_id':'synthetic-delete-1','source_at':None,'evidence':{'ref':'synthetic-verified-delete','verified':True}}]
        self.m.apply('101','branch',**batch);self.assertEqual(self.m.history('101','branch')[-1]['action'],'REMOVED')
    def test_account_evidence_preserved_first_observation(self):
        self.sync('commit');h=self.m.history('101','commit');self.assertTrue(all(json.loads(r['evidence'])['account_association']['author']['id']==17 for r in h))
    def test_no_change_dedup(self):
        for k in KINDS:self.sync(k);n=len(self.m.history('101',k));self.sync(k,T1);self.assertEqual(len(self.m.history('101',k)),n,k)
if __name__=='__main__':unittest.main()
