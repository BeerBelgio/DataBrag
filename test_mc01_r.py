"""MC01-R: new qualification cases. All upstream records are synthetic."""
from copy import deepcopy
import hashlib
import json
import unittest
from types import SimpleNamespace
from mc01_candidate import OWNER,SOURCES,DES,pin,group,Blocked
from mc01_adapters import LOCATORS
from mc01_release_custody import (empty,collect,archive_for_projection,ArchivedProofs,
                                 preserve,validate,TRUST,SOURCE_CALLER,SOURCE_CODE)
from mc01_r_state import read_r,cycle
from mc01_i4_state import read_i4
from mc01_prospective import release_boundary
from test_mc01_i4_actual import Actual
from test_mc01_i3_prepare import AFTER,RECON
from test_recovery_operational import AT,LATER
from fixture import A,B,release
from adapters import Response
from mc01_release_transport import ReleaseRest

R='1383674086'; CENTRAL='e'*40; RAW=b'trusted synthetic reusable bytes'; HASH=hashlib.sha256(RAW).hexdigest()
ZERO='2026-12-10T00:05:00Z'; PUBLISHED='2026-12-10T00:10:00Z'; CREATED='2026-12-10T00:11:00Z'; FINISH='2026-12-10T00:12:00Z'
JOB='recovery / Record original release event'

def cfg(r):
    t=dict(schema=TRUST,repository=r,workflow_id=42,caller=SOURCE_CALLER,central_sha=CENTRAL,
           verifier=HASH,start=AT,job_name=JOB)
    return t,pin(t)

def receipt(r,rel=2,run=77,tag='v2',target=B):
    return json.dumps(dict(repository=r,actor=OWNER,release=rel,tag=tag,target=target,at=PUBLISHED,run=run),sort_keys=True)

def native_run(r,n=77):
    return dict(id=n,workflow_id=42,path=SOURCE_CALLER,event='release',run_attempt=1,status='completed',conclusion='failure',
                repository={'id':int(r)},head_repository={'id':int(r)},actor={'id':OWNER},triggering_actor={'id':OWNER},
                head_sha=B,created_at=CREATED,referenced_workflows=[dict(sha=CENTRAL,path='BeerBelgio/Digital-EcoSystem/'+SOURCE_CODE+'@'+CENTRAL)])

def job(n=77):
    return dict(id=n+100,run_id=n,name=JOB,head_sha=B,conclusion='success',started_at=CREATED,completed_at=FINISH)

class Proofs:
    pin=CENTRAL
    def __init__(self):self.logs={}
    def read_blob(self,sha,path):return RAW if (sha,path)==(CENTRAL,SOURCE_CODE) else None
    def jobs(self,a,r):return [job(r['id'])]
    def read_receipt(self,a,j,label):return self.logs.get(j)

class Peer:
    def __init__(self,r=R):
        self.repo=r;self.name=LOCATORS[r];self.base='/repos/'+self.name;self.rows=[];self.live={};self.tag=B;self.tip=B;self.total=None
    def guard(self):return dict(id=self.repo,payload=dict(full_name=self.name,private=False,archived=False,default_branch='main'))
    def head(self):return self.tip
    def stable(self,fn):
        a,b=fn(),fn()
        if a!=b:raise Blocked('drift')
        return a
    def pages(self,path,**kw):return deepcopy(self.rows),dict(total_count=len(self.rows) if self.total is None else self.total)
    def get(self,path,**kw):
        if '/git/ref/tags/' in path:return Response(200,dict(ref='refs/tags/'+path.rsplit('/',1)[1],object=dict(type='commit',sha=self.tag)))
        if '/compare/' in path:return Response(200,dict(status='ahead',behind_by=0,base_commit={'sha':self.tag},merge_base_commit={'sha':self.tag}))
        return Response(200,deepcopy(self.live[path.rsplit('/',1)[1]]))
    def add(self,n=77):
        row=native_run(self.repo,n);self.rows.append(row);self.live[str(n)]=row

def projection_args(r=R):
    scope=dict(repository=r,kind='release',represented=[],review=[],transition=[group(r,'release','old')])
    boot=dict(repository=r,head=B,tags=['old'],releases=[dict(id='1',tag='old')])
    return scope,pin(scope),boot,['1']

def oracle(r,scope_pin,head,at,events):
    o=dict(schema='mc01-r-synthetic-closure/1',scope='ISOLATED_ONLY',repository=r,boundary=scope_pin,head=head,start=AT,at=at,events=events)
    return o,pin(o)

