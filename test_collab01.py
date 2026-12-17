"""Negative/positive seams for the qualitative-only candidate."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from adapters import Response
from memory import Blocked
from snapshot_provider import encode, sha
from collab01 import authority, inspect, scan, external, facts, preview, OWNER
from recovery_operational import store_provenance

R='1383674086'; H='1'*40; M='2'*40
AT='2026-12-17T09:18:00Z'; OLD='2026-12-01T11:34:29Z'; START='2026-12-17T09:00:00Z'
PR=dict(id=42,number=16,state='closed',draft=False,merged=True,merged_at=OLD,merge_commit_sha=M,
        base={'ref':'main','repo':{'id':int(R)}},head={'sha':H,'repo':{'id':88}},
        user={'id':99,'type':'User'},merged_by={'id':OWNER})
HIST=dict(repository=R,pr='42',number=16,head=H,merge=M,fork='88',merged_at=OLD)
G=dict(schema='des-collab01-isolated/1',scope='ISOLATED_NO_CREDIT',owner=OWNER,
       valid_from=START,expires='2027-01-09T16:47:24Z',prospective_since=START,sources=[R],historical=[HIST])

class Fake:
    repo=R; base='/repos/BeerBelgio/index-html'
    def __init__(self,row=PR,reachable=True):
        self.row=deepcopy(row);self.reachable=reachable;self.reads=0
    def get(self,path,**kwargs):
        if '/compare/' in path:
            return Response(200,dict(base_commit={'sha':M},merge_base_commit={'sha':M},
                   status='ahead' if self.reachable else 'diverged',behind_by=0 if self.reachable else 1))
        self.reads+=1;return Response(200,deepcopy(self.row))
    def pages(self,*args,**kwargs):return [dict(self.row,updated_at=AT)],None
    def stable(self,read):
        a,b=read(),read();assert a==b;return a

class Collaboration(unittest.TestCase):
    def grant(self,g=G,at=AT):
        raw=encode(g);return authority(raw,sha(raw),at)
    def test_isolated_scope(self):
        self.assertEqual(self.grant(),G)
        for k,v in [('scope','PRODUCTIVE'),('owner',9),('sources',['1478953693']),('expires',START)]:
            with self.subTest(k=k),self.assertRaises(Blocked):self.grant(dict(G,**{k:v}))
    def test_historical_and_replay(self):
        row=inspect(Fake(),16,H,AT,historical=HIST);self.assertEqual(row['execution'],'EXTERNAL')
        records={'collaboration':{}}
        store_provenance(records,row);store_provenance(records,row)
        self.assertEqual(len(records['collaboration']),1)
    def test_no_historical_drift(self):
        for k,v in [('head','3'*40),('pr','43'),('merge','4'*40),('fork','89'),('merged_at',START)]:
            with self.subTest(k=k),self.assertRaises(Blocked):inspect(Fake(),16,H,AT,historical=dict(HIST,**{k:v}))
    def test_unreachable(self):
        with self.assertRaises(Blocked):inspect(Fake(reachable=False),16,H,AT,historical=HIST)
    def test_prospective(self):
        self.assertEqual(scan(Fake(),H,START,AT),[])
        row=dict(PR,merged_at=AT)
        self.assertEqual(len(scan(Fake(row),H,START,AT)),1)
        self.assertEqual(scan(Fake(dict(row,user={'id':OWNER,'type':'User'})),H,START,AT),[])
        self.assertEqual(scan(Fake(dict(row,user={'id':99,'type':'Bot'})),H,START,AT),[])
        self.assertEqual(scan(Fake(dict(row,merged_by={'id':123})),H,START,AT),[])
    def test_ambiguity_no_signal(self):
        for updates in [dict(merged=False),dict(draft=True),dict(head={'sha':H,'repo':None}),
                        dict(head={'sha':H,'repo':{'id':int(R)}}),dict(user={'id':OWNER,'type':'User'}),
                        dict(user={'id':99,'type':'Bot'}),dict(merged_by={'id':123})]:
            with self.subTest(updates=updates):self.assertFalse(external(facts(dict(PR,**updates))))
    def test_detail_drift(self):
        class Drift(Fake):
            def get(self,path,**kw):
                r=super().get(path,**kw)
                if self.reads==2:r.body['head']['sha']='3'*40
                return r
        with self.assertRaises(Blocked):inspect(Drift(),16,H,AT,historical=HIST)
    def test_digest_drift(self):
        with self.assertRaises(Blocked):authority(encode(G),'0'*64,AT)
    def test_duplicate_grant(self):
        with self.assertRaises(Blocked):self.grant(dict(G,historical=[HIST,HIST]))
