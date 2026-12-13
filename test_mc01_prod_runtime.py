"""A2 exact entrypoint qualification. No production token or remote Git.
Existing native verifier fixtures are used only for synthetic new events.
"""
import base64, json, os, re, tempfile, unittest, zlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from mc01_candidate import DES, OWNER, SOURCES, pin, encode, group
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
import mc01_prod_runtime as rt
from mc01_prod_a import read as read_a, legacy_pins
from mc01_commits_dynamic import DynamicRest, Receipts
import test_mc01_prod_a as prep_tests
from test_mc01_prod_a import Original2, ctl, CAND, WF, ISO, D0, EXP
import test_mc01_rb as rb
from test_mc01_i3_prepare import AFTER, RECON
from test_recovery_operational import bare, AT,LATER
from recovery_git import GitFiles
from snapshot_output import git
from transport import Wire

WORKFLOW=Path(rt.WF).read_bytes()

def environment(a,standing,*,sender=OWNER):
    return dict(RECOVERY_MODE='live',RECOVERY_ALLOW_LIVE='yes',GITHUB_REPOSITORY_ID=rt.PROVIDER_ID,GITHUB_REPOSITORY=rt.REPO,GITHUB_REF='refs/heads/main',GITHUB_WORKFLOW_REF=rt.REPO+'/'+rt.WF+'@refs/heads/main',GITHUB_SHA=CAND,GITHUB_WORKFLOW_SHA=CAND,RECOVERY_DB_HEAD=CAND,GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_RUN_ATTEMPT='1',GITHUB_JOB='intake',RECOVERY_RUNTIME_ENVIRONMENT=rt.ENVIRONMENT,GITHUB_ACTOR_ID=str(sender),GITHUB_RUN_ID='123456789',RECOVERY_RUNTIME_WORKFLOW_SHA256=rt.sha(WORKFLOW),RECOVERY_INTAKE_SENDER_ID='367076888',RECOVERY_AUTHORITY_B64=base64.b64encode(encode(a)).decode(),RECOVERY_AUTHORITY_SHA256=pin(a),RECOVERY_STANDING_ENABLED='yes',RECOVERY_STANDING_B64=base64.b64encode(encode(standing)).decode(),RECOVERY_STANDING_SHA256=pin(standing),GH_TOKEN='SYNTHETIC_NO_NETWORK',MC01_CONTROL_READ_TOKEN='SYNTHETIC_READ_ONLY_NO_NETWORK')

def event(sender=OWNER,inputs=None):return dict(sender=dict(id=sender),repository=dict(id=int(rt.PROVIDER_ID)),inputs=inputs or {})
def run(e):
    return dict(id=int(e['GITHUB_RUN_ID']),workflow_id=rt.WF_ID,path=rt.WF,head_sha=e['RECOVERY_DB_HEAD'],head_branch='main',event='workflow_dispatch',status='in_progress',run_attempt=1,repository=dict(id=int(rt.PROVIDER_ID)),head_repository=dict(id=int(rt.PROVIDER_ID)),actor=dict(id=int(e['GITHUB_ACTOR_ID'])),triggering_actor=dict(id=int(e['GITHUB_ACTOR_ID'])))

def control(e,material,cfg,approval=None):
    return dict(schema='mc01-runtime-control/1',scope='PRODUCTIVE',owner=OWNER,repository=rt.PROVIDER_ID,workflow_id=rt.WF_ID,environment=rt.ENVIRONMENT,candidate=e['RECOVERY_DB_HEAD'],workflow=e['RECOVERY_RUNTIME_WORKFLOW_SHA256'],material=pin(material),public_material=pin(material['custody']),migration=approval,enrollment=cfg)

def env_control(e,d,m):
    e['MC01_RUNTIME_CONTROL_SHA256']=pin(d);b=base64.b64encode(zlib.compress(encode(m),9)).decode()
    for i in range(4):e['MC01_RUNTIME_MATERIAL_B64_'+str(i+1)]=b[i*48000:(i+1)*48000]

class PublicOriginal(Original2):
    """Existing synthetic verifier, with the full public receipt schema."""
    def merge(self,a,p,tip):
        d=super().merge(a,p,tip);x=json.loads(d['receipt']);x.update(event='pull_request_target',policy='DES_ATTRIBUTION_1_0',probe_sha256='3'*64,pull_request=p['number'],schema='DES_ATTRIBUTION_V1',scope='AG03_PREMERGE_EVIDENCE_V1',workflow_sha=p['base']['sha'])
        assert set(x)==rt.DES_RECEIPT
        d['receipt']=json.dumps(x,sort_keys=True);self.capture.rows.clear();self.capture.remember(DES,2000+p['number'],'AG03_PREMERGE_RECEIPT',d['receipt']);return d