class Custody(unittest.TestCase):
    def setUp(self):
        self.a=Peer();self.p=Proofs();self.t,self.tp=cfg(R)
    def scan(self,old=None,at=LATER):return collect(self.a,self.t,self.tp,self.p,empty() if old is None else old,at)
    def add(self):
        self.a.add();self.p.logs[177]=receipt(R)
    def close(self,c,s,events):
        scope,bp,boot,denied=projection_args();o,op=oracle(R,bp,s['head'],s['at'],events)
        return archive_for_projection(c,s,scope,bp,boot,denied,AT,s['at'],oracle=o,oracle_pin=op)
    def test_no_events_not_technical_closure(self):
        c,s=self.scan();scope,bp,boot,denied=projection_args()
        self.assertEqual(s['coverage'],'HOLD_NO_INDEPENDENT_CLOSURE')
        with self.assertRaises(Blocked):archive_for_projection(c,s,scope,bp,boot,denied,AT,LATER)
        self.assertEqual(self.close(c,s,[])[0]['events'],[])
    def test_joint_loss_indistinguishable_and_oracle_holds(self):
        # The complete independent fixture knows a publication was lost, while REST is empty.
        c,s=self.scan()
        with self.assertRaises(Blocked):self.close(c,s,[dict(id='2',tag='v2',target=B,at=PUBLISHED)])
    def test_lost_notice_failed_notify_still_custodied(self):
        self.add();c,s=self.scan()
        self.assertEqual(s['unresolved'],[]);self.assertEqual(len(c['records']),1)
        self.assertEqual(c['records'][R+'/77']['source']['receipt'],receipt(R))
        self.assertEqual(self.close(c,s,[dict(id='2',tag='v2',target=B,at=PUBLISHED)])[0]['events'][0]['id'],'2')
        self.assertEqual(self.scan(c)[0],c)
    def test_retention_reuses_original_and_current_tag(self):
        self.add();c,_=self.scan();self.p.logs.clear();self.a.rows.clear();self.a.live.clear()
        later,s=self.scan(c,AFTER);self.assertEqual(later,c)
        provider=ArchivedProofs(self.p,c);row=release(2,published_at=PUBLISHED)
        self.assertEqual(provider.publication(self.a,row,B)['source'],c['records'][R+'/77']['source'])
        self.a.tag=A
        self.assertIsNone(provider.publication(self.a,row,B))
    def test_missing_before_custody_cannot_disappear(self):
        self.a.add();c,s=self.scan();self.assertEqual(s['unresolved'],[R+'/77'])
        self.a.rows.clear();c,s=self.scan(c,AFTER)
        self.assertEqual(s['unresolved'],[R+'/77'])
        with self.assertRaises(Blocked):self.close(c,s,[])
    def test_original_drift_is_durable(self):
        self.add();c,_=self.scan();self.p.logs[177]=receipt(R,tag='changed')
        d,s=self.scan(c);self.assertEqual(d['records'],c['records']);self.assertIn(R+'/77',d['conflicts'])
        self.a.rows.clear();d,s=self.scan(d,AFTER);self.assertTrue(s['unresolved'])
    def test_duplicate_release_id_or_tag_holds(self):
        self.add();self.a.add(78);self.p.logs[178]=receipt(R,run=78,rel=3,tag='v2')
        c,s=self.scan();self.assertEqual(len(c['records']),2)
        with self.assertRaises(Blocked):self.close(c,s,[])
    def test_old_tag_new_id_holds(self):
        self.a.add();self.p.logs[177]=receipt(R,tag='old')
        c,s=self.scan()
        with self.assertRaises(Blocked):self.close(c,s,[])
    def test_preexisting_draft_kept_out_of_delta(self):
        self.a.add();self.p.logs[177]=receipt(R,rel=1,tag='old')
        c,s=self.scan();self.assertEqual(len(c['records']),1);self.assertEqual(self.close(c,s,[])[0]['events'],[])
    def test_wrong_trust_actor_and_truncated_scan(self):
        self.add();self.a.live['77']['actor']={'id':1};c,s=self.scan();self.assertTrue(s['unresolved']);self.assertFalse(c['records'])
        self.a.total=3
        with self.assertRaises(Blocked):self.scan()
    def test_original_attempt_not_rerun(self):
        self.add();first=deepcopy(self.a.live['77']);self.a.live['77']['run_attempt']=2
        old=self.a.get
        def get(path,**kw):
            if path.endswith('/attempts/1'):return Response(200,first)
            return old(path,**kw)
        self.a.get=get
        c,s=self.scan();self.assertEqual(c['records'][R+'/77']['source']['github']['attempt'],1)
    def test_narrow_transport_interval(self):
        r=ReleaseRest([LOCATORS[R]],budget=3,api_version='2022-11-28',exchange=lambda *_:None)
        path='/repos/'+LOCATORS[R]+'/actions/workflows/42/runs'
        q=dict(event='release',created=AT+'..'+LATER,page=1,per_page=100)
        r._allowed(path,q)
        for p,v in [(path.replace('/workflows/42',''),q),(path,dict(q,event='push')),(path,dict(q,created=LATER+'..'+AT)),(path,dict(q,created='garbage'))]:
            with self.assertRaises(ValueError):r._allowed(p,v)
    def test_archive_loss_rejected(self):
        self.add();c,_=self.scan()
        with self.assertRaises(Blocked):preserve(c,empty())

