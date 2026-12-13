"""Hosted only: actual Recovery.prepare, REST fixture, GitFiles local CAS.
All upstream proofs and prospective authority are synthetic.
"""
import unittest
from mc01_candidate import DES,SOURCES,pin,group
from mc01_i4_state import actual_cycle,read_i4
from mc01_i4_integration import commits,releases
from mc01_prospective import transition_from_checkpoint
from test_mc01_i3_prepare import Integrated,FixtureProof,AFTER,RECON
from test_recovery_operational import AT,LATER

class Actual(unittest.TestCase):
    def setUp(self):
        x=Integrated('test_prepare_two_successors_replay_and_originals');x.setUp();self.addCleanup(x.doCleanups);self.x=x
        core,_,_,_,_,_=read_i4(x.store.current()[1]);self.root=pin('i4 synthetic grant root');self.legacy={k:core.get(k) for k in ('authority','standing','cutover','merge_boundary')}
        trans=transition_from_checkpoint(core)
        self.boundaries={}
        for name,kind in [('COMMITS','commit'),('RELEASES','release')]:
            b=dict(schema='mc01-boundary-candidate/1',metric=name,scopes=[dict(repository=r,kind=kind,start=core['scopes'][r]['commit']['head'],represented=[],review=[],transition=sorted({v['group'] for v in trans.values() if v['repository']==r and v['kind']==kind}),proof=pin(['synthetic',r,kind])) for r in SOURCES])
            self.boundaries[name]=(b,pin(b))
        self.old_providers={};self.bootstraps={}
        for r in SOURCES:
            repo=x.f.peer.items[__import__('mc01_adapters').LOCATORS[r]];rows=[dict(id=str(v['id']),tag=v['tag_name']) for v in repo.releases]
            b=dict(repository=r,head=core['scopes'][r]['commit']['head'],tags=[v['tag'] for v in rows],releases=rows,observation_proof=pin('synthetic bootstrap'))
            self.bootstraps[r]=(b,pin(b),[v['id'] for v in rows])
    def state(self):return read_i4(self.x.store.current()[1])
    def cycle(self,at,*,rotate=False,expired=False,bad=False):
        x=self.x;core,ext,_,_,p,_=self.state()
        if rotate:self.root=pin('i4 successor synthetic grant')
        en={}
        for n,(b,bp) in self.boundaries.items():
            kind='commit' if n=='COMMITS' else 'release';en[n]={r:(e:=dict(x.enroll[r][0],operations=[kind],authority=self.root,boundary=bp),pin(e)) for r in SOURCES}
        candidate=dict(schema='mc01-prospective-authority-candidate/1',scope='ISOLATED_ONLY',start=AT,expires=at if expired else '2027-01-09T16:47:24Z',legacy=self.legacy,boundaries={n:bp for n,(b,bp) in self.boundaries.items()},authority_root=self.root,enrollments={n:{r:ep for r,(_,ep) in v.items()} for n,v in en.items()})
        provider=FixtureProof(x.f.peer.des.prs)
        def commit_plan(c,d):
            if bad:raise ValueError('synthetic new lane fault')
            return commits(x.f.peer.rest(),c,ext,*self.boundaries['COMMITS'],en['COMMITS'],{DES:provider},at,original_providers=self.old_providers)
        def release_plan(c,d):
            archives={}
            for r in SOURCES:
                a=dict(repository=r,boundary=self.boundaries['RELEASES'][1],head=c['scopes'][r]['commit']['head'],start=AT,at=at,continuity_proof=pin('synthetic independently supplied continuity'),events=[])
                archives[r]=(a,pin(a))
            return releases(x.f.peer.rest(),c,ext,*self.boundaries['RELEASES'],en['RELEASES'],{},self.bootstraps,archives,at)
        initial={n:v for n,v in self.boundaries.items() if p['lanes'][n]['sealed'] is None}
        result=actual_cycle(x.store,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),None,x.f.catalog,at,{'COMMITS':commit_plan,'RELEASES':release_plan},candidate=candidate,candidate_pin=pin(candidate),boundaries=initial,standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow)
        self.old_providers[pin(en['COMMITS'][DES][0])]=provider
        return result
    def test_prepare_rotation_and_expiry_isolation(self):
        self.x.add_first();h1,o1=self.cycle(LATER);s1,e1,_,d1,p1,_=self.state();self.assertEqual(o1,{'COMMITS':'QUALIFIED_ISOLATED','RELEASES':'QUALIFIED_ISOLATED'});self.assertEqual(d1['metrics']['COMMITS']['value'],1372);self.assertEqual(d1['metrics']['RELEASES']['delta'],0)
        self.x.add_second();h2,o2=self.cycle(AFTER,expired=True);s2,e2,_,d2,p2,_=self.state();self.assertEqual(o2,{'COMMITS':'HOLD','RELEASES':'HOLD'});self.assertEqual(d2['metrics']['MERGES']['value'],121);self.assertEqual(s2['credits']['COMMITS'],s1['credits']['COMMITS']);self.assertEqual(p2['lanes']['COMMITS'],p1['lanes']['COMMITS'])
        h3,o3=self.cycle(RECON,rotate=True);s3,e3,_,d3,p3,_=self.state();self.assertEqual(o3,{'COMMITS':'QUALIFIED_ISOLATED','RELEASES':'QUALIFIED_ISOLATED'});self.assertEqual(d3['metrics']['COMMITS']['value'],1374);self.assertEqual(d3['metrics']['MERGES']['value'],121);self.assertEqual({k:e3['origins']['COMMITS'][k] for k in e1['origins']['COMMITS']},e1['origins']['COMMITS']);self.assertEqual(p3['lanes']['COMMITS'],p1['lanes']['COMMITS']);self.assertEqual(self.cycle(RECON)[0],h3)
