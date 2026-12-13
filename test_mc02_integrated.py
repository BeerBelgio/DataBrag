"""New composition tests only. Existing campaigns are not collected."""
import unittest,tempfile,sys,json
from pathlib import Path
from copy import deepcopy
from mc01_candidate import pin,group,DES
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_commits_dynamic import Receipts
from mc01_commits_activation import read_activation
from mc02_integrated import cycle,publish,split
from mc02_projects import candidate,registry,journal_anchor
from mc02_producer import produce,reconcile
from mc02_receipts import check_material
from mc02_seal import validate_seal
from recovery_git import GitFiles
from snapshot_output import git
import test_mc01_rb as rb_fixture
import test_mc01_commits_activation as commit_fixture
import test_mc02 as m2
from test_recovery_operational import bare,AT,LATER
from test_mc01_i3_prepare import AFTER,RECON
from mc01_i4_integration import commits
from mc01_rb_state import controlled_plan
from mc01_rb_intents import dispatch,resolve
class Integrated(unittest.TestCase):
    def setUp(self):
        f=rb_fixture.RB('test_zero_lost_response_increment_replay_and_retention');f.setUp();self.addCleanup(f.doCleanups);self.f=f
        x=f.x;root=x.f.root;c=RecoveryCodec()
        _,files=x.store.current()
        self.s=GitFiles(bare(root,'integrated-work'),str(bare(root,'integrated-store')),git,'refs/heads/mc02-integrated',(STATE,SNAPSHOT))
        self.o=GitFiles(bare(root,'integrated-out-work'),str(bare(root,'integrated-out')),git,'refs/heads/snapshot-output',(SNAPSHOT,))
        ph=self.o.save(None,{SNAPSHOT:files[SNAPSHOT]});p=c.unseal(files[STATE]);p.update(public_head=ph,public_pin=c.sha(files[SNAPSHOT]));self.s.save(None,{STATE:c.seal(p),SNAPSHOT:files[SNAPSHOT]})
    def test_six_lanes_single_cas_and_publication(self):
        f=self.f;x=f.x
        # Construct original controlled fixture evidence without external mutation.
        _,k=f.start();dispatch(x.store,k,f.port,rb_fixture.ATTEMPT)
        _,r,j=f.state();n=f.port.original(j['intents'][k],LATER);j=resolve(j,k,n,pin(n),LATER)
        x.add_first();capture=Receipts();old=split(self.s.current()[1]);ext=__import__('mc01_i4_state').read_i4(old[6])[1]
        provider=commit_fixture.Original(x.f.peer.des.prs,capture)
        def cp(c,d):return commits(x.f.peer.rest(),c,ext,*f.cb,f.ce,{DES:provider},LATER,original_providers={pin(f.ce[DES][0]):provider})
        def rp(c,d):return controlled_plan(f.rest(),c,ext,j,*f.boundary,f.en,f.boots,f.configs,f.port,LATER)
        def plan(n,kind):
            def build(c,d):
                heads={r:v['commit']['head'] for r,v in c['scopes'].items()};b=m2.make_boundary(n)
                for s in b['scopes']:
                    if s.startswith('pages:'):b['scopes'][s]=heads[s[6:]]
                q=m2.local_row(m2.observed(kind),pin(b));return m2.make_plan(n,[q],LATER,heads,b)
            return build
        plans={n:plan(n,k) for n,k in zip(m2.LANES,('build','revision','test'))}
        args=(self.s,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),x.f.catalog,LATER)
        kw=dict(candidate=f.grant,candidate_pin=pin(f.grant),boundaries={},standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow)
        previous=self.s.head()
        h,o=cycle(*args,{'COMMITS':cp,'RELEASES':rp},plans,receipt_capture=capture,release_update=(r,j),**kw)
        self.assertNotEqual(h,previous);s,d,_,_,custody,mc02,_,rr,jj=split(self.s.read(h))
        self.assertEqual({n:d['metrics'][n]['value'] for n in ('MERGES','COMMITS','RELEASES','BUILDS','REVISIONS','TEST SESSIONS')},dict(MERGES=120,COMMITS=1372,RELEASES=20,BUILDS=202,REVISIONS=28,**{'TEST SESSIONS':34}))
        self.assertEqual(set(o.values()),{'QUALIFIED_ISOLATED'});self.assertEqual(jj,j);self.assertEqual(len(custody['receipts']),1)
        p=publish(self.s,self.o,h);self.assertEqual(split(self.s.read(p))[4:6],(custody,mc02));self.assertEqual(split(self.s.read(p))[7:],(rr,jj))
        # All active credits remain during forward fallback with another MERGES.
        x.add_second()
        h2,o2=cycle(self.s,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),x.f.catalog,RECON,{}, {},**kw)
        now=split(self.s.read(h2));self.assertEqual(now[1]['metrics']['MERGES']['value'],121)
        self.assertEqual(now[4:6],(custody,mc02));self.assertEqual(now[7:],(rr,jj))
        self.assertEqual(publish(self.s,self.o,h2),self.s.head())
    def test_pilot_seal_not_admitted(self):
        c=RecoveryCodec();_,files=self.s.current();p=c.unseal(files[STATE]);p['mc01_rb']['pilot_seal']={'schema':'mc01-rb-pilot-seal/1','scope':'NO_CREDIT','repository':'1','source':'x','control_repository':'2','config_pin':'a'*64,'boundary':'b'*64}
        with self.assertRaises(ValueError):split({STATE:c.seal(p),SNAPSHOT:files[SNAPSHOT]})