class Integration(unittest.TestCase):
    def setUp(self):
        # Reuse actual I4 fixture setup, not its accepted test execution.
        a=Actual('test_prepare_rotation_and_expiry_isolation');a.setUp();self.addCleanup(a.doCleanups)
        self.a=a;self.x=a.x;self.providers={r:Proofs() for r in SOURCES};self.configs={r:cfg(r) for r in SOURCES};self.runrows={r:[] for r in SOURCES}
        self.boundary=a.boundaries['RELEASES'];self.boots=a.bootstraps
        for r in SOURCES:
            peer=self.x.f.peer.items[LOCATORS[r]];oldhook=peer.hook
            def hook(m,path,q,r=r,oldhook=oldhook):
                if path=='/repos/demo/project/actions/runs' and q.get('event')=='release':
                    rows=self.runrows[r];return Response(200,dict(total_count=len(rows),workflow_runs=deepcopy(rows)))
                if path.startswith('/repos/demo/project/actions/runs/'):
                    n=int(path.rsplit('/',1)[1]);return Response(200,next(x for x in self.runrows[r] if x['id']==n))
                if path.startswith('/repos/demo/project/releases/'):
                    n=int(path.rsplit('/',1)[1]);return Response(200,next(x for x in m.releases if x['id']==n))
                if path.startswith('/repos/demo/project/git/ref/tags/'):
                    return Response(200,dict(ref='refs/tags/'+path.rsplit('/',1)[1],object=dict(type='commit',sha=B)))
                return oldhook(m,path,q) if oldhook else None
            peer.hook=hook
        self.en={r:(e:=dict(self.x.enroll[r][0],operations=['release'],authority=a.root,boundary=self.boundary[1],verifier=HASH),pin(e)) for r in SOURCES}
        self.grant=dict(schema='mc01-prospective-authority-candidate/1',scope='ISOLATED_ONLY',start=AT,expires='2027-01-09T16:47:24Z',legacy=a.legacy,boundaries={'RELEASES':self.boundary[1]},authority_root=a.root,enrollments={'RELEASES':{r:ep for r,(_,ep) in self.en.items()}})
    def state(self):
        inner,c=read_r(self.x.store.current()[1]);return read_i4(inner),c
    def step(self,at,*,complete=False,events=None):
        x=self.x;state,_=self.state();initial={'RELEASES':self.boundary} if state[4]['lanes']['RELEASES']['sealed'] is None else {}
        oracle_inputs={}
        if complete:
            for r in SOURCES:
                head=x.f.peer.items[LOCATORS[r]].head
                oracle_inputs[r]=oracle(r,self.boundary[1],head,at,(events or {}).get(r,[]))
        return cycle(x.store,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),None,x.f.catalog,at,{},
            candidate=self.grant,candidate_pin=pin(self.grant),boundaries=initial,standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow,
            source_configs=self.configs,providers=self.providers,release_boundary=self.boundary,bootstraps=self.boots,enrollments=self.en,release_transport=ReleaseRest(list(x.f.peer.items),budget=240,api_version='2022-11-28',exchange=x.f.peer.exchange),
            original_providers={pin(e):self.providers[r] for r,(e,_) in self.en.items()},oracles=oracle_inputs)
    def publish(self):
        self.runrows[R]=[native_run(R)];self.providers[R].logs[177]=receipt(R)
        self.x.f.peer.items[LOCATORS[R]].releases.append(release(2,published_at=PUBLISHED))
    def test_actual_prepare_custody_hold_zero_increment_retention_replay(self):
        # First boundary/zero requires independent SYNTHETIC event oracle.
        h0,o0,_=self.step(ZERO,complete=True);s,c=self.state()
        self.assertEqual(o0['RELEASES'],'QUALIFIED_ISOLATED');self.assertEqual(s[3]['metrics']['RELEASES']['delta'],0)
        self.publish();self.x.add_first()
        h1,o1,_=self.step(LATER);s,c=self.state()
        self.assertEqual(o1['RELEASES'],'HOLD');self.assertEqual(s[3]['metrics']['MERGES']['value'],120);self.assertEqual(s[3]['metrics']['RELEASES']['value'],19);self.assertEqual(len(c['records']),1)
        # Entire run/log gone after successful custody; current release still exists.
        self.runrows[R]=[];self.providers[R].logs.clear()
        events={R:[dict(id='2',tag='v2',target=B,at=PUBLISHED)]}
        h2,o2,_=self.step(AFTER,complete=True,events=events);s2,c2=self.state()
        self.assertEqual(o2['RELEASES'],'QUALIFIED_ISOLATED');self.assertEqual(s2[3]['metrics']['RELEASES']['value'],20)
        self.assertEqual(c2,c);self.assertNotEqual(h1,h2)
        self.assertEqual(self.step(AFTER,complete=True,events=events)[0],h2)
        self.x.f.peer.items[LOCATORS[R]].releases.pop()
        h3,o3,_=self.step(RECON,complete=True,events=events);s3,c3=self.state()
        self.assertEqual(o3['RELEASES'],'HOLD');self.assertEqual(s3[3]['metrics']['RELEASES']['value'],20)
        self.assertEqual(s3[0]['credits']['RELEASES'],s2[0]['credits']['RELEASES']);self.assertEqual(c3,c2)
        self.assertEqual(s3[4]['lanes']['RELEASES'],s2[4]['lanes']['RELEASES'])

if __name__=='__main__':unittest.main()
