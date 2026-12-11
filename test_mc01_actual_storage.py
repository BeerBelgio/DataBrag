"""Actual Recovery codec and local GitFiles CAS on exact public checkpoints.

The legacy prepared states are historical readbacks, not new executions of
prepare. MC01 coverage/enrollment are counterfactual test fixtures. No actual
metric qualification or external writes. Run only with exact fixture dirs.
"""
import os
import tempfile
from pathlib import Path
import unittest
from mc01_candidate import Graph,pin,encode
from mc01_adapters import commit_coverage
from mc01_recovery import RecoveryCodec,read_versioned,isolated_cycle,STATE,SNAPSHOT
from test_mc01_adapters import Peer,START,M1,M2,OBS1,OBS2,DES
from test_mc01_storage import plan

@unittest.skipUnless(os.environ.get('MC01_CHECKPOINTS'),'exact public checkpoint fixtures required')
class ActualStorage(unittest.TestCase):
    def setUp(self):
        from recovery_git import GitFiles
        from test_recovery_operational import bare
        from snapshot_output import git
        self.c=RecoveryCodec();self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.storage=GitFiles(bare(root,'writer'),str(bare(root,'storage')),git,'refs/heads/mc01-isolated',(STATE,SNAPSHOT))
        self.files={}
        for n in (20,21,22):
            p=Path(os.environ['MC01_CHECKPOINTS'])/str(n);self.files[n]={name:(p/name).read_bytes() for name in (STATE,SNAPSHOT)}
            state=self.c.read(self.files[n]);self.assertEqual(len(state['credits']['MERGES']),n-14)
            self.assertEqual(self.c.validate(self.files[n][SNAPSHOT],state['snapshot'])['metrics']['MERGES']['value'],n+105)
        self.initial=self.storage.save(None,self.files[20]);self.assertEqual(self.storage.read(self.initial),self.files[20])
    def actual_plan(self,n):
        at,tip=(OBS1,M1) if n==21 else (OBS2,M2)
        p=plan(Peer(tip),at);core=self.c.read(self.files[n]);b=p['boundary']
        for s in b['scopes']:
            if s['repository']!=DES:s['start']=core['scopes'][s['repository']]['commit']['head']
        bp=pin(b);p['boundary_pin']=bp
        for s in b['scopes']:
            r=s['repository'];k=(r,'commit')
            if r==DES:p['coverage'][k]['boundary']=bp
            else:
                d=dict(repository=r,start=s['start'],tip=s['start'],known=[s['start']],rows={});g=Graph(d,pin(d));p['coverage'][k]=commit_coverage(g,s,bp,{}, {},at)
        p['coverage_pins']={k:pin(v) for k,v in p['coverage'].items()}
        return {'COMMITS':p}
    def legacy_successor(self,n,legacy):
        # Reproduce only the expected preservation seam on immutable prepared
        # readbacks. The actual existing prepare regression suite is separate.
        old=self.c.read(legacy);d0=self.c.validate(legacy[SNAPSHOT],old['snapshot']);core=self.c.read(self.files[n]);d=self.c.validate(self.files[n][SNAPSHOT],core['snapshot'])
        for name in ('COMMITS','RELEASES'):
            core['credits'][name]=old['credits'][name];d['metrics'][name]=d0['metrics'][name]
        raw=self.c.encode(d);core['snapshot']=self.c.sha(raw)
        return {STATE:self.c.seal(core),SNAPSHOT:raw}
    def first(self):
        h,o=isolated_cycle(self.storage,lambda legacy:self.legacy_successor(21,legacy),self.actual_plan(21),OBS1,self.c)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'});files=self.storage.read(h);state,ext,legacy,doc=read_versioned(files,self.c)
        self.assertEqual(doc['metrics']['COMMITS']['value'],1375);self.assertEqual(doc['metrics']['MERGES']['value'],126)
        self.assertEqual(self.c.read(legacy),state)
        from memory import Blocked as LegacyBlocked
        with self.assertRaises((ValueError,LegacyBlocked)):self.c.read(files)
        return h,state,ext
    def test_actual_checkpoint_successors_and_cas(self):
        h1,s1,e1=self.first();h2,o=isolated_cycle(self.storage,lambda legacy:self.legacy_successor(22,legacy),self.actual_plan(22),OBS2,self.c)
        self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'});self.assertNotEqual(h1,h2);files=self.storage.read(h2);s2,e2,_,d2=read_versioned(files,self.c)
        self.assertEqual(d2['metrics']['COMMITS']['value'],1379);self.assertEqual(d2['metrics']['MERGES']['value'],127)
        self.assertEqual({k:s2['credits']['COMMITS'][k] for k in s1['credits']['COMMITS']},s1['credits']['COMMITS'])
        self.assertEqual({k:e2['origins']['COMMITS'][k] for k in e1['origins']['COMMITS']},e1['origins']['COMMITS'])
        h3,_=isolated_cycle(self.storage,lambda legacy:legacy,self.actual_plan(22),OBS2,self.c);self.assertEqual(h3,h2)
        from memory import Blocked as LegacyBlocked
        with self.assertRaises((ValueError,LegacyBlocked)):self.storage.save(h1,files)
        self.assertEqual(self.storage.head(),h2)
    def test_forward_fallback_preserves_archive_and_merges(self):
        h1,s1,e1=self.first();h2,_=isolated_cycle(self.storage,lambda legacy:self.legacy_successor(22,legacy),{},OBS2,self.c)
        self.assertNotEqual(h1,h2);s2,e2,_,d2=read_versioned(self.storage.read(h2),self.c)
        self.assertEqual(s2['credits']['COMMITS'],s1['credits']['COMMITS']);self.assertEqual(e2,e1)
        self.assertEqual(d2['metrics']['COMMITS']['value'],1375);self.assertEqual(d2['metrics']['MERGES']['value'],127)

if __name__=='__main__':unittest.main()
