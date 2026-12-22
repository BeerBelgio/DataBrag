"""Targeted candidate tests. Native sources in this file are synthetic."""
import json,re,unittest
from copy import deepcopy
from fixture import A,B,C,D
from adapters import Response
from mc01_candidate import DES,SOURCES,pin,group
from mc01_commits_dynamic import DynamicRest, BoundAdapter, Receipts, x2_trust, plan
from mc01_commits_activation import CustodyStore,read_activation,publish_versioned,KEY,marker_document,isolated_grant
from mc01_i4_state import actual_cycle
from mc01_prospective import transition_from_checkpoint
from mc01_recovery import STATE,SNAPSHOT,RecoveryCodec
from test_mc01_i3_prepare import Integrated,FixtureProof,AFTER,RECON
from test_recovery_operational import AT,LATER,bare
from recovery_git import GitFiles
from snapshot_output import git

class Guards(unittest.TestCase):
    def test_dynamic_budget_headroom_and_hard_stop(self):
        from mc01_commits_dynamic import CAP
        from transport import Wire
        t=x2_trust();calls=[]
        def exchange(target,headers):
            calls.append(target)
            return Wire(200,{'Content-Type':'application/json','X-RateLimit-Limit':'5000',
                             'X-RateLimit-Remaining':'4500'},b'{}')
        path='/repos/BeerBelgio/beerbelgio.github.io'
        self.assertEqual(CAP,1024)
        for limit in (0,-1,CAP+1):
            with self.assertRaises(ValueError):
                DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange,budget=limit)
        r=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange)
        for _ in range(513):r.get(path,{})
        self.assertEqual(r.requests,513)
        for _ in range(CAP-513):r.get(path,{})
        self.assertEqual(r.requests,CAP)
        with self.assertRaises(ValueError):r.get(path,{})
        self.assertEqual(len(calls),CAP)
        low=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange,budget=320)
        for _ in range(320):low.get(path,{})
        with self.assertRaises(ValueError):low.get(path,{})
        self.assertEqual(low.requests,320)

    def test_dynamic_real_quota_floor_is_not_relaxed(self):
        from transport import Wire
        t=x2_trust();calls=[]
        def exchange(target,headers):
            calls.append(target)
            return Wire(200,{'Content-Type':'application/json','X-RateLimit-Limit':'5000',
                             'X-RateLimit-Remaining':'999'},b'{}')
        r=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange)
        with self.assertRaises(ValueError):r.get('/repos/BeerBelgio/beerbelgio.github.io',{})
        self.assertTrue(r.stopped)
        with self.assertRaises(ValueError):r.get('/repos/BeerBelgio/beerbelgio.github.io',{})
        self.assertEqual(len(calls),1)

    def test_dynamic_paths_are_bound(self):
        t=x2_trust();r='1366402920';b='/repos/BeerBelgio/beerbelgio.github.io';rest=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=lambda *_:None)
        path=b+'/.des/attribution/mandates/pr-19.json'
        path=b+'/contents/.des/attribution/mandates/pr-19.json'
        with self.assertRaises(ValueError):rest._allowed(path,{'ref':C})
        with rest.binding(r,19,B,C,D):
            rest._allowed(path,{'ref':C})
            rest._allowed(b+'/actions/workflows/'+str(t['sources'][r]['workflow_id'])+'/runs',{'head_sha':C,'event':'pull_request_target','page':1,'per_page':100})
            for bad,q in [(path,{'ref':A}),(path.replace('19','20'),{'ref':C}),(b+'/git/ref/heads/storage',{}),(b+'/actions/workflows/999/runs',{'head_sha':C,'event':'pull_request_target'}),('/repos/BeerBelgio/DataBrag/git/ref/heads/main',{})]:
                with self.assertRaises(ValueError):rest._allowed(bad,q)
        with self.assertRaises(ValueError):rest._allowed(path,{'ref':C})
        self.assertEqual(rest.requests,0)
    def test_marker_document_no_credit_and_scope(self):
        s=dict(schema='mc01-commits-seal-candidate/1',status='SEALED_INPUTS_DES_REVIEW_REQUIRED',scope='NO_CREDIT_PRIVATE_COORDINATION',
               historical_baseline=1370,historical_review=40,new_credits=0,archive_sha256='1'*64,marker_challenge='2'*64,
               sources={r:dict(observed_head=B,represented=[],review=[],transition=[]) for r in SOURCES},
               frozen_historical_source_counts=dict(represented=1370,review=40))
        m=marker_document(DES,s,pin(s));self.assertEqual(m['scope'],'TRANSITION_ONLY_NO_CREDIT')
        self.assertEqual(m['challenge'],s['marker_challenge'])
        s['new_credits']=1
        with self.assertRaises(ValueError):marker_document(DES,s,pin(s))

class Original(FixtureProof):
    def __init__(self,rows,capture):super().__init__(rows);self.capture=capture
    def merge(self,a,p,tip):
        d=super().merge(a,p,tip);x=json.loads(d['receipt'])
        x.update(repository_id=int(DES),actor_id=310602177,status='PASS',credit_authorized=False,run_id=1000+p['number'])
        d['receipt']=json.dumps(x,sort_keys=True);self.capture.remember(DES,2000+p['number'],'AG03_PREMERGE_RECEIPT',d['receipt']);return d

