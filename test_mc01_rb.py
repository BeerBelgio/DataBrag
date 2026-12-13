"""New RB gates, actual Recovery and GitFiles, synthetic GitHub peer only.
No external event-inventory oracle; the test port models exclusive publication.
"""
import json
import hashlib
from copy import deepcopy
import unittest
from unittest.mock import patch
from adapters import Adapter,Response
from fixture import A,B,release
from mc01_candidate import OWNER,SOURCES,DES,pin,Blocked
from mc01_adapters import LOCATORS
from mc01_release_transport import ReleaseRest
from mc01_rb_intents import AUTH,dispatch,request_key
from mc01_rb_state import read_rb,authorize,cancel_authorized,cycle,save_journal
from mc01_rb_native import acquire,LABEL
from mc01_rb_authorization import acquire as acquire_owner, LABEL as OWNER_LABEL, PATH as OWNER_PATH
from mc01_i4_state import read_i4
from mc01_i4_integration import commits
from mc01_recovery import STATE,SNAPSHOT
from test_mc01_r import Integration as RFixture,R,ZERO,PUBLISHED,CREATED,FINISH,RAW
from test_mc01_i3_prepare import FixtureProof,AFTER,RECON
from test_recovery_operational import AT,LATER

AUTH_AT='2026-12-10T00:06:00Z';ATTEMPT='2026-12-10T00:09:00Z';EXP='2027-01-09T16:47:24Z'
EXEC=12345678;REF='a'*40
class Port:
    scope='ISOLATED_ONLY'
    def __init__(self,test):
        self.t=test;self.auth={};self.calls=0;self.mode='normal';self.enabled=True;self.logs={};self.runrows={r:[] for r in SOURCES};self.jobs={}
    def control_ready(self,r,cp):return self.enabled and cp==self.t.configs[r][1]
    def peer(self,r):return self.t.x.f.peer.items[LOCATORS[r]]
    def authorization(self,run,c,cp,at):
        outer=self
        class Central:
            def get(self,path,q):
                base='/repos/BeerBelgio/DataBrag'
                if path==base:return Response(200,dict(id=1471968926,full_name='BeerBelgio/DataBrag',private=False,archived=False,default_branch='main'))
                if path.endswith('/attempts/1/jobs'):
                    row=dict(id=int(run)+1000,run_id=int(run),name='authorize',head_sha=REF,conclusion='success',started_at=AUTH_AT,completed_at=AUTH_AT)
                    return Response(200,dict(total_count=1,jobs=[row]))
                return Response(200,dict(id=int(run),workflow_id=42,path=OWNER_PATH,event='workflow_dispatch',run_attempt=1,status='in_progress',
                    repository={'id':1471968926},head_repository={'id':1471968926},head_sha=REF,head_branch='main',
                    actor={'id':OWNER},triggering_actor={'id':OWNER},run_started_at=AUTH_AT))
        return acquire_owner(Adapter(Central(),'1471968926','BeerBelgio/DataBrag'),run,c,cp,self,at)
    def draft(self,r,d):return deepcopy(next(x for x in self.peer(r).releases if str(x['id'])==d))
    def read_blob(self,ref,path):return RAW
    def read_receipt(self,a,j,label):
        if label==OWNER_LABEL:return json.dumps(self.auth[str(j-1000)]) if str(j-1000) in self.auth else None
        return self.logs.get(j)
    def original(self,i,at):
        r=i['origin']['authorization']['repository'];a=Adapter(self.t.rest(),r,LOCATORS[r],max_pages=20)
        return acquire(a,i,self,at)
    def publish(self,r,d,tag,target,intent):
        self.calls+=1
        _,files=self.t.x.store.current();_,_,j=read_rb(files);row=j['intents'][request_key(r,d)]
        if row['origin_pin']!=intent or row['attempt'] is None:raise AssertionError('publish without persisted attempt')
        if self.mode=='before':raise OSError('crash before remote mutation')
        p=next(x for x in self.peer(r).releases if str(x['id'])==d)
        if not p['draft']:raise AssertionError('duplicate publication')
        p.update(draft=False,published_at=PUBLISHED)
        c=self.t.configs[r][0];n=77
        self.runrows[r]=[dict(id=n,workflow_id=int(c['receipt_workflow']),path=c['receipt_caller'],event='release',run_attempt=1,
            status='completed',conclusion='success',repository={'id':int(r)},head_repository={'id':int(r)},actor={'id':EXEC},triggering_actor={'id':EXEC},
            head_sha=target,created_at=CREATED,referenced_workflows=[dict(sha=c['receipt_ref'],path='BeerBelgio/Digital-EcoSystem/'+c['receipt_reusable']+'@'+c['receipt_ref'])])]
        self.jobs[n]=[dict(id=177,run_id=n,name=c['receipt_job'],head_sha=target,conclusion='success',started_at=CREATED,completed_at=FINISH)]
        self.logs[177]=json.dumps(dict(schema=LABEL,intent=intent,repository=r,release=d,tag=tag,target=target,
            published_at=PUBLISHED,executor=EXEC,run=str(n),attempt=1),sort_keys=True)
        if self.mode=='after':raise OSError('publication response lost')