class MatrixServices:
    def __init__(self,fixture,e,storage,output):
        self.f=fixture;self.e=e;self.storage=rt.Port(storage,self.guard);self.output=rt.Port(output,self.guard);self.at=rb.ZERO;self.cfg=None;self.material=None;self.calls=0;self.control_calls=0;self.drift_at=None;self.guard_fail=False;self.fail_observation=False
    def run(self):return run(self.e)
    def workflow_bytes(self):return WORKFLOW
    def clock(self):return self.at
    def guard(self):
        if self.guard_fail:raise ValueError('synthetic runtime drift')
    def before_save(self,*_):self.guard()
    def control(self,e):
        self.control_calls+=1
        def get(path,token):
            assert path==rt.CONTROL_PATH and token=='SYNTHETIC_READ_ONLY_NO_NETWORK'
            if self.cfg is None or self.drift_at and self.control_calls>=self.drift_at:raise ValueError('control unavailable')
            return dict(name='MC01_RUNTIME_CONTROL',value=encode(self.cfg).decode())
        return rt.read_control(e,get)
    def set(self,d,m):self.cfg=d;self.material=m;self.control_calls=0;self.drift_at=None;env_control(self.e,d,m)
    def observation(self,a,ap,standing,at):
        self.calls+=1
        if self.fail_observation:raise AssertionError('acquisition before pending output recovery')
        f=self.f.x.f;return f.seed,f.peer.rest(),f.catalog,lambda *_:None,f.workflow
    def native(self):
        f=self.f.x.f;t=self.f.t
        def exchange(target,headers):
            w=f.peer.exchange(target,headers)
            if '/pulls/' in target and not target.split('?')[0].endswith('/commits') and w.status==200:
                d=json.loads(w.body)
                if isinstance(d,dict):d['merged']=bool(d.get('merged_at'));d.setdefault('draft',False);w=Wire(w.status,w.headers,json.dumps(d).encode(),w.raw_headers)
            return w
        return DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange)

