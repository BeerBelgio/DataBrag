"""Actual prepare, actual Adapter and local GitFiles; synthetic upstream evidence.
No prepared successor snapshots, no metric authority or remote writes.
"""
import json
import unittest
from fixture import A,B,C,D,BASE,commit
from adapters import Response
from mc01_candidate import DES,SOURCES,pin,encode
from mc01_recovery import read_versioned,prepare_isolated_cycle,STATE,SNAPSHOT
from mc01_integration import commit_plan
import test_recovery_merges_boundary as mb
from test_recovery_operational import bare,AT,LATER
from recovery_git import GitFiles
from snapshot_output import git
from recovery_standing import OWNER

E='e'*40;F='f'*40;AFTER='2026-12-10T02:00:00Z';RECON='2026-12-10T03:00:00Z'
POL='1'*64;VER='2'*64

class FixtureProof:
    def __init__(self, rows):self.rows=rows
    def read_blob(self,head,path):
        p=next(x for x in self.rows if x['head']['sha']==head and x['number']!=91)
        return encode(dict(repository_id=int(DES),pull_request=p['number'],executor_role='OWNER_DELEGATED',mandate_ref='synthetic-mandate',executors=['Echo'],collaboration='NONE_DECLARED'))
    def merge(self,a,p,tip):
        import hashlib
        base,head=p['base']['sha'],p['head']['sha']
        raw=self.read_blob(head,'')
        before='2026-12-10T00:30:00Z' if p['number']==92 else '2026-12-10T01:30:00Z'
        receipt=dict(policy_sha256=POL,verifier_sha256=VER,manifest_sha256=hashlib.sha256(raw).hexdigest(),
                     run_attempt=1,head=head,base=base)
        m=dict(number=p['number'],repository=DES,pr=p['id'],head=head,base=base,merge=p['merge_commit_sha'],
               execution='OWNER_DELEGATED',actor=OWNER,probe={'completed_at':before},at=p['merged_at'])
        return dict(merge=m,receipt=json.dumps(receipt,sort_keys=True))

class Integrated(unittest.TestCase):
    def setUp(self):
        f=mb.BoundaryProjection('test_positive_zero_increment_and_replay');f.setUp();self.addCleanup(f.doCleanups);self.f=f
        first,_,_=f.cycle(AT)
        self.store=GitFiles(bare(f.root,'i3-writer'),str(bare(f.root,'i3-storage')),git,'refs/heads/mc01-isolated',(STATE,SNAPSHOT))
        self.store.save(None,f.store.read(first))
        self.boundary=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',
            scopes=[dict(repository=r,kind='commit',represented=[],review=[],transition=[],proof=pin(['synthetic',r]),start=B) for r in SOURCES])
        bp=pin(self.boundary)
        self.enroll={r:(e:=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=POL,verifier=VER,
                 authority=pin('synthetic-authority-not-live'),boundary=bp,start=AT,expires=mb.EXP),pin(e)) for r in SOURCES}
        self.graph={B:[A],C:[B],D:[B,C],E:[D],F:[D,E]}
        self.f.peer.des.hook=self.hook
    def obj(self,sha):
        c=commit(sha,self.graph[sha]);c['author']=dict(id=OWNER,type='User');c['committer']=dict(id=OWNER,type='User')
        c['commit']['verification']=dict(verified=False,reason='unsigned',signature=None);return c
    def ancestors(self,x):
        if x==A:return set()
        result={x}
        for p in self.graph[x]:result|=self.ancestors(p)
        return result
    def hook(self,m,path,q):
        if path.startswith(BASE+'/compare/'):
            a,b=path.split('/')[-1].split('...')
            ids=self.ancestors(b)-self.ancestors(a)
            rows=[self.obj(s) for s in self.graph if s in ids]
            return Response(200,dict(base_commit={'sha':a},merge_base_commit={'sha':a},status='ahead',behind_by=0,
                           ahead_by=len(rows),total_commits=len(rows),commits=rows))
        if path.startswith(BASE+'/commits/'):return Response(200,self.obj(path.split('/')[-1]))
        if path.startswith(BASE+'/pulls/'):
            parts=path.split('/');p=next(x for x in m.prs if x['number']==int(parts[5]))
            if len(parts)==7 and parts[-1]=='commits':return Response(200,[self.obj(p['head']['sha'])])
            return Response(200,dict(p,commits=1))
        return None
    def add_first(self):
        self.f.add()
    def add_second(self):
        self.f.peer.des.prs.append(mb.merged(93,93,D,E,F,AFTER))
        self.f.peer.des.head=F
    def cycle(self,at,*,bad=False,empty=False,notice=None):
        _,files=self.store.current();_,ext,_,_=read_versioned(files)
        def plan(core,doc):
            if bad:raise ValueError('synthetic new-lane failure')
            return commit_plan(self.f.peer.rest(),core,ext,self.boundary,pin(self.boundary),self.enroll,
                               {DES:FixtureProof(self.f.peer.des.prs)},at)
        return prepare_isolated_cycle(self.store,self.f.seed,self.f.a,self.f.pin,self.f.peer.rest(),notice,self.f.catalog,at,
                     {} if empty else {'COMMITS':plan},standing=self.f.rules,signatures=lambda *_:None,workflow=self.f.workflow)
    def state(self):
        return read_versioned(self.store.current()[1])
    def test_prepare_two_successors_replay_and_originals(self):
        self.add_first();h1,o1=self.cycle(LATER)
        self.assertEqual(o1,{'COMMITS':'QUALIFIED_ISOLATED'});s1,e1,_,d1=self.state()
        self.assertEqual(d1['metrics']['MERGES']['value'],120);self.assertEqual(d1['metrics']['COMMITS']['value'],1372)
        self.add_second();h2,o2=self.cycle(AFTER)
        self.assertEqual(o2,{'COMMITS':'QUALIFIED_ISOLATED'});s2,e2,_,d2=self.state()
        self.assertEqual(d2['metrics']['MERGES']['value'],121);self.assertEqual(d2['metrics']['COMMITS']['value'],1374)
        self.assertEqual({k:s2['credits']['COMMITS'][k] for k in s1['credits']['COMMITS']},s1['credits']['COMMITS'])
        self.assertEqual({k:e2['origins']['COMMITS'][k] for k in e1['origins']['COMMITS']},e1['origins']['COMMITS'])
        self.assertNotEqual(h1,h2);self.assertEqual(self.cycle(AFTER)[0],h2)
    def test_prepare_lane_failure_lost_notice_and_clock_reconcile(self):
        self.add_first();self.cycle(LATER)
        self.add_second();h,o=self.cycle(AFTER,bad=True)
        self.assertEqual(o,{'COMMITS':'HOLD'});s,e,_,d=self.state()
        self.assertEqual(d['metrics']['COMMITS']['value'],1372);self.assertEqual(d['metrics']['MERGES']['value'],121)
        h2,o2=self.cycle(RECON);self.assertEqual(o2,{'COMMITS':'QUALIFIED_ISOLATED'})
        s2,e2,_,d2=self.state();self.assertEqual(d2['metrics']['COMMITS']['value'],1374)
        self.assertEqual(d2['cutoff'],RECON);self.assertEqual(d2['metrics']['MERGES']['value'],121)
        self.assertNotEqual(h,h2);self.assertEqual(self.cycle(RECON)[0],h2)
        self.assertEqual(self.cycle(RECON,empty=True)[0],h2)
if __name__=='__main__':unittest.main()