class Producer(unittest.TestCase):
    def test_catalogue_chain_and_replay(self):
        d=candidate();dp=pin(d);catalog=[{'id':x} for x in d['projects']];registry(d,dp,catalog)
        c=dict(schema='mc02-producer/1',scope='ISOLATED_ONLY',project='bridge',kind='test',epoch='e'*64,producer='live-qa',registry=dp,adapter='a'*64,toolchain='b'*64,role='OWNER')
        cp=pin(c)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);artifact=p/'artifact';artifact.write_bytes(b'AMXD fixture')
            def run(n):return produce(c,cp,d,dp,catalog,native=n,mandate='c'*64,source=None,artifact=artifact,root=p,argv=[sys.executable,'-c','raise SystemExit(1)'])
            a=run('qa-1');b=run('qa-2');self.assertEqual(run('qa-1'),a);self.assertEqual(a['receipt']['outcome'],'FAIL')
            from mc02_producer import inventory
            summary=inventory(c,cp,[a,b]);cl=dict(schema='mc02-producer-closure/1',scope='ISOLATED_ONLY',producer=cp,registry=dp,summary=summary,at='2099-12-31T23:59:59Z',proof='d'*64)
            self.assertEqual(reconcile(c,cp,[a,b],cl,pin(cl),d,dp,catalog,[a]),summary)
            with self.assertRaises(ValueError):reconcile(c,cp,[b],cl,pin(cl),d,dp,catalog,[a])
            with self.assertRaises(ValueError):registry(d,dp,catalog[:-1])
            self.assertEqual(journal_anchor(d,dp,catalog)['repository'],DES)
    def test_seal_not_authority(self):
        d=dict(schema='mc02-common-seal-candidate/1',scope='NO_CREDIT_PRIVATE_COORDINATION',new_credits=0,archive_sha256='a'*64,lanes={n:dict(baseline=v,historical_events=0,mapped_represented=0,unresolved=1,represented=[],review=[],transition=[]) for n,v in zip(m2.LANES,(201,27,33))},historical_disjunction='NOT_PROVEN',status='HOLD_UNMAPPED_HISTORY')
        self.assertEqual(validate_seal(d,pin(d)),d);d['historical_disjunction']='PROVEN'
        with self.assertRaises(ValueError):validate_seal(d,pin(d))
if __name__=='__main__':unittest.main()