class Runtime(unittest.TestCase):
    def setUp(self):
        # Synthetic producer matrix, not the authentic adopted three. Only
        # fixture constants are substituted; no runtime validation is patched.
        f=prep_tests.Matrix('test_authority_guards_and_output_recovery');f.setUp();self.addCleanup(f.doCleanups);self.f=f
        c=RecoveryCodec();af=f.s.current()[1];core,ext,legacy,doc,arc,i4,cu,r,j,a=read_a(af);self.bp=f.f.cb[1]
        for name,value in [('ADOPTED',[]),('BOUNDARY',self.bp)]:
            p=patch.object(rt,name,value);p.start();self.addCleanup(p.stop)
        self.e=environment(f.x.f.a,f.x.f.rules[0]);self.root=f.x.f.root
        self.s=GitFiles(bare(self.root,'a2-work'),str(bare(self.root,'a2-storage')),git,rt.STORAGE,(STATE,SNAPSHOT));self.o=GitFiles(bare(self.root,'a2-out-work'),str(bare(self.root,'a2-output')),git,rt.OUTPUT,(SNAPSHOT,));oh=self.o.save(None,{SNAPSHOT:af[SNAPSHOT]})
        q=c.unseal(af[STATE]);q.update(public_head=oh,public_pin=c.sha(af[SNAPSHOT]));af={STATE:c.seal(q),SNAPSHOT:af[SNAPSHOT]}
        self.m=dict(schema='mc01-runtime-material/1',boundary=f.f.cb[0],custody={'fixture':'synthetic public custody only'})
        self.meta=dict(schema=rt.SCHEMA,migration=a['migration'],public_material=pin(self.m['custody']),standing_history=[core['standing']],control={})
        self.initial=rt.durable(af,self.meta);self.s.save(None,self.initial)
        self.svc=MatrixServices(f,self.e,self.s,self.o)
        self.cc=dict(f.cc,workflow=self.e['RECOVERY_RUNTIME_WORKFLOW_SHA256'])
    def val(self):return {k:v['value'] for k,v in rt.read_runtime(self.s.current()[1])[1]['metrics'].items()}
    def apply(self,at,cfg=None,*,drift=False):
        self.svc.at=at
        if cfg is not None:self.svc.set(control(self.e,self.m,cfg),self.m)
        else:self.svc.cfg=None
        if drift:self.svc.drift_at=2
        def providers(rest,en,capture):return {DES:PublicOriginal(self.f.x.f.peer.des.prs,capture)}
        with patch('mc01_prod_a.providers',side_effect=providers):return rt.intake(event(),self.e,self.svc)
    def test_entrypoint_native_increment_revocation_and_renewal(self):
        h,status=self.apply(rb.ZERO,self.cc);self.assertEqual(status,'QUALIFIED');self.assertEqual(self.val()['COMMITS'],1370)
        self.f.x.add_first();h,status=self.apply(AFTER,self.cc);self.assertEqual(status,'QUALIFIED');self.assertEqual(self.val()['COMMITS'],1372);self.assertEqual(self.val()['MERGES'],120)
        self.assertEqual(self.apply(AFTER,self.cc),(h,'QUALIFIED'));before=rt.read_runtime(self.s.current()[1]);oldorig=deepcopy(before[3][0]);oldcu=deepcopy(before[3][4]);oldcredits=deepcopy(before[0]['credits'])
        rev=dict(self.cc,generation=2,previous=pin(self.cc),status='REVOKED');self.f.x.add_second();h,status=self.apply(RECON,rev);self.assertEqual(status,'REVOKED_OR_EXPIRED');self.assertEqual(self.val()['MERGES'],121);self.assertEqual(self.val()['COMMITS'],1372)
        self.assertEqual(rt.read_runtime(self.s.current()[1])[3][0],oldorig)
        # Renew Standing using existing owner reconciliation, no COMMITS
        # re-migration. Old origin/decision remain exact and control stays held.
        old=rt.read_runtime(self.s.current()[1]);newstanding=dict(self.f.x.f.rules[0],valid_from='2026-12-10T03:00:00Z',expires='2027-01-10T00:00:00Z');self.e.update(RECOVERY_STANDING_B64=base64.b64encode(encode(newstanding)).decode(),RECOVERY_STANDING_SHA256=pin(newstanding))
        h,status=self.apply('2026-12-10T03:10:00Z');after=rt.read_runtime(self.s.current()[1]);self.assertEqual(status,'DISABLED');self.assertEqual(after[3][0],oldorig);self.assertEqual(after[3][4],oldcu);self.assertEqual(after[0]['credits'],old[0]['credits']);self.assertEqual(after[2]['standing_history'][-1],pin(newstanding));self.assertEqual(after[2]['migration'],old[2]['migration']);self.assertEqual(self.val()['RELEASES'],19);self.assertEqual(self.val()['BUILDS'],201);self.assertEqual(self.val()['REVISIONS'],27);self.assertEqual(self.val()['TEST SESSIONS'],33)
    def test_control_drift_and_negative_permissions(self):
        h,status=self.apply(rb.ZERO,self.cc);self.assertEqual(status,'QUALIFIED');self.f.x.add_first()
        h,status=self.apply(AFTER,self.cc,drift=True);self.assertEqual(status,'HOLD_CONTROL_DRIFT');self.assertEqual(self.val()['MERGES'],120);self.assertEqual(self.val()['COMMITS'],1370)
        self.svc.guard_fail=True
        with self.assertRaises(ValueError):self.apply(AFTER,self.cc)
        self.assertEqual(self.s.head(),h)
        self.assertRaises(ValueError,rt.Port,self.s,lambda:None,remote=True)
        bad=GitFiles(self.s.work,self.s.address,self.s.run,'refs/heads/main',(STATE,SNAPSHOT));self.assertRaises(ValueError,rt.Port,bad,lambda:None)
    def test_pending_output_recovery_precedes_acquisition(self):
        h,status=self.apply(rb.ZERO,self.cc);self.assertEqual(status,'QUALIFIED');self.f.x.add_first();self.svc.at=AFTER
        # Interrupt at output write, actual storage CAS has occurred.
        with patch.object(self.svc.output,'save',side_effect=OSError('synthetic lost publication')):
            with self.assertRaises(OSError):self.apply(AFTER,self.cc)
        pending=self.s.head();self.assertNotEqual(pending,h);self.svc.fail_observation=True;self.assertEqual(rt.intake(event(),self.e,self.svc)[1],'RECOVERED_ONLY');self.assertEqual(self.val()['COMMITS'],1372)
        # Simulate lost response after output CAS, before receipt CAS.
        self.svc.fail_observation=False;self.f.x.add_second();self.svc.at=RECON
        original=self.svc.storage.save;count=[0]
        def stop(expected,files):
            count[0]+=1
            if count[0]==2:raise OSError('synthetic receipt interrupted')
            return original(expected,files)
        with patch.object(self.svc.storage,'save',side_effect=stop):
            with self.assertRaises(OSError):self.apply(RECON,self.cc)
        out=self.o.head();self.svc.fail_observation=True;self.assertEqual(rt.intake(event(),self.e,self.svc)[1],'RECOVERED_ONLY');self.assertEqual(self.o.head(),out);self.assertEqual(self.val()['COMMITS'],1374)
    def test_preparation_scope_rejected_and_public_allowlist(self):
        with self.assertRaises(ValueError):rt.read_runtime(self.f.s.current()[1])
        c=RecoveryCodec();h,status=self.apply(rb.ZERO,self.cc);self.f.x.add_first();h,status=self.apply(AFTER,self.cc);files=self.s.read(h);d=c.unseal(files[STATE]);key=next(iter(d['mc01_commits_custody']['receipts']));d['mc01_commits_custody']['receipts'][key]['raw']+='\nPRIVATE RAW LOG'
        self.assertRaises(ValueError,self.svc.storage.save,h,{STATE:c.seal(d),SNAPSHOT:files[SNAPSHOT]});self.assertEqual(self.s.head(),h)
    def test_legacy_reader_and_native_context(self):
        # Legacy exact format on fresh separate local refs. No preparation
        # state promotion; normal MERGES works with absent control.
        c=RecoveryCodec();old=rt.read_runtime(self.initial)[3][1];oh=self.o.head();q=c.unseal(old[STATE]);q.update(public_head=oh,public_pin=c.sha(old[SNAPSHOT]));old={STATE:c.seal(q),SNAPSHOT:old[SNAPSHOT]};self.s.save(self.s.head(),old)
        self.f.x.add_first();h,status=self.apply(AFTER);self.assertEqual(status,'LEGACY');self.assertEqual(self.val()['MERGES'],120);self.assertEqual(self.val()['COMMITS'],1370);self.assertIsNone(rt.read_runtime(self.s.current()[1])[2])
        for bad in (dict(run(self.e),workflow_id=3),dict(run(self.e),run_attempt=2),dict(run(self.e),head_branch='other'),dict(run(self.e),triggering_actor={'id':1})):
            with self.assertRaises(ValueError):rt.authenticated_context(event(),self.e,bad,WORKFLOW)
        self.assertRaises(ValueError,rt.authenticated_context,event(),self.e,run(self.e),b'wrong workflow')
        e=environment(self.f.x.f.a,self.f.x.f.rules[0],sender=367076888);self.assertEqual(rt.authenticated_context(event(367076888,dict(source=DES,kind='pr',native='92')),e,run(e),WORKFLOW)['native'],'92')
        self.assertRaises(ValueError,rt.authenticated_context,event(367076888,dict(source=DES,kind='pr',native='injected')),e,run(e),WORKFLOW)

