import json,sys,tempfile,unittest,os
from pathlib import Path
from copy import deepcopy
from mc01_candidate import pin,group
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc02_receipts import capture,receipt,qualify as local_qualify,journal_retain
from mc02_pages import parse_deployment,qualify as pages_qualify,ACTION,PAGES
from mc02_recovery import read,cycle,publish,project,empty,LANES
from test_recovery_merges_boundary import BoundaryProjection
from test_recovery_operational import bare,AT,LATER
from recovery_git import GitFiles
from snapshot_output import git
from evidence import Journal
from memory import digest as md

AFTER='2026-12-10T02:00:00Z';EXP='2026-12-11T00:00:00Z';H='b'*40;R='1427040556'
E='e'*64;AUTH='a'*64;PROOF='d'*64
def spec(kind,native='evt-1',source=None):return dict(project='fixture-project',kind=kind,native=native,epoch=E,mandate=PROOF,role='OWNER_DELEGATED',source=source)
def observed(kind,native='evt-1',outcome='PASS',source=None):
    return receipt(spec(kind,native,source),'1'*64,'2'*64,'3'*64 if kind=='revision' else None,AT,LATER,outcome,dict(os='Darwin',arch='arm64',toolchain=PROOF))
def decide(r,bp,verdict='ELIGIBLE',relation=None,anchor=None):
    d=dict(schema='mc02-local-decision/1',receipt=pin(r),boundary=bp,authority=AUTH,epoch=E,verifier=PROOF,evidence=PROOF,verdict=verdict,
           relation=relation if relation else dict(kind='DISTINCT_LOCAL',proof=PROOF) if r['kind']=='build' else None,anchor=anchor)
    return d,pin(d)
def local_row(r,bp,**kw):
    d,dp=decide(r,bp,**kw);return local_qualify(r,pin(r),d,dp,bp,AUTH,AFTER)
def make_boundary(n):
    return dict(schema='mc02-boundary/1',metric=n,scopes={'local:fixture-project':E,**({'pages:'+r:H for r in PAGES} if n=='BUILDS' else {})},represented=[],review=[],transition=[],historical_proof=PROOF)
def make_plan(n,rows,at,heads,b=None):
    b=b or make_boundary(n);bp=pin(b)
    g=dict(schema='mc02-grant/1',scope='ISOLATED_ONLY',metric=n,boundary=bp,authority=AUTH,start=AT,expires=EXP)
    c={}
    for s,a in b['scopes'].items():
        v=dict(schema='mc02-coverage/1',metric=n,scope=s,boundary=bp,authority=AUTH,anchor=a,head=heads[s[6:]] if s.startswith('pages:') else None,at=at,complete=True,inventory=sorted(pin(x) for x in rows if x['scope']==s),proof=PROOF)
        c[s]=(v,pin(v))
    return dict(boundary=(b,bp),grant=(g,pin(g)),coverage=c,rows={x['native']:x for x in rows})
def pages(bp,run='100',head=H):
    n=dict(schema='mc02-pages-native/1',repository=R,head=head,workflow=PAGES[R],run=run,job='123',at=LATER,action=ACTION,artifact='456',version=head,deployment=head,success=True,log_sha256=PROOF)
    p=dict(repository=R,head=head,role='OWNER',proof=PROOF,origin=PROOF)
    g=dict(schema='mc02-pages-grant/1',scope='ISOLATED_ONLY',repository=R,boundary=bp,authority=AUTH,action=ACTION,start=AT,expires=EXP)
    return pages_qualify(n,pin(n),p,pin(p),g,pin(g),bp,AFTER)
