import copy
import json
import tempfile
import unittest
from pathlib import Path

from adapters import Response
from fixture import Mock,A,B,C,D,T0,T1,T2,commit,release
from memory import Blocked
from snapshot_provider import build,decode,encode,sha,semantic,promote_local
from des_snapshot import baseline,release_delta,unique_count

T3='2026-11-24T13:00:00Z'

def sample():
    m=Mock();m.advance();return m

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.raw=build(sample(),T2)
        self.doc=decode(self.raw,sha(self.raw))
    def test_exact_metrics(self):
        self.assertEqual({k:v['value'] for k,v in self.doc['metrics'].items()},
                         {'RELEASES':5,'COMMITS':2,'MERGES':3,'BUILDS':7,'REVISIONS':2,'TEST SESSIONS':None,'PROJECTS':2,'ACTIVITIES':1})
        self.assertEqual(self.doc['metrics']['RELEASES']['delta'],1)
        self.assertTrue(all(s['coverage']=='OBSERVED_NOT_EXHAUSTIVE_HISTORY' for s in self.doc['sources']))
    def test_independent_memory_replay(self):
        self.assertEqual(self.raw,build(sample(),T2))
    def test_duplicate_identity(self):
        self.assertEqual(unique_count([('101','commit',A),('101','commit',A),('102','commit',A)]),2)
        m=sample();m.commits.append(m.commits[-1])
        with self.assertRaises(Blocked):build(m,T2)
    def test_disjoint_required(self):
        with self.assertRaises(Blocked):release_delta({},baseline('demo-release-scope',4),T2)
    def test_wrong_baseline(self):
        b=baseline('demo-release-scope',4);b['scope']='demo-wrong'
        with self.assertRaises(Blocked):release_delta({},b,T2,boundary_proven=True)
    def test_missing_and_zero(self):
        self.assertIsNone(self.doc['metrics']['TEST SESSIONS']['value'])
        m=Mock()
        out=build(m,T0)
        self.assertEqual(decode(out,sha(out))['metrics']['RELEASES']['delta'],0)
        bad=copy.deepcopy(self.doc);bad['metrics']['TEST SESSIONS']['value']=0
        with self.assertRaises(Blocked):decode(encode(bad),sha(encode(bad)))
    def test_release_unqualified(self):
        m=sample();m.releases.append(release(3))
        with self.assertRaises(Blocked):build(m,T2)
    def test_missing_qualified_release(self):
        m=sample();m.releases=[release(1)]
        with self.assertRaises(Blocked):build(m,T2)
    def test_release_timestamp_drift(self):
        m=sample();m.releases[1]['published_at']=T2
        with self.assertRaises(Blocked):build(m,T2)
    def test_integrity(self):
        with self.assertRaises(Blocked):decode(self.raw,b'0'*64)
        with self.assertRaises(Blocked):decode(self.raw+b' ',sha(self.raw))
        altered=self.raw.replace(b'"synthetic":true',b'"synthetic":true,"synthetic":true')
        with self.assertRaises(Blocked):decode(altered,sha(altered))
        bad=copy.deepcopy(self.doc);bad['private_payload']='forbidden'
        with self.assertRaises(Blocked):decode(encode(bad),sha(encode(bad)))
    def test_no_feedback(self):
        m=sample();m.head=D;m.commits=[commit(D,[C]),*m.commits]
        m.runs[1]['run_attempt']=3
        out=build(m,T3)
        self.assertNotEqual(out,self.raw)
        self.assertEqual(semantic(decode(out,sha(out))),semantic(self.doc))
    def test_unqualified_commit(self):
        m=sample();m.head='f'*40;m.commits=[commit(m.head,[C]),*m.commits]
        with self.assertRaises(Blocked):build(m,T3)
    def test_http_failure(self):
        m=sample();m.hook=lambda *a:Response(429,{})
        with self.assertRaises(Blocked):build(m,T2)
    def test_last_good(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'snapshot.json'
            self.assertEqual(promote_local(p,self.raw,sha(self.raw),None),'UPDATED')
            self.assertEqual(promote_local(p,self.raw,sha(self.raw),sha(self.raw)),'NOOP')
            for raw,pin,prev in [(b'bad',sha(b'bad'),sha(self.raw)),(self.raw,'0'*64,sha(self.raw)),(self.raw,sha(self.raw),'0'*64)]:
                with self.assertRaises((ValueError,TypeError)):promote_local(p,raw,pin,prev)
                self.assertEqual(p.read_bytes(),self.raw)
            m=sample();m.head=D;m.commits=[commit(D,[C]),*m.commits]
            maintenance=build(m,T3)
            self.assertEqual(promote_local(p,maintenance,sha(maintenance),sha(self.raw)),'NOOP')
            self.assertEqual(p.read_bytes(),self.raw)
            older=build(Mock(),T0)
            with self.assertRaises(Blocked):promote_local(p,older,sha(older),sha(self.raw))
            self.assertEqual(p.read_bytes(),self.raw)
    def test_previous_run_fixture_as_last_good(self):
        fixture_path=Path(__file__).parent/'fixtures'/'fc08-snapshot.json'
        old=fixture_path.read_bytes()
        pin=(fixture_path.with_suffix('.sha256').read_text().split()[0])
        self.assertEqual(sha(old),pin)
        self.assertEqual(old,self.raw)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'snapshot.json'
            p.write_bytes(old)
            self.assertEqual(promote_local(p,self.raw,sha(self.raw),pin),'NOOP')
            m=sample();m.head=D;m.commits=[commit(D,[C]),*m.commits]
            maintenance=build(m,T3)
            self.assertEqual(promote_local(p,maintenance,sha(maintenance),pin),'NOOP')
            self.assertEqual(p.read_bytes(),old)
    def test_same_cutoff_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'snapshot.json'
            promote_local(p,self.raw,sha(self.raw),None)
            changed=copy.deepcopy(self.doc)
            changed['metrics']['COMMITS']['value']+=1
            raw=encode(changed)
            with self.assertRaises(Blocked):promote_local(p,raw,sha(raw),sha(self.raw))
            self.assertEqual(p.read_bytes(),self.raw)
    def test_update_on_change(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'snapshot.json';old=build(Mock(),T0)
            promote_local(p,old,sha(old),None)
            self.assertEqual(promote_local(p,self.raw,sha(self.raw),sha(old)),'UPDATED')
            self.assertEqual(p.read_bytes(),self.raw)

if __name__=='__main__':unittest.main()