class RB(unittest.TestCase):
    def setUp(self):
        f=RFixture('test_actual_prepare_custody_hold_zero_increment_retention_replay');f.setUp();self.addCleanup(f.doCleanups)
        self.f=f;self.x=f.x;self.boundary=f.boundary;self.boots=f.boots;self.en=f.en
        self.scopes={s['repository']:s for s in self.boundary[0]['scopes']}
        self.configs={}
        for r,(e,ep) in self.en.items():
            b,bp,denied=self.boots[r]
            c=dict(schema='mc01-rb-isolated-config/1',scope='ISOLATED_ONLY',repository=r,boundary=self.boundary[1],authority=e['authority'],
                   verifier=e['verifier'],scope_pin=pin(self.scopes[r]),bootstrap_pin=bp,denied_pin=pin(sorted(denied)),
                   workflow_sha=REF,workflow_id='42',dispatch_workflow_sha256=hashlib.sha256(RAW).hexdigest(),dispatch_branch='main',receipt_ref=REF,receipt_verifier=hashlib.sha256(RAW).hexdigest(),
                   receipt_workflow='43',receipt_caller='.github/workflows/mc01-controlled-receipt.yml',
                   receipt_reusable='.github/workflows/mc01-controlled-receipt-v1.yml',receipt_job='receipt / receipt',executor=EXEC,start=AT,expires=EXP)
            self.configs[r]=(c,pin(c))
        self.port=Port(self);self.cb=f.a.boundaries['COMMITS'];self.ce={}
        for r in SOURCES:
            e=dict(self.x.enroll[r][0],operations=['commit'],authority=f.a.root,boundary=self.cb[1]);self.ce[r]=(e,pin(e))
        self.grant=deepcopy(f.grant);self.grant['boundaries']['COMMITS']=self.cb[1];self.grant['enrollments']['COMMITS']={r:ep for r,(_,ep) in self.ce.items()}
        for r in SOURCES:
            peer=self.port.peer(r);oldhook=peer.hook
            def hook(m,path,q,r=r,oldhook=oldhook):
                if path=='/repos/demo/project/actions/runs' and q.get('event')=='release':
                    rows=self.port.runrows[r];return Response(200,dict(total_count=len(rows),workflow_runs=deepcopy(rows)))
                if '/actions/runs/' in path and path.endswith('/attempts/1/jobs'):
                    n=int(path.split('/')[-4]);rows=self.port.jobs.get(n,[]);return Response(200,dict(total_count=len(rows),jobs=deepcopy(rows)))
                if path.startswith('/repos/demo/project/actions/runs/'):
                    n=int(path.rsplit('/',1)[1]);return Response(200,next(x for x in self.port.runrows[r] if x['id']==n))
                if path.startswith('/repos/demo/project/releases/'):
                    n=int(path.rsplit('/',1)[1]);return Response(200,next(x for x in m.releases if x['id']==n))
                if path.startswith('/repos/demo/project/git/ref/tags/'):
                    return Response(200,dict(ref='refs/tags/'+path.rsplit('/',1)[1],object=dict(type='commit',sha=B)))
                return oldhook(m,path,q) if oldhook else None
            peer.hook=hook
        self.step(ZERO)
    def rest(self):return ReleaseRest(list(self.x.f.peer.items),budget=280,api_version='2022-11-28',exchange=self.x.f.peer.exchange)
    def state(self):
        inner,r,j=read_rb(self.x.store.current()[1]);return read_i4(inner),r,j
    def step(self,at):
        x=self.x;state,_,_=self.state();bounds={'RELEASES':self.boundary,'COMMITS':self.cb}
        initial={n:b for n,b in bounds.items() if state[4]['lanes'][n]['sealed'] is None}
        provider=FixtureProof(x.f.peer.des.prs)
        def plan(c,d):
            return commits(x.f.peer.rest(),c,state[1],*self.cb,self.ce,{DES:provider},at,original_providers={pin(self.ce[DES][0]):provider})
        return cycle(x.store,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),None,x.f.catalog,at,{'COMMITS':plan},
            candidate=self.grant,candidate_pin=pin(self.grant),boundaries=initial,standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow,
            release_transport=self.rest(),release_boundary=self.boundary,bootstraps=self.boots,enrollments=self.en,configs=self.configs,port=self.port)
    def draft(self,d=2):
        p=self.port.peer(R);row=release(d,draft=True,published_at=None,target_commitish=B,assets=[])
        p.releases=[x for x in p.releases if x['id']!=d]+[row]
    def authorization(self,d=2,run='100',op='PUBLISH'):
        a=dict(schema=AUTH,repository=R,draft=str(d),tag='v'+str(d),target=B,actor=OWNER,triggering_actor=OWNER,event='workflow_dispatch',
               attempt=1,run=run,workflow_id='42',workflow_sha=REF,at=AUTH_AT,operation=op)
        self.port.auth[run]=deepcopy(a);return a
    def authorize(self,a):
        c,cp=self.configs[R];b,_,denied=self.boots[R]
        return authorize(self.x.store,a,pin(a),c,cp,self.port,AUTH_AT,self.scopes[R],b,denied)
    def start(self):
        self.draft();return self.authorize(self.authorization())
    def cancel(self,k):
        a=self.authorization(run='101',op='CANCEL');c,cp=self.configs[R]
        return cancel_authorized(self.x.store,k,a,pin(a),c,cp,self.port,ATTEMPT)
    def values(self):
        return {k:v['value'] for k,v in self.state()[0][3]['metrics'].items()}
    def test_zero_lost_response_increment_replay_and_retention(self):
        h0,o0=self.step(ZERO);self.assertEqual(o0['RELEASES'],'QUALIFIED_ISOLATED');self.assertEqual(self.values()['RELEASES'],19)
        h,k=self.start();self.port.mode='after'
        with self.assertRaises(OSError):dispatch(self.x.store,k,self.port,ATTEMPT)
        self.assertEqual(dispatch(self.x.store,k,self.port,ATTEMPT),'RECONCILE_ONLY');self.assertEqual(self.port.calls,1)
        self.x.add_first();h1,o1=self.step(LATER);s,r,j=self.state()
        self.assertEqual(o1,{'COMMITS':'QUALIFIED_ISOLATED','RELEASES':'QUALIFIED_ISOLATED'})
        self.assertEqual(self.values()['RELEASES'],20);self.assertEqual(self.values()['COMMITS'],1372);self.assertEqual(self.values()['MERGES'],120)
        self.assertEqual(len(s[0]['credits']['RELEASES']),1);self.assertEqual(next(iter(s[1]['origins']['RELEASES'].values()))['proof']['native_executor'],EXEC)
        self.assertEqual(self.step(LATER)[0],h1)
        self.port.logs.clear();self.port.runrows[R]=[]
        self.step(AFTER);self.assertEqual(self.state()[2],j);self.assertEqual(self.values()['RELEASES'],20)
    def test_crash_before_intent_save(self):
        self.draft();a=self.authorization()
        with patch.object(self.x.store,'save',side_effect=OSError('before CAS')):
            with self.assertRaises(OSError):self.authorize(a)
        self.assertEqual(self.port.calls,0);self.assertFalse(self.state()[2]['intents'])
    def test_crash_after_intent_then_resume(self):
        h,k=self.start();self.assertEqual(self.port.calls,0)
        self.assertEqual(self.authorize(self.port.auth['100']),(h,k))
        self.assertEqual(dispatch(self.x.store,k,self.port,ATTEMPT),'ATTEMPTED');self.assertEqual(self.port.calls,1)
    def test_attempt_crash_before_mutation_no_retry(self):
        _,k=self.start();self.port.mode='before'
        with self.assertRaises(OSError):dispatch(self.x.store,k,self.port,ATTEMPT)
        self.assertEqual(dispatch(self.x.store,k,self.port,ATTEMPT),'RECONCILE_ONLY')
        self.assertEqual(self.port.calls,1);self.assertTrue(self.port.draft(R,'2')['draft'])
        with self.assertRaises(ValueError):self.cancel(k)
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'HOLD')
    def test_cancel_before_attempt(self):
        _,k=self.start();self.cancel(k)
        self.assertEqual(dispatch(self.x.store,k,self.port,ATTEMPT),'RECONCILE_ONLY')
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED')
        self.assertEqual(self.values()['RELEASES'],19);self.assertEqual(self.port.calls,0)
    def test_joint_loss_preserves_attempt_and_holds(self):
        self.step(ZERO);_,k=self.start();dispatch(self.x.store,k,self.port,ATTEMPT)
        self.port.peer(R).releases=[x for x in self.port.peer(R).releases if x['id']!=2]
        self.port.logs.clear();self.port.runrows[R]=[]
        self.x.add_first();_,o=self.step(LATER)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED','RELEASES':'HOLD'})
        self.assertEqual(self.values()['MERGES'],120);self.assertEqual(self.values()['COMMITS'],1372);self.assertEqual(self.values()['RELEASES'],19)
        self.assertIsNotNone(self.state()[2]['intents'][k]['attempt']);self.assertIsNone(self.state()[2]['intents'][k]['resolution'])
    def test_alternative_current_publication_and_missing_control(self):
        self.port.peer(R).releases.append(release(3,published_at=PUBLISHED))
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED')
        self.assertEqual(self.values()['RELEASES'],19);old=self.state()[2]['alternatives'];self.assertEqual(len(old),1)
        self.port.peer(R).releases.pop();self.port.enabled=False
        _,o=self.step(AFTER);self.assertEqual(o['RELEASES'],'HOLD');self.assertEqual(self.state()[2]['alternatives'],old)
    def test_alternative_interference_is_durable(self):
        _,k=self.start();self.port.peer(R).releases.append(release(3,tag_name='v2',published_at=PUBLISHED))
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'HOLD')
        self.port.peer(R).releases.pop()
        _,o=self.step(AFTER);self.assertEqual(o['RELEASES'],'HOLD')
        with self.assertRaises(ValueError):dispatch(self.x.store,k,self.port,ATTEMPT)
        self.assertEqual(self.port.calls,0)
    def test_alternative_and_controlled_increment(self):
        self.port.peer(R).releases.append(release(3,published_at=PUBLISHED))
        _,k=self.start();dispatch(self.x.store,k,self.port,ATTEMPT)
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED')
        self.assertEqual(self.values()['RELEASES'],20);self.assertEqual(len(self.state()[2]['alternatives']),1)
    def test_preexisting_draft_and_wrong_actor(self):
        self.draft(1)
        with self.assertRaises(ValueError):self.authorize(self.authorization(1))
        self.draft();a=self.authorization();a['actor']=1;self.port.auth[a['run']]=a
        with self.assertRaises(ValueError):self.authorize(a)
        self.assertFalse(self.state()[2]['intents'])
    def test_control_missing_before_attempt(self):
        _,k=self.start();self.port.enabled=False
        with self.assertRaises(ValueError):dispatch(self.x.store,k,self.port,ATTEMPT)
        self.assertEqual(self.port.calls,0);self.assertIsNone(self.state()[2]['intents'][k]['attempt'])
    def test_draft_drift_before_attempt(self):
        _,k=self.start();self.port.peer(R).releases[-1]['body']='changed'
        with self.assertRaises(ValueError):dispatch(self.x.store,k,self.port,ATTEMPT)
        self.assertEqual(self.port.calls,0);self.assertIsNone(self.state()[2]['intents'][k]['attempt'])
    def test_native_actor_not_owner_and_conflict_persisted(self):
        _,k=self.start();dispatch(self.x.store,k,self.port,ATTEMPT)
        self.port.runrows[R][0]['actor']={'id':OWNER}
        _,o=self.step(LATER);self.assertEqual(o['RELEASES'],'HOLD')
        self.port.runrows[R][0]['actor']={'id':EXEC}
        _,o=self.step(AFTER);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED')
        raw=json.loads(self.port.logs[177]);raw['tag']='changed';self.port.logs[177]=json.dumps(raw)
        _,o=self.step(RECON);self.assertEqual(o['RELEASES'],'HOLD');self.assertIn(k,self.state()[2]['conflicts'])
    def test_stale_cas_and_forward_fallback_preserve_archive(self):
        self.step(ZERO);tip,files=self.x.store.current();_,_,old=read_rb(files)
        _,k=self.start()
        with self.assertRaises(ValueError):save_journal(self.x.store,tip,files,old)
        dispatch(self.x.store,k,self.port,ATTEMPT);self.x.add_first();self.step(LATER);before=self.state()[2]
        self.port.enabled=False;self.x.add_second();_,o=self.step(AFTER)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED','RELEASES':'HOLD'})
        self.assertEqual(self.state()[2],before);self.assertEqual(self.values()['MERGES'],121);self.assertEqual(self.values()['COMMITS'],1374);self.assertEqual(self.values()['RELEASES'],20)
if __name__=='__main__':unittest.main()