class Receipts(unittest.TestCase):
    def test_build_revision_test_contracts(self):
        for kind,n in [('build','BUILDS'),('revision','REVISIONS'),('test','TEST SESSIONS')]:
            bp=pin(make_boundary(n));r=observed(kind);self.assertEqual(local_row(r,bp)['metric'],n)
        for kind in ('build','revision'):
            r=observed(kind,outcome='FAIL');self.assertRaises(ValueError,local_row,r,pin(make_boundary('BUILDS' if kind=='build' else 'REVISIONS')))
        r=observed('test',outcome='FAIL');self.assertEqual(local_row(r,pin(make_boundary('TEST SESSIONS')))['verdict'],'ELIGIBLE')
        r=observed('test',outcome='INCONCLUSIVE');self.assertRaises(ValueError,local_row,r,pin(make_boundary('TEST SESSIONS')))
        r=observed('revision');r['before']=r['artifact'];self.assertRaises(ValueError,local_row,r,pin(make_boundary('REVISIONS')))
    def test_capture_normal_command_and_replay(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);artifact=p/'artifact';argv=[sys.executable,'-c','from pathlib import Path; Path('+repr(str(artifact))+').write_text("delivered")']
            r=capture(spec('build'),artifact,PROOF,p,argv);self.assertEqual(r['outcome'],'PASS')
            self.assertEqual(capture(spec('build'),artifact,PROOF,p,[sys.executable,'-c','raise SystemExit(99)']),r)
            test=capture(spec('test'),artifact,PROOF,p,[sys.executable,'-c','raise SystemExit(1)']);self.assertEqual(test['outcome'],'FAIL')
            rev=capture(spec('revision'),artifact,PROOF,p,[sys.executable,'-c','from pathlib import Path; Path('+repr(str(artifact))+').write_text("revised")']);self.assertNotEqual(rev['before'],rev['artifact'])
            (p/(group('fixture-project','test','pending')+'.pending')).write_text('interrupted')
            self.assertRaises(FileExistsError,capture,spec('test','pending'),artifact,PROOF,p,[sys.executable,'-c','pass'])
    def test_journal_requires_real_observed_anchor(self):
        j=Journal(':memory:');self.addCleanup(j.close)
        r=observed('revision');bp=pin(make_boundary('REVISIONS'));d,dp=decide(r,bp,anchor=dict(repository=R,head=H))
        self.assertRaises(ValueError,journal_retain,j,r,pin(r),d,dp,bp,AUTH,AFTER)
    def test_material_bytes_and_journal_archive_roundtrip(self):
        from mc02_receipts import check_material,qualify_material,CHANNEL
        from adapters import Adapter
        from test_recovery_operational import Sources
        from mc01_adapters import LOCATORS
        from private_archive import export_private,restore_private,sha
        import hashlib
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);artifact=p/'artifact';log=p/'log'
            with log.open('wb') as stream:
                r=capture(spec('build'),artifact,PROOF,p,[sys.executable,'-c','from pathlib import Path; Path('+repr(str(artifact))+').write_text("delivered"); print("PASS")'],stdout=stream)
            m=check_material(r,pin(r),artifact,log);mp=pin(m)
            # A distinct independently supplied decision binds those exact bytes.
            b=make_boundary('BUILDS');bp=pin(b);d,_=decide(r,bp,anchor=dict(repository=R,head=H));d['evidence']=mp;dp=pin(d)
            at='2099-12-31T23:59:59Z'
            self.assertEqual(qualify_material(r,pin(r),m,mp,d,dp,bp,AUTH,at)['verdict'],'ELIGIBLE')
            j=Journal(':memory:');self.addCleanup(j.close);peer=Sources();a=Adapter(peer.rest(),R,LOCATORS[R]);j.sync(a,'commit',AT,full=True)
            q=journal_retain(j,r,pin(r),d,dp,bp,AUTH,at)
            first=j.snapshot();self.assertEqual(journal_retain(j,r,pin(r),d,dp,bp,AUTH,at),q);self.assertEqual(j.snapshot(),first)
            data,manifest=export_private(j,confirm_private=True)
            restored=restore_private(data,manifest,trusted_manifest_sha256=sha(manifest));self.addCleanup(restored.close)
            self.assertEqual(restored.evidence(R,'commit',H,CHANNEL),j.evidence(R,'commit',H,CHANNEL))
            self.assertEqual(len(restored.evidence(R,'commit',H,CHANNEL)),1)
            bad=dict(d,anchor=dict(repository=R,head='a'*40));self.assertRaises(ValueError,journal_retain,j,r,pin(r),bad,pin(bad),bp,AUTH,at)
            artifact.write_text('mutated');self.assertRaises(ValueError,check_material,r,pin(r),artifact,log)
class Pages(unittest.TestCase):
    def test_native_sha_deployment_and_negatives(self):
        log=("Download action repository 'actions/deploy-pages@v5' (SHA:"+ACTION+")\n"+'"artifact_id": 456,\n"pages_build_version": "'+H+'",\nCreated deployment for '+H+', ID: '+H+'\nReported success!\n').encode()
        self.assertEqual(parse_deployment(log,H,ACTION)['deployment'],H)
        for bad in (log.replace(b'Reported success!',b'failed'),log+ b'Reported success!\n',log.replace(H.encode(),b'c'*40)):
            self.assertRaises(ValueError,parse_deployment,bad,H,ACTION)
    def test_pages_local_crosswalk_and_retained_choice(self):
        b=make_boundary('BUILDS');bp=pin(b);heads=dict.fromkeys(PAGES,H)
        r=observed('build',source=dict(repository=R,head=H));q=local_row(r,bp,relation=dict(kind='PAGES_HEAD',proof=PROOF));p=pages(bp)
        x=project('BUILDS',empty()['lanes']['BUILDS'],make_plan('BUILDS',[q,p],AFTER,heads,b),AFTER,heads)
        self.assertEqual(len(x['chosen']),1);self.assertEqual(len(x['archive']),2)
        y=project('BUILDS',x,make_plan('BUILDS',[q,p,pages(bp,'99')],AFTER,heads,b),AFTER,heads);self.assertEqual(x['chosen'],y['chosen'])
        self.assertRaises(ValueError,project,'BUILDS',y,make_plan('BUILDS',[q,p],AFTER,heads,b),AFTER,heads)
