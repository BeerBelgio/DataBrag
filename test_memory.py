import tempfile, unittest, threading, os, subprocess, json
from pathlib import Path
from memory import Memory, Blocked
from git_source import collect as git_collect
from mock_source import collect as mock_collect

T0='2026-11-24T10:00:00Z';T1='2026-11-24T11:00:00Z';T2='2026-11-24T12:00:00Z';T3='2026-11-24T13:00:00Z'
R='101';R2='102'
def row(rid,payload=None,t=T0):return {'id':rid,'payload':payload or {'value':'initial'},'source_at':t,'evidence':{'ref':'synthetic:'+rid}}
def removal(rid,eid='delete1',t=T1):return {'id':rid,'delivery_id':eid,'source_at':t,'evidence':{'ref':'synthetic-event:'+eid,'verified':True}}

class Lab(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'memory.sqlite';self.m=Memory(self.path);self.addCleanup(self.m.close)
    def init(self,kind='pr',rows=None,repo=R,anchor=None):
        return self.m.apply(repo,kind,expected=0,until=T0,rows=rows if rows is not None else [row('1')],complete=True,enumeration_verified=True,anchor=anchor)
    def apply(self,kind='pr',rows=None,**kw):
        repo=kw.pop('repo',R);expected=kw.pop('expected',self.m.checkpoint(repo,kind)['revision']);until=kw.pop('until',T1)
        return self.m.apply(repo,kind,expected=expected,until=until,rows=rows if rows is not None else [],**kw)
    def blocked(self,fn):
        before=self.m.snapshot()
        with self.assertRaises((Blocked,ValueError)):fn()
        self.assertEqual(before,self.m.snapshot())
    def test_initial_requires_verified_full_coverage(self):
        self.blocked(lambda:self.apply(rows=[row('1')]))
        self.blocked(lambda:self.apply(rows=[row('1')],complete=True))
    def test_persistence_and_reopen(self):
        self.init();other=Memory(self.path);self.addCleanup(other.close)
        self.assertEqual(other.snapshot(),self.m.snapshot())
    def test_overlap_dedup_checkpoint_advances(self):
        self.init();self.assertEqual(self.m.window(R,'pr',T1)['since'],'2026-11-24T09:55:00Z')
        self.apply(rows=[row('1')]);self.assertEqual(len(self.m.history(R,'pr')),1);self.assertEqual(self.m.checkpoint(R,'pr')['cutoff'],T1)
    def test_bounded_mock_pagination_and_future_row(self):
        self.init();rows=[row('1'),row('2',t=T1),row('3',t=T1),row('4',t=T2)]
        got,stats=mock_collect(rows,self.m.window(R,'pr',T1),page_size=1)
        self.assertEqual(stats['simulated_http'],3);self.apply(rows=got);self.assertEqual(self.m.view(R,'pr')['present_ids'],['1','2','3'])
    def test_late_within_overlap(self):
        self.init();self.apply(until=T1);got,_=mock_collect([row('2',t='2026-11-24T10:59:00Z')],self.m.window(R,'pr',T2));self.apply(rows=got,until=T2)
        self.assertIn('2',self.m.view(R,'pr')['present_ids'])
    def test_older_than_overlap_needs_full_reconciliation(self):
        self.init();self.apply();r=row('2',t='2026-11-24T10:01:00Z');got,_=mock_collect([r],self.m.window(R,'pr',T2));self.assertEqual(got,[])
        self.apply(rows=got,until=T2);self.apply(rows=[row('1'),r],until=T3,complete=True,enumeration_verified=True);self.assertEqual(self.m.view(R,'pr')['present_ids'],['1','2'])
    def test_update_not_new_resource(self):
        self.init();self.apply(rows=[row('1',{'value':'edited'},T1)]);v=self.m.view(R,'pr');self.assertEqual(v['present_ids'],['1']);self.assertEqual([x['action'] for x in v['historical_observations']],['FIRST_OBSERVED','UPDATED'])
    def test_closed_pr_not_deleted(self):
        self.init(rows=[row('1',{'state':'open'})]);self.apply(rows=[row('1',{'state':'closed','merged_at':None},T1)]);self.assertEqual(self.m.view(R,'pr')['present_ids'],['1'])
    def test_absence_from_delta_not_deletion(self):
        self.init();self.apply();self.assertEqual(self.m.view(R,'pr')['present_ids'],['1'])
    def test_complete_absence_not_claim_of_deletion(self):
        self.init();self.apply(complete=True,enumeration_verified=True);self.assertEqual(self.m.view(R,'pr')['review_ids'],['1']);self.assertIsNone(self.m.history(R,'pr')[-1]['source_at'])
    def test_branch_deletion_recreation(self):
        rid='refs/heads/feature';self.init('branch',[row(rid)]);self.apply('branch',removals=[removal(rid)]);self.assertEqual(self.m.rows(R,'branch')[0]['state'],'REMOVED');self.apply('branch',[row(rid,{'head':'new'},T2)],until=T2);self.assertEqual([r['action'] for r in self.m.history(R,'branch')],['FIRST_OBSERVED','REMOVED','REAPPEARED'])
    def test_explicit_deletion_replay_idempotent(self):
        self.init();self.apply(removals=[removal('1')]);self.apply(removals=[removal('1')],until=T2);self.assertEqual(len(self.m.history(R,'pr')),2)
        self.blocked(lambda:self.apply(removals=[removal('2')],until=T3))
    def test_distinct_delivery_same_removal_no_double_transition(self):
        self.init();self.apply(removals=[removal('1')]);self.apply(removals=[removal('1','duplicate-delivery')],until=T2);self.assertEqual(len(self.m.history(R,'pr')),2);self.assertEqual(len(self.m.snapshot()['deliveries']),2)
    def test_absence_without_time_needs_full_reappearance_check(self):
        self.init();self.apply(complete=True,enumeration_verified=True);self.blocked(lambda:self.apply(rows=[row('1',t=T1)],until=T2));self.apply(rows=[row('1',t=T1)],until=T2,complete=True,enumeration_verified=True);self.assertEqual(self.m.view(R,'pr')['present_ids'],['1'])
    def test_unknown_deletion_no_invented_creation(self):
        self.init(rows=[]);self.apply(removals=[removal('3')]);self.assertEqual(self.m.rows(R,'pr'),[]);self.assertEqual(self.m.history(R,'pr')[0]['action'],'REMOVAL_WITHOUT_PRIOR_OBSERVATION')
    def test_unverified_removal_blocks(self):
        self.init();x=removal('1');x['evidence']['verified']=False;self.blocked(lambda:self.apply(removals=[x]))
    def test_repository_rename_and_delete_review(self):
        self.init('repository',[row(R,{'name':'old'})]);self.apply('repository',[row(R,{'name':'new'},T1)]);self.apply('repository',until=T2,complete=True,enumeration_verified=True);self.assertEqual(self.m.view(R,'repository')['review_ids'],[R]);self.assertEqual(len(self.m.rows(R,'repository')),1)
    def test_release_edit_and_absence_preserve_history(self):
        self.init('release',[row('7',{'tag':'v1','body':'first'})]);self.apply('release',[row('7',{'tag':'v1','body':'edit'},T1)]);self.apply('release',until=T2,complete=True,enumeration_verified=True);self.assertEqual(self.m.view(R,'release')['review_ids'],['7']);self.assertEqual([r['action'] for r in self.m.history(R,'release')],['FIRST_OBSERVED','UPDATED','REVIEW_REQUIRED'])
    def test_approval_immutable_and_correction_separate(self):
        self.init();seq=self.m.history(R,'pr')[0]['seq'];self.m.approve(seq,'d1',{'responsibility':'OWNER'});before=self.m.snapshot()['approvals'];self.apply(removals=[removal('1')]);self.m.correct(seq,'c1','synthetic-owner-approval','incorrect source detail',T2);self.assertEqual(self.m.snapshot()['approvals'],before);self.assertTrue(self.m.view(R,'pr')['historical_observations'][0]['corrected']);self.assertEqual(self.m.view(R,'pr')['correction_review_ids'],['1']);self.blocked(lambda:self.m.approve(seq,'d1',{'responsibility':'MIXED'}))
    def test_stale_and_same_second_changes_block(self):
        self.init();self.apply(rows=[row('1',{'value':'new'},T1)]);self.blocked(lambda:self.apply(rows=[row('1')],until=T2));self.blocked(lambda:self.apply(rows=[row('1',{'value':'other'},T1)],until=T2))
    def test_stale_removal_and_reappearance_block(self):
        self.init();self.apply(rows=[row('1',{'value':'new'},T1)]);self.blocked(lambda:self.apply(removals=[removal('1',t=T0)],until=T2));self.apply(removals=[removal('1',t=T2)],until=T2);self.blocked(lambda:self.apply(rows=[row('1',{'value':'new'},T1)],until=T3))
    def test_duplicate_and_future_batch_blocks(self):
        self.init();self.blocked(lambda:self.apply(rows=[row('2'),row('2')]));self.blocked(lambda:self.apply(rows=[row('2',t=T2)]))
    def test_error_and_drift_no_advance(self):
        self.init();self.blocked(lambda:self.apply(source_ok=False));self.blocked(lambda:self.apply(stable=False))
        for f in ['429','partial','drift']:
            self.blocked(lambda:mock_collect([row('1')],self.m.window(R,'pr',T1),fault=f))
    def test_transaction_rollback_before_and_after_checkpoint(self):
        self.init()
        for f in ['before_checkpoint','after_checkpoint']:self.blocked(lambda:self.apply(rows=[row('2')],fault=f))
    def test_independent_scope_progress(self):
        self.init();self.init(repo=R2);self.init('run',[row('1',{'status':'in_progress'})]);self.apply(rows=[row('2')]);self.assertEqual(self.m.checkpoint(R2,'pr')['revision'],1);self.assertEqual(self.m.checkpoint(R,'run')['revision'],1)
    def test_concurrent_distinct_scopes_and_same_scope_cas(self):
        self.init();self.init(repo=R2);bar=threading.Barrier(3);out=[];lock=threading.Lock()
        def worker(repo,rid):
            m=Memory(self.path)
            try:
                bar.wait(timeout=5);m.apply(repo,'pr',expected=1,until=T1,rows=[row(rid,t=T1)]);result='PASS'
            except Exception as e:result=str(e)
            finally:m.close()
            with lock:out.append(result)
        ts=[threading.Thread(target=worker,args=(repo,rid)) for repo,rid in [(R,'2'),(R,'3'),(R2,'4')]]
        for t in ts:t.start()
        for t in ts:t.join(timeout=10)
        self.assertEqual(out.count('PASS'),2);self.assertEqual(out.count('stale checkpoint; reacquire'),1);self.assertEqual(self.m.checkpoint(R,'pr')['revision'],2);self.assertEqual(self.m.checkpoint(R2,'pr')['revision'],2)
    def test_pending_run_updates_not_duplicate(self):
        self.init('run',[row('22',{'status':'in_progress','head':'abc'})]);self.apply('run',[row('22',{'status':'completed','conclusion':'success','head':'abc'},T1)]);self.assertEqual(len(self.m.rows(R,'run')),1);self.assertEqual(len(self.m.history(R,'run')),2)
    def test_update_timestamp_only_is_observed(self):
        self.init();self.apply(rows=[row('1',t=T1)]);self.assertEqual(self.m.history(R,'pr')[-1]['action'],'UPDATED');self.assertEqual(len(self.m.rows(R,'pr')),1)
    def test_same_scope_retry_after_stale_revision(self):
        self.init();self.apply(rows=[row('2',t=T1)]);self.blocked(lambda:self.apply(rows=[row('3',t=T1)],expected=1));self.apply(rows=[row('3',t=T1)],until=T2);self.assertEqual(self.m.view(R,'pr')['present_ids'],['1','2','3'])
    def test_real_process_exit_before_commit_recovers(self):
        self.init();before=self.m.snapshot();code="""import os,sys
from memory import Memory
m=Memory(sys.argv[1]);m.db.execute('BEGIN IMMEDIATE');m.db.execute(\"UPDATE checkpoints SET revision=999\");m.db.execute(\"DELETE FROM resources\");os._exit(17)
"""
        r=subprocess.run([os.sys.executable,'-B','-c',code,str(self.path)],cwd=Path(__file__).parent);self.assertEqual(r.returncode,17)
        other=Memory(self.path);self.addCleanup(other.close);self.assertEqual(other.snapshot(),before)
    def test_absence_repo_access_error_no_deletion(self):
        self.init('repository',[row(R)]);self.blocked(lambda:self.apply('repository',source_ok=False,complete=True,enumeration_verified=True));self.assertEqual(self.m.view(R,'repository')['present_ids'],[R])
    def test_checkpoint_time_regression(self):
        self.init();self.apply();self.blocked(lambda:self.apply(until=T0))
    def test_missing_timestamp_for_delta_requires_reconciliation(self):
        self.init();self.blocked(lambda:self.apply(rows=[row('2',t=None)]))
    def test_real_local_git_old_date_and_force_push(self):
        root=Path(self.tmp.name)/'git';root.mkdir();env=dict(os.environ,GIT_AUTHOR_NAME='Fixture',GIT_AUTHOR_EMAIL='fixture@example.invalid',GIT_COMMITTER_NAME='Fixture',GIT_COMMITTER_EMAIL='fixture@example.invalid',GIT_AUTHOR_DATE='2026-10-01T12:00:00Z',GIT_COMMITTER_DATE='2026-10-01T12:00:00Z',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_COUNT='0',GIT_NO_LAZY_FETCH='1')
        def g(*args):return subprocess.run(['git','-C',str(root),'-c','core.hooksPath='+os.devnull,'-c','commit.gpgsign=false',*args],check=True,capture_output=True,text=True,env=env).stdout.strip()
        def commit(msg):g('commit','--allow-empty','-m',msg);return g('rev-parse','HEAD')
        g('init','-b','main');a=commit('a');first=git_collect(root,None,a,T0);self.m.apply(R,'commit',expected=0,until=T0,**{k:v for k,v in first.items() if k!='mode'});b=commit('old timestamp added later');delta=git_collect(root,a,b,T1);self.assertEqual(delta['mode'],'INCREMENTAL');self.assertEqual([x['id'] for x in delta['rows']],[b]);self.apply('commit',**{k:v for k,v in delta.items() if k!='mode'});g('reset','--hard',a);c=commit('replacement');rewrite=git_collect(root,b,c,T2);self.assertEqual(rewrite['mode'],'FULL_RECONCILE');self.apply('commit',until=T2,**{k:v for k,v in rewrite.items() if k!='mode'});v=self.m.view(R,'commit');self.assertEqual(set(v['present_ids']),{a,c});self.assertEqual(next(x['state'] for x in v['current_resources'] if x['rid']==b),'UNREACHABLE');self.assertEqual(json.loads(v['historical_observations'][0]['payload'])['authenticated_actor'],'UNKNOWN');self.assertEqual(self.m.checkpoint(R,'commit')['anchor'],c)

if __name__=='__main__':unittest.main(verbosity=2)