class Transaction(unittest.TestCase):
    def setUp(self):
        x=Integrated('test_prepare_two_successors_replay_and_originals');x.setUp();self.addCleanup(x.doCleanups);self.x=x
        f=x.f;self.t=x2_trust()
        tip,files=x.store.current();c=RecoveryCodec();core,_,_,doc,_,_,_=read_activation(files)
        self.output=GitFiles(bare(f.root,'activation-output-work'),str(bare(f.root,'activation-output')),git,'refs/heads/snapshot-output',(SNAPSHOT,))
        public=self.output.save(None,{SNAPSHOT:files[SNAPSHOT]})
        payload=c.unseal(files[STATE]);payload.update(public_head=public,public_pin=c.sha(files[SNAPSHOT]));x.store.save(tip,{STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]})
        core=read_activation(x.store.current()[1])[0]
        trans=transition_from_checkpoint(core)
        self.b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',scopes=[dict(repository=r,kind='commit',start=core['scopes'][r]['commit']['head'],represented=[],review=[],
               transition=sorted({v['group'] for v in trans.values() if v['repository']==r and v['kind']=='commit'}),proof=pin(['synthetic',r])) for r in SOURCES])
        self.bp=pin(self.b);root=pin('synthetic activation grant')
        self.grants={r:(e:=dict(x.enroll[r][0],boundary=self.bp,authority=root),pin(e)) for r in SOURCES}
        self.candidate=dict(schema='mc01-prospective-authority-candidate/1',scope='ISOLATED_ONLY',start=AT,expires='2027-01-09T16:47:24Z',
             legacy={k:core.get(k) for k in ('authority','standing','cutover','merge_boundary')},boundaries={'COMMITS':self.bp},authority_root=root,enrollments={'COMMITS':{r:ep for r,(_,ep) in self.grants.items()}})
        def hook(m,path,q):
            if re.fullmatch(r'/repos/demo/project/commits/[a-f0-9]{40}/pulls',path):
                sha=path.split('/')[-2];rows=[]
                for p in m.prs:
                    if p.get('merge_commit_sha')==sha:rows.append(p)
                return Response(200,rows)
            return x.hook(m,path,q)
        f.peer.des.hook=hook
    def cycle(self,at,enabled=True):
        x=self.x;_,files=x.store.current();_,ext,_,_,p,_,custody=read_activation(files);capture=Receipts();t=self.t
        # Fixture transport is an explicit offline peer. Its PR rows predate the
        # real REST shape; add only native fields the actual endpoint supplies.
        original=x.f.peer.exchange
        def exchange(target,headers):
            from transport import Wire
            w=original(target,headers)
            if '/pulls/' in target and not target.split('?')[0].endswith('/commits') and w.status==200:
                d=json.loads(w.body)
                if isinstance(d,dict):d['merged']=bool(d.get('merged_at'));d.setdefault('draft',False);w=Wire(w.status,w.headers,json.dumps(d).encode(),w.raw_headers)
            return w
        rest=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange)
        def new(core,doc):
            return plan(rest,core,ext,self.b,self.bp,self.grants,{DES:Original(x.f.peer.des.prs,capture)},capture,custody['receipts'],at)
        out=actual_cycle(CustodyStore(x.store,capture),x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),None,x.f.catalog,at,{'COMMITS':new} if enabled else {},
              candidate=self.candidate,candidate_pin=pin(self.candidate),boundaries={'COMMITS':(self.b,self.bp)} if enabled and p['lanes']['COMMITS']['sealed'] is None else {},standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow)
        return out,rest.requests
    def test_zero_increment_replay_publication_forward_fallback(self):
        x=self.x
        (z,o),_=self.cycle(LATER)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'})
        self.assertEqual(read_activation(x.store.read(z))[3]['metrics']['COMMITS']['delta'],0)
        # Increment at a strictly newer clock; synthetic PR #92's fixture merge
        # time is LATER. Full reconciliation uses AFTER.
        x.add_first();(h,o),_=self.cycle(AFTER)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'})
        core,ext,_,doc,_,_,custody=read_activation(x.store.read(h))
        self.assertEqual(doc['metrics']['COMMITS']['value'],1372);self.assertEqual(doc['metrics']['MERGES']['value'],120)
        self.assertEqual(len(custody['receipts']),1)
        published=publish_versioned(x.store,self.output,h)
        self.assertEqual(read_activation(x.store.read(published))[6],custody)
        (replay,o),_=self.cycle(AFTER);self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'})
        self.assertEqual(replay,published)
        x.add_second();(fallback,o),_=self.cycle(RECON,False)
        s,e,_,d,_,_,c=read_activation(x.store.read(fallback))
        self.assertEqual(d['metrics']['MERGES']['value'],121);self.assertEqual(d['metrics']['COMMITS']['value'],1372)
        self.assertEqual(s['credits']['COMMITS'],core['credits']['COMMITS']);self.assertEqual(e,ext);self.assertEqual(c,custody)
        self.assertEqual(publish_versioned(x.store,self.output,fallback),x.store.head())

if __name__=='__main__':unittest.main()
