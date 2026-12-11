"""Offline replay of independently read public DES #21/#22 objects.

The fixture's proofs.merge is a replay of the previously qualified AG03 path,
not execution of that verifier or an independently activated MC01 authority.
"""
import copy
import hashlib
import json
from types import SimpleNamespace
import unittest
from mc01_candidate import *
from mc01_adapters import acquire_graph, acquire_des_pr, commit_coverage

START='8b2368ad4daa9e265b2509c49bbbbf5a631ef13a'
B1=['efe15f440ec07085e5e4f60e737f71870adffe95','e11a535d3d95a3d4a8c5b2dcfbbc724f8d7b2543','a830176e1fc0c4c49833c9b9459028948028e506','75ca102d00bfa841844b619fd44087fc33460ff6']
M1='87f7ae54bc818a401569dae22df1d996f673f1e5'
B2=['e1d49d49dafa991836dfd0b29c5972a4e645ff4f','490171488b2aebf062d54c99516f1906fc774309','9266f92cde904b44be4cb2ba0a81b40ce0035b44']
M2='c6d31f9f5afc618ddbc89ad37e6c71dafb6d3595'
POLICY='778511bc77b92baea4164d6165a3554b9a784718ce5bbf71329ac40c97a8a145'
VERIFIER='feb0c7b13eca6d563f24fececef97799abb8fbe5ad88244ba264602b408451b7'
TIMES={21:'2026-12-11T09:08:02Z',22:'2026-12-11T09:34:47Z'}
OBS1='2026-12-11T09:08:21Z';OBS2='2026-12-11T09:35:16Z'
# Counterfactual shadow-only enrollment. NEVER an authority from production.
E=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=DES,operations=['commit'],policy=POLICY,verifier=VERIFIER,
       boundary=pin(['synthetic-boundary',START]),authority=pin('synthetic-no-credit'),start='2026-12-11T09:00:00Z',expires='2026-12-12T00:00:00Z')

def material(number):
    n=number; first=n==21; base,branch,merge=(START,B1,M1) if first else (M1,B2,M2)
    manifest=dict(schema='DES_ATTRIBUTION_V1',repository_id=int(DES),pull_request=n,
                  mandate_ref='DES-MO01-CONSOLIDATION-20261211' if first else 'DES-BRIDGE-009-CLOSURE-20261211',
                  executor_role='OWNER_DELEGATED',executors=['Echo'],collaboration='NONE_DECLARED',acceptance='OWNER_AUTHENTICATED_MERGE',scope='EXACT_PR_HEAD')
    raw=(json.dumps(manifest,indent=2)+'\n').encode()
    mh='6fffe9303bcee582d8a82765269e25e0e6f0d831d9f37ed30e34f133f2766a3f' if first else 'fad3fcc862c2de03ea55f500f62e63073f5211612c221c74f915c7c30415cae4'
    assert hashlib.sha256(raw).hexdigest()==mh
    receipt=dict(actor_id=OWNER,base=base,credit_authorized=False,event='pull_request_target',head=branch[-1],manifest_sha256=mh,
        policy='DES_ATTRIBUTION_1_0',policy_sha256=POLICY,probe_sha256='dcadaeb6192174748281162953243518da88b1956f15704c9d0bfa688bd3b68d',
        pull_request=n,repository_id=int(DES),run_attempt=1,run_id=48751038159 if first else 48755273283,
        schema='DES_ATTRIBUTION_V1',scope='AG03_PREMERGE_EVIDENCE_V1',status='PASS',verifier_sha256=VERIFIER,workflow_sha=base,
        workflow_sha256='b5f8f7beea370fac940dab2549803a7df0754120f434bf7a059a2bf961dba740')
    receipt=json.dumps(receipt,sort_keys=True)
    assert hashlib.sha256(receipt.encode()).hexdigest()==('4b16ba4911b78cea28f40ef466e65b4fff31ff7e4dc7619ad03de5a89f72fddd' if first else '63f10f171d5abba28ca84b0416e1058ccc20e6bfb0c57426a6f0be8b1e8d0b7a')
    pr=dict(id=5771931361 if first else 5772315258,commits=len(branch),user={'id':OWNER},base={'sha':base,'repo':{'id':int(DES)}},head={'sha':branch[-1],'repo':{'id':int(DES)}})
    m=dict(number=n,repository=DES,pr=pr['id'],base=base,head=branch[-1],merge=merge,actor=OWNER,execution='OWNER_DELEGATED',at=TIMES[n],
           probe={'completed_at':'2026-12-11T09:07:17Z' if first else '2026-12-11T09:34:04Z'})
    return raw,pr,dict(merge=m,receipt=receipt)

