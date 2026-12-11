from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import hashlib,json,unittest
from mc01_candidate import Graph,pin,Blocked,qualify_pr
from mc01_crossrepo import acquire_crossrepo_pr,CrossRepoProofs,ReadAPI,PROBE,POLICY,REUSABLE
from mc01_probe import CALLER,MANIFEST,inventory,encode,OWNER
from test_mc01_probe_i4 import Fake,A,B,R,declaration,obj
C='c'*40;D='d'*40;REF='e'*40;NOW='2026-12-11T12:00:00Z';BEFORE='2026-12-11T11:30:00Z';START='2026-12-11T11:00:00Z';EXP='2027-01-09T16:47:24Z'
ROOT=Path(__file__).parents[1];r=str(R)
class Peer(Fake):
    repo=r;name='BeerBelgio/index-html'
    def __init__(self,tip=C):super().__init__();self.tip=tip;self.actor=OWNER;self.ref=REF;self.receipt=None;self.caller=b'fixture caller';self.post=True
    def guard(self):return dict(id=r,payload=dict(full_name=self.name,private=False,archived=False,default_branch='main'))
    def head(self):return self.tip
    def stable(self,read):return read()
    def get(self,path,**query):
        if path.endswith('/pulls/7'):
            x,_=super().get(path);x.update(state='closed',merged=True,merged_by={'id':OWNER},merged_at=NOW,merge_commit_sha=C)
        elif path.endswith('/git/ref/heads/main'):x={'object':{'sha':self.tip}}
        elif path.endswith('/commits/'+C):x=dict(sha=C,parents=[{'sha':A},{'sha':B}],commit={'verification':{'verified':True,'reason':'valid'}},committer={'login':'web-flow'})
        else:x,_=super().get(path)
        return SimpleNamespace(body=x,link='')
    def pages(self,path,envelope=None,key='sha',**kw):
        if '/actions/workflows/' in path:return [dict(id=8,path=CALLER,workflow_id=9,event='pull_request_target',run_attempt=1,conclusion='success',repository={'id':R},head_repository={'id':R},actor={'id':self.actor},triggering_actor={'id':self.actor},run_started_at=BEFORE,referenced_workflows=[dict(sha=self.ref,path='BeerBelgio/Digital-EcoSystem/'+REUSABLE+'@'+self.ref)],head_sha=B)],{}
        if '/attempts/1/jobs' in path:return [dict(id=10,name='probe / probe',conclusion='success',run_id=8,head_sha=B,started_at=BEFORE,completed_at=BEFORE)],{}
        return super().pages(path,envelope,key)
    def graph(self):
        d=dict(repository=r,start=A,tip=self.tip,known=[A],rows={B:[A],C:[A,B]}|({D:[C]} if self.tip==D else {}));return Graph(d,pin(d))
    def blob(self,ref,path):return self.caller if path==CALLER else declaration()
    def setup_proof(self):
        data={PROBE:Path(__import__('mc01_probe').__file__).read_bytes(),POLICY:(ROOT/'producer/MC01-POLICY.md').read_bytes(),REUSABLE:(ROOT/'producer/mc01-attribution-v1.yml').read_bytes()};h=lambda x:hashlib.sha256(x).hexdigest()
        self.trust=dict(repository=r,authority=pin('test authority'),boundary=pin('test boundary'),central_ref=REF,policy=h(data[POLICY]),verifier=h(data[PROBE]),reusable=h(data[REUSABLE]),caller=h(self.caller),workflow_id=9)
        self.enrollment=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=self.trust['policy'],verifier=self.trust['verifier'],authority=self.trust['authority'],boundary=self.trust['boundary'],start=START,expires=EXP)
        p=inventory(ReadAPI(self),7,A,B,postmerge=True)
        self.receipt=json.dumps(dict(p,trusted_ref=REF,reusable_sha256=self.trust['reusable'],schema='MC01_CROSS_REPO_RECEIPT_V1',scope='PREMERGE_EXACT_INVENTORY',status='PASS',credit_authorized=False,actor_id=OWNER,run_id=8,run_attempt=1,caller_sha256=self.trust['caller'],verifier_sha256=self.trust['verifier'],policy_sha256=self.trust['policy']))
        return CrossRepoProofs(self.trust,pin(self.trust),lambda ref,path:data[path],lambda a,j,l:self.receipt)
class Consumer(unittest.TestCase):
    def setUp(self):
        self.p=Peer();self.patch1=patch.object(ReadAPI,'blob',lambda api,ref,path:api.adapter.blob(ref,path));self.patch2=patch.object(ReadAPI,'tree_entries',lambda api,ref,path:api.adapter.tree_entries(ref,path));self.patch1.start();self.patch2.start();self.addCleanup(self.patch1.stop);self.addCleanup(self.patch2.stop);self.proofs=self.p.setup_proof()
    def acquire(self):return acquire_crossrepo_pr(self.p,self.p.graph(),7,self.proofs,self.p.enrollment,pin(self.p.enrollment),NOW)
    def test_original_and_advancing_graph(self):
        q,a=self.acquire();self.assertEqual(set(q),{B,C});self.assertEqual(q[B]['role'],'OWNER_DELEGATED');self.assertEqual(q[C]['role'],'OWNER');self.p.tip=D;self.assertEqual(self.acquire(),(q,a))
    def test_wrong_actor(self):
        self.p.actor=42
        with self.assertRaises(Blocked):self.acquire()
    def test_missing_receipt(self):
        self.p.receipt=None
        with self.assertRaises(Blocked):self.acquire()
    def test_reusable_pin(self):
        self.p.ref='f'*40
        with self.assertRaises(Blocked):self.acquire()
    def test_receipt_mutation(self):
        self.p.receipt=json.dumps(dict(json.loads(self.p.receipt),credit_authorized=True))
        with self.assertRaises(Blocked):self.acquire()
