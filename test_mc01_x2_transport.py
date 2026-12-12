"""Targeted allowlist checks only; no repeated I4 or X1 campaign."""
import json
from pathlib import Path
import unittest
from mc01_x2_transport import X2Rest
from mc01_candidate import DES
from memory import Blocked

class Guard(unittest.TestCase):
    def setUp(self):
        c=json.loads(Path(__file__).with_name('MC01-X2-source-pins.json').read_text())
        self.c=c
        self.t=X2Rest(c['sources'],c['central'],budget=1,api_version='2022-11-28',exchange=lambda *_:None)
    def test_allowed_all(self):
        for r,s in self.c['sources'].items():
            b='/repos/'+s['name']
            self.t._allowed(b+'/git/ref/heads/main',{})
            self.t._allowed(b+'/compare/'+s['base']+'...'+s['merge'],{'per_page':100,'page':1})
            if r!=DES:
                self.t._allowed(b+'/git/commits/'+s['head'],{})
                self.t._allowed(b+'/actions/workflows/'+str(s['workflow'])+'/runs',{'event':'pull_request_target','page':1,'per_page':100})
                self.t._allowed(b+'/contents/.des/attribution/mandates/pr-'+str(s['pr'])+'.json',{'ref':s['head']})
    def test_denied_before_wire(self):
        s=self.c['sources']['1366402920'];b='/repos/'+s['name']
        paths=[('/repos/BeerBelgio/DataBrag/git/ref/heads/main',{}),
               (b+'/contents/.github/workflows/mc01-attribution.yml',{'ref':'main'}),
               (b+'/contents/.des/attribution/mandates/pr-999.json',{'ref':s['head']}),
               (b+'/actions/workflows/999/runs',{'event':'pull_request_target'}),
               (b+'/git/trees/'+s['head'],{'recursive':1}),
               (b+'/contents/../README.md',{'ref':s['head']}),
               (b+'/git/ref/heads/storage',{}),
               (b+'/contents/.github/workflows/mc01-attribution.yml',{'ref':s['head'],'page':1})]
        for p,q in paths:
            with self.subTest(p=p,q=q):
                with self.assertRaises((ValueError,Blocked)):
                    self.t.get(p,q)
        self.assertEqual(self.t.requests,0)

if __name__=='__main__':unittest.main()