class Peer:
    repo=DES;name='BeerBelgio/Digital-EcoSystem';base='/repos/'+name
    def __init__(self, tip=M1):
        self.tip=tip;self.rows={};self.truncated=False;self.mutate=False;self.mixed=False
        for base,branch,merge in [(START,B1,M1),(M1,B2,M2)]:
            prev=base
            for sha in branch:
                self.rows[sha]=[prev];prev=sha
            self.rows[merge]=[base,branch[-1]]
    def guard(self):return dict(id=DES,payload=dict(full_name=self.name,private=False,archived=False,default_branch='main'))
    def head(self):return self.tip
    def commit(self,sha):
        return dict(sha=sha,parents=[dict(sha=x) for x in self.rows[sha]],author=dict(id=OWNER,type='User'),committer=dict(id=OWNER,type='User'),
                    commit=dict(message='Co-authored-by: other' if self.mixed and sha==B2[0] else 'fixture; public identity metadata',verification=dict(verified=False,reason='unsigned',signature=None)))
    def pages(self,path,**kw):
        if '/compare/' in path:
            ids=B1+[M1]+(B2+[M2] if self.tip==M2 else [])
            m=dict(base_commit={'sha':START},merge_base_commit={'sha':START},status='ahead',behind_by=0,ahead_by=len(ids),total_commits=len(ids))
            return [self.commit(k) for k in (ids[:-1] if self.truncated else ids)],m
        n=int(path.split('/')[-2]);ids=B1 if n==21 else B2
        return [self.commit(k) for k in (ids[:-1] if self.truncated else ids)],None
    def get(self,path,**kw):
        if '/pulls/' in path: return SimpleNamespace(body=material(int(path.split('/')[-1]))[1])
        sha=path.split('/')[-1]; c=self.commit(sha)
        if self.mutate:c['parents']=[{'sha':'0'*40}]
        return SimpleNamespace(body=c)

class ReplayProofs:
    missing=False
    def merge(self,adapter,pr,main):
        if self.missing:return None
        return material(21 if pr['id']==5771931361 else 22)[2]
    def read_blob(self,head,path):return material(21 if head==B1[-1] else 22)[0]

class Acquisitions(unittest.TestCase):
    def test_real_input_successors(self):
        a=Peer();proofs=ReplayProofs();g1=acquire_graph(a,START)
        first,origin=acquire_des_pr(a,g1,21,proofs,E,pin(E),OBS1)
        self.assertEqual(len(first),5)
        a.tip=M2;g2=acquire_graph(a,START)
        first_again,origin_again=acquire_des_pr(a,g2,21,proofs,E,pin(E),OBS1)
        self.assertEqual(encode(first),encode(first_again));self.assertEqual(encode(origin),encode(origin_again))
        second,_=acquire_des_pr(a,g2,22,proofs,E,pin(E),OBS2)
        self.assertEqual(len(second),4);self.assertFalse(set(first)&set(second))
        cov=commit_coverage(g2,dict(repository=DES,kind='commit',start=START),E['boundary'],first_again|second,{},OBS2)
        self.assertEqual(len(cov['rows']),9)
        self.assertEqual(len(g2.first),2)
    def test_missing_proof(self):
        a=Peer();p=ReplayProofs();p.missing=True;g=acquire_graph(a,START)
        with self.assertRaises(Blocked):acquire_des_pr(a,g,21,p,E,pin(E),OBS1)
    def test_incomplete_compare(self):
        a=Peer();a.truncated=True
        with self.assertRaises(Blocked):acquire_graph(a,START)
    def test_mutated_object(self):
        a=Peer();a.mutate=True
        with self.assertRaises(Blocked):acquire_graph(a,START)
    def test_missing_pr_member(self):
        a=Peer();g=acquire_graph(a,START);a.truncated=True
        with self.assertRaises(Blocked):acquire_des_pr(a,g,21,ReplayProofs(),E,pin(E),OBS1)
    def test_mixed_pr(self):
        a=Peer(M2);g=acquire_graph(a,START);a.mixed=True
        with self.assertRaises(Blocked):acquire_des_pr(a,g,22,ReplayProofs(),E,pin(E),OBS2)
    def test_missing_domain_member(self):
        a=Peer();g=acquire_graph(a,START)
        with self.assertRaises(Blocked):commit_coverage(g,dict(repository=DES,kind='commit',start=START),E['boundary'],{}, {},OBS1)

if __name__=='__main__':unittest.main()