class Transaction(unittest.TestCase):
    def setUp(self):
        f=BoundaryProjection('test_positive_zero_increment_and_replay');f.setUp();self.addCleanup(f.doCleanups);self.f=f
        _,raw,_=f.cycle(AT);_,files=f.store.current();c=RecoveryCodec()
        self.s=GitFiles(bare(f.root,'mc02-work'),str(bare(f.root,'mc02-storage')),git,'refs/heads/mc02-isolated',(STATE,SNAPSHOT))
        self.o=GitFiles(bare(f.root,'mc02-out-work'),str(bare(f.root,'mc02-out')),git,'refs/heads/snapshot-output',(SNAPSHOT,))
        out=self.o.save(None,{SNAPSHOT:raw});payload=c.unseal(files[STATE]);payload.update(public_head=out,public_pin=c.sha(raw))
        self.s.save(None,{STATE:c.seal(payload),SNAPSHOT:raw})
    def run_cycle(self,at,plans):
        f=self.f
        return cycle(self.s,f.seed,f.a,f.pin,f.peer.rest(),f.catalog,at,plans,standing=f.rules,signatures=lambda *_:None,workflow=f.workflow)
    def heads(self):return {r:v['commit']['head'] for r,v in read(self.s.current()[1])[0]['scopes'].items()}
    def test_three_lanes_independent_zero_increment_hold_replay_publish(self):
        heads=self.heads();bs={n:make_boundary(n) for n in LANES}
        # Use actual isolated graph heads for Pages boundary.
        for r in PAGES:bs['BUILDS']['scopes']['pages:'+r]=heads[r]
        plans={n:make_plan(n,[],LATER,heads,bs[n]) for n in LANES}
        h,o=self.run_cycle(LATER,plans);self.assertEqual(set(o.values()),{'QUALIFIED_ISOLATED'})
        self.assertEqual([read(self.s.read(h))[1]['metrics'][n]['delta'] for n in LANES],[0,0,0])
        self.f.add()
        rows={n:[local_row(observed(k),pin(bs[n]))] for n,k in zip(LANES,('build','revision','test'))}
        plans={n:make_plan(n,rows[n],AFTER,heads,bs[n]) for n in LANES}
        # Missing revision coverage must not stop builds/tests or MERGES.
        plans['REVISIONS']['coverage']={}
        h,o=self.run_cycle(AFTER,plans);self.assertEqual(o,dict(BUILDS='QUALIFIED_ISOLATED',REVISIONS='HOLD',**{'TEST SESSIONS':'QUALIFIED_ISOLATED'}))
        d=read(self.s.read(h))[1]['metrics'];self.assertEqual([d[n]['value'] for n in LANES],[202,27,34]);self.assertEqual(d['MERGES']['value'],120)
        public=publish(self.s,self.o,h)
        self.assertEqual(self.run_cycle(AFTER,plans)[0],public)
        self.assertEqual(self.run_cycle(AFTER,{})[0],public)
        self.assertEqual(read(self.s.read(public))[1]['metrics']['COMMITS']['value'],1370)
        # Later qualified evidence independently releases the REVISIONS HOLD.
        later='2026-12-10T03:00:00Z'
        rev=make_plan('REVISIONS',rows['REVISIONS'],later,self.heads(),bs['REVISIONS'])
        h,o=self.run_cycle(later,{'REVISIONS':rev});self.assertEqual(o,{'REVISIONS':'QUALIFIED_ISOLATED'})
        d=read(self.s.read(h))[1]['metrics'];self.assertEqual([d[n]['value'] for n in LANES],[202,28,34]);self.assertEqual(d['MERGES']['value'],120)
        final=publish(self.s,self.o,h);self.assertEqual(self.run_cycle(later,{'REVISIONS':rev})[0],final)
    def test_overlap_and_missing_scope_hold(self):
        heads=self.heads();b=make_boundary('REVISIONS');r=observed('revision')
        b['transition']=[group(r['project'],r['kind'],r['native'])]
        q=local_row(r,pin(b));p=make_plan('REVISIONS',[q],LATER,heads,b)
        _,o=self.run_cycle(LATER,{'REVISIONS':p});self.assertEqual(o,{'REVISIONS':'HOLD'})
if __name__=='__main__':unittest.main()