class Controls(unittest.TestCase):
    def test_independent_read_and_negative_paths(self):
        e={'RECOVERY_DB_HEAD':CAND,'RECOVERY_RUNTIME_WORKFLOW_SHA256':rt.sha(WORKFLOW),'GH_TOKEN':'write','MC01_CONTROL_READ_TOKEN':'reader'};m={'schema':'test'};d=control(e,m if 'custody' in m else dict(m,custody={}),None);m=dict(m,custody={});env_control(e,d,m)
        get=lambda p,t:dict(name='MC01_RUNTIME_CONTROL',value=encode(d).decode()) if (p,t)==(rt.CONTROL_PATH,'reader') else None
        self.assertEqual(rt.read_control(e,get),(d,pin(d),m));self.assertEqual(rt.read_control(dict(e,MC01_CONTROL_READ_TOKEN='write'),get),(None,None,None));self.assertEqual(rt.read_control(dict(e,MC01_RUNTIME_CONTROL_SHA256='f'*64),get),(None,None,None))
        self.assertEqual(rt.read_control(e,lambda *_:(_ for _ in ()).throw(ValueError('403'))),(None,None,None));self.assertEqual(rt.read_control(dict(e,MC01_RUNTIME_MATERIAL_B64_1='bad'),get),(d,pin(d),None))
if __name__=='__main__':unittest.main()
