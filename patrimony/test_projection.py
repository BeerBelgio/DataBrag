import os
import unittest
import json
from pathlib import Path
from copy import deepcopy
from projection import project, read, sha, GAUGES, LABELS, encode
HERE=Path(__file__).parent

class Projection(unittest.TestCase):
    def setUp(self):
        self.raw=Path(os.environ['PATRIMONY_LEGACY']).read_bytes()
        self.a=json.loads((HERE/'r3-aggregate.json').read_text())
        self.pin=sha(self.raw)
        self.assertEqual(self.pin,'f04ec110540309dff93d9f374d72bba109f31cac9fc7118ec66848939a94b45f')
    def make(self,a=None): return project(self.raw,self.pin,a or self.a)
    def test_exact(self):
        p=self.make(); d=read(p,sha(p))
        self.assertEqual(d['legacy'].encode(),self.raw)
        self.assertEqual(set(d['metrics']),set(LABELS))
        for k in set(LABELS)-set(GAUGES): self.assertEqual(d['metrics'][k],json.loads(self.raw)['metrics'][k])
        self.assertEqual([d['metrics'][k]['value'] for k in GAUGES],[623,97109,361])
        self.assertEqual(p,self.make())
    def test_decline_zero(self):
        a=deepcopy(self.a)
        for group in a['detail'].values():
            for k in group: group[k]=0
        a['metrics']={k:0 for k in GAUGES}
        p=self.make(a); self.assertTrue(all(read(p,sha(p))['metrics'][k]['value']==0 for k in GAUGES))
    def test_fail_closed(self):
        for key,val in [('coverage',8),('replay','FAIL'),('policy_sha256','0'*64),('private_path','secret')]:
            a=deepcopy(self.a); a[key]=val
            with self.assertRaises(ValueError): self.make(a)
        a=deepcopy(self.a);a['metrics']['LOC']+=1
        with self.assertRaises(ValueError): self.make(a)
    def test_tamper(self):
        p=self.make(); d=json.loads(p); d['metrics']['RELEASES']['value']+=1
        b=encode(d)
        with self.assertRaises(ValueError): read(b,sha(b))
        with self.assertRaises(ValueError): read(p,'0'*64)

if __name__=='__main__': unittest.main()
