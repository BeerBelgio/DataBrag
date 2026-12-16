"""New persistent R2 path. Actual R1 reader, B2 journal and local Git CAS.
Native-shaped fixtures only. No production credentials, real release or dispatch.
"""
import unittest,json
from copy import deepcopy
from pathlib import Path
from mc01_candidate import pin, OWNER
from mc01_milestones import REGISTRY, INDEX, boundary_proposal, identity
from mc01_prod_milestone import (Lane, CONTROL, CONTROL_ENV, SCHEMA, KEY, bootstrap,
                                 scope, compatibility, bundle_checked, state_checked)
from mc01_rb_intents import MILESTONE_CONFIG, MILESTONE_AUTH, MILESTONE_RECEIPT, draft_checked
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
from mc01_prod_source import source_event
from mc01_prod_a import legacy_pins
import mc01_prod_runtime as rt
import test_mc01_prod_runtime as a2
import test_mc01_rb as rb
from test_mc01_r import RAW, HASH, CREATED, PUBLISHED, FINISH
from test_recovery_operational import LATER

OBS=json.loads((Path(__file__).parent/'fixtures/mc01-r2-observed.json').read_text())

class Persistent(unittest.TestCase):
    def setUp(self):
        t=a2.Runtime('test_entrypoint_native_increment_revocation_and_renewal');t.setUp();self.addCleanup(t.doCleanups);self.t=t
        self.inv=deepcopy(OBS)
        for src in self.inv['sources'].values():
            for row in src['releases']:row['published_at']='2026-12-01T00:00:00Z'
        self.at=rb.ZERO
        # Settle the fixture's initial ordinary observation before binding the new zero.
        t.apply('2026-12-10T00:04:00Z',t.cc)
        files=t.s.current()[1];q,d,_,parts=rt.read_runtime(files)
        b=boundary_proposal(self.inv,self.inv,rb.ZERO,d['metrics']['RELEASES'],visibility='OWNER_READBACK')
        configs={}
        for r in REGISTRY:
            c=deepcopy(t.f.f.configs[INDEX][0]);c.update(schema=MILESTONE_CONFIG,scope='PRODUCTIVE',repository=r,boundary=pin(b),authority='f'*64,workflow_sha=t.e['RECOVERY_DB_HEAD'],receipt_caller_sha256=HASH,scope_pin=pin(scope(b,r)),bootstrap_pin=pin(bootstrap(b,r)),denied_pin=pin(sorted(x['id'] for x in bootstrap(b,r)['releases'])),start=rb.ZERO,expires=t.f.rc['expires'])
            configs[r]=c
        self.bundle=dict(schema=CONTROL,scope='PRODUCTIVE',owner=OWNER,generation=1,previous=None,status='ENABLED',root='f'*64,boundary=b,boundary_pin=pin(b),candidate=t.e['RECOVERY_DB_HEAD'],workflow=t.e['RECOVERY_RUNTIME_WORKFLOW_SHA256'],legacy=legacy_pins(q),start=rb.ZERO,expires=t.f.rc['expires'],recovery_until=t.f.rc['recovery_until'],configs=configs,armed=[],seal=dict(storage=t.s.head(),output=t.o.head(),checkpoint=rt.sha(files[STATE]),snapshot=rt.sha(files[SNAPSHOT]),approved_at=rb.ZERO))
        self.pin=pin(self.bundle);self.t.e[CONTROL_ENV]=self.pin;self.drafts={};self.auth={};self.originals={};self.ready=True
        t.svc.milestones=lambda e:self.lane()
    def lane(self):return Lane(self.bundle,pin(self.bundle),lambda:self.pin,lambda:deepcopy(self.inv),self,rt.runtime_args(self.t.e,self.t.svc.native()),self.t.svc.clock)
    def source_ready(self,c):return self.ready and c in self.bundle['configs'].values()
    def authorization(self,run,c,cp,at):return deepcopy(self.auth[run])
    def draft(self,r,d,c):return deepcopy(self.drafts[(r,d)])
    def original(self,i,at):return deepcopy(self.originals.get(i['origin_pin']))
    def update(self,**changes):
        self.bundle=dict(self.bundle,generation=self.bundle['generation']+1,previous=pin(self.bundle),**changes);self.pin=pin(self.bundle);self.t.e[CONTROL_ENV]=self.pin
    def step(self,at):return self.t.apply(at,self.t.cc)
    def state(self):return rt.read_runtime(self.t.s.current()[1])
    def ms(self):return compatibility(self.t.s.current()[1])[1]
    def zero(self):
        _,status=self.step(rb.ZERO);self.assertIn('SEALED_ZERO',status);self.assertEqual(self.state()[2]['schema'],SCHEMA);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
    def begin(self,pre=True,repo=INDEX):
        self.zero();self.update(armed=[repo]);self.t.svc.at=rb.AUTH_AT;cfg=self.bundle['configs'][repo]
        d=dict(id=999999999,tag_name='r2-fixture-only',target_commitish='a'*40,draft=True,prerelease=pre,published_at=None,name='fixture',body='synthetic only',assets=[])
        a=dict(schema=MILESTONE_AUTH,repository=repo,draft=str(d['id']),tag=d['tag_name'],target=d['target_commitish'],actor=OWNER,triggering_actor=OWNER,event='workflow_dispatch',attempt=1,run='991',workflow_id=cfg['workflow_id'],workflow_sha=cfg['workflow_sha'],at=rb.AUTH_AT,operation='PUBLISH',prerelease=pre)
        a['draft_digest']=draft_checked(d,a);self.drafts[(repo,a['draft'])]=d;self.auth[a['run']]=a
        l=self.lane();h,k=l.journal(self.t.svc.storage,self.t.svc.output,rb.AUTH_AT,'intent',repo,a['run']);return k,a
    def make_original(self,k,a):
        i=self.ms()['journal']['intents'][k];cfg=i['origin']['config'];r=a['repository'];row=dict(self.drafts[(r,a['draft'])],draft=False,published_at=PUBLISHED)
        event={'action':'published','repository':{'id':int(r),'full_name':REGISTRY[r]},'sender':{'id':cfg['executor']},'release':row}
        ctx=dict(GITHUB_EVENT_NAME='release',GITHUB_RUN_ATTEMPT='1',GITHUB_REPOSITORY_ID=r,GITHUB_REPOSITORY=REGISTRY[r],GITHUB_ACTOR_ID=str(cfg['executor']),GITHUB_REF='refs/tags/'+a['tag'],GITHUB_RUN_ID='999',GITHUB_SHA=a['target'],observed_at=FINISH)
        label,receipt=source_event(event,ctx,cfg,pin(cfg),self.ms()['journal']);self.assertEqual(label,MILESTONE_RECEIPT)
        raw=json.dumps(receipt,sort_keys=True);n=dict(schema=label,intent=i['origin_pin'],repository=r,release=a['draft'],tag=a['tag'],target=a['target'],prerelease=a['prerelease'],published_at=PUBLISHED,executor=cfg['executor'],actor=cfg['executor'],triggering_actor=cfg['executor'],run='999',job='997',workflow_sha=cfg['receipt_ref'],attempt=1,event='release',started_at=CREATED,completed_at=FINISH,receipt=raw)
        self.originals[i['origin_pin']]=n
        src=self.inv['sources'][r];src['releases'].append(dict(id=a['draft'],tag=a['tag'],draft=False,prerelease=a['prerelease'],published_at=PUBLISHED));src['releases'].sort(key=lambda x:int(x['id']));src['tags'][a['tag']]=dict(type='commit',sha=a['target'],target=a['target']);return raw
    def test_zero_and_disabled_continuity(self):
        old=self.state();self.zero();new=self.state();self.assertEqual(old[0]['credits'],new[0]['credits']);self.assertEqual({k:v for k,v in old[1]['metrics'].items() if k!='RELEASES'},{k:v for k,v in new[1]['metrics'].items() if k!='RELEASES'});self.assertEqual(new[3][4],old[3][4]);self.assertEqual(new[3][-1]['lanes']['COMMITS'],old[3][-1]['lanes']['COMMITS'])
        self.assertEqual(rt.consumer_state(self.t.s.current()[1])['credits']['RELEASES'],{});self.t.e.pop(CONTROL_ENV);self.step(LATER);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
    def test_crash_recovery_adoption_and_promotion(self):
        k,a=self.begin();r=a['repository'];self.t.svc.at=rb.ATTEMPT;outer=self
        class P:
            calls=0
            def publish(self,*args):
                self.calls+=1;args[-1]();outer.assertIsNotNone(outer.ms()['journal']['intents'][k]['attempt']);outer.make_original(k,a);raise OSError('synthetic response lost')
        p=P();l=self.lane()
        with self.assertRaisesRegex(OSError,'response lost'):l.journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'attempt',r,k,publisher=p)
        self.assertEqual(l.journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'attempt',r,k,publisher=p)[1],'RECONCILE_ONLY');self.assertEqual(p.calls,1)
        self.assertIn('MILESTONES_QUALIFIED',self.step(LATER)[1]);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],23);s=self.ms();self.assertTrue(s['journal']['intents'][k]['resolution']['native']['prerelease']);self.assertEqual(len(s['adopted']),1)
        self.inv['sources'][r]['releases'][-1]['prerelease']=False
        self.step(LATER);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],23);self.assertEqual(self.ms()['adopted'],s['adopted']);self.assertEqual(self.ms()['journal']['intents'][k],s['journal']['intents'][k])
    def test_script_entrypoint_uses_canonical_runtime(self):
        import runpy
        from unittest.mock import patch
        with patch.object(rt,'main') as entry:
            runpy.run_path(str(Path(rt.__file__)),run_name='__main__')
            entry.assert_called_once_with()

    def test_pending_recovery_is_not_reported_qualified(self):
        from unittest.mock import patch
        k,a=self.begin(False);r=a['repository'];self.t.svc.at=rb.ATTEMPT
        class P:
            def publish(self,*args):args[-1]()
        self.lane().journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'attempt',r,k,publisher=P())
        _,status=self.step(LATER)
        self.assertIn('MILESTONES_HOLD_ORIGINAL',status)
        self.assertIsNone(self.ms()['journal']['intents'][k]['resolution'])
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
        with patch.object(self,'original',side_effect=ValueError('synthetic recovery fault')):
            _,status=self.step(LATER)
        self.assertIn('MILESTONES_HOLD_RECOVERY_EXCEPTION',status)
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
        self.make_original(k,a)
        _,status=self.step(LATER)
        self.assertIn('MILESTONES_QUALIFIED',status)
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],23)

    def test_control_drift_zero_and_pending(self):
        self.pin='e'*64;self.step(rb.ZERO);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],19)
    def test_pilot_and_unbound_credit_rejected(self):
        self.zero();c=RecoveryCodec();f=self.t.s.current()[1];q=c.unseal(f[STATE]);q[KEY]['state']['journal']['pilot_seal']={}
        with self.assertRaises(ValueError):rt.read_runtime(dict(f,**{STATE:c.seal(q)}))
        q=c.unseal(f[STATE]);q['credits']['RELEASES']['e'*64]={'fact':'a'*64,'decision':'b'*64,'native':'c'*64}
        with self.assertRaises(ValueError):rt.read_runtime(dict(f,**{STATE:c.seal(q)}))
    def test_revoked_lane_and_read_only_recovery(self):
        k,a=self.begin(False);r=a['repository'];self.t.svc.at=rb.ATTEMPT;outer=self
        class P:
            def publish(self,*args):args[-1]();outer.make_original(k,a)
        self.lane().journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'attempt',r,k,publisher=P());self.update(status='REVOKED',armed=[])
        self.step(LATER);s=self.ms();self.assertIsNotNone(s['journal']['intents'][k]['resolution']);self.assertFalse(s['adopted']);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
        with self.assertRaises(ValueError):self.lane().journal(self.t.svc.storage,self.t.svc.output,LATER,'intent',r,a['run'])
    def test_eight_config_one_armed(self):
        for r in REGISTRY:
            b=dict(self.bundle,armed=[r]);bundle_checked(b,pin(b))
        b=dict(self.bundle,armed=list(REGISTRY));self.assertRaises(ValueError,bundle_checked,b,pin(b))

    def test_pending_output_recovery_before_acquisition(self):
        from unittest.mock import patch
        t=self.t
        with patch.object(t.svc.output,'save',side_effect=OSError('synthetic pending output')):
            with self.assertRaisesRegex(OSError,'pending output'):self.step(rb.ZERO)
        with self.assertRaises(ValueError):rt.consumer_state(t.s.current()[1])
        t.svc.fail_observation=True
        _,status=self.step(LATER);self.assertEqual(status,'RECOVERED_ONLY');self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)
        self.assertEqual(rt.consumer_state(t.s.current()[1])['credits']['RELEASES'],{})

    def test_late_control_drift_drops_only_milestone_seal(self):
        from unittest.mock import patch
        t=self.t;old=t.s.current()[1];original=t.svc.storage.base.save
        def drift(expected,files,**kw):
            self.pin='e'*64;return original(expected,files,**kw)
        with patch.object(t.svc.storage.base,'save',side_effect=drift):
            _,status=self.step(rb.ZERO)
        self.assertIn('HOLD_CONTROL_DRIFT',status);self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],19)
        self.assertEqual(self.state()[0]['credits'],rt.read_runtime(old)[0]['credits'])

    def test_rebind_preserves_milestone_and_commits_history(self):
        from unittest.mock import patch
        self.zero();t=self.t;prior=self.state();old=self.ms();previous=deepcopy(t.cc);newhead='9'*40
        t.e.pop(CONTROL_ENV);t.e.update(RECOVERY_DB_HEAD=newhead,GITHUB_SHA=newhead,GITHUB_WORKFLOW_SHA=newhead)
        successor=dict(previous,candidate=newhead,generation=previous['generation']+1,previous=pin(previous))
        ctl=dict(a2.control(t.e,t.m,successor),schema='mc01-runtime-control/2',technical_rebind=previous)
        t.svc.set(ctl,t.m);t.svc.at=LATER
        def providers(rest,en,capture):return {rb.DES:a2.PublicOriginal(t.f.x.f.peer.des.prs,capture)}
        with patch('mc01_prod_a.providers',side_effect=providers):_,status=rt.intake(a2.event(),t.e,t.svc)
        self.assertIn('QUALIFIED',status);new=self.state();self.assertEqual(new[0]['credits'],prior[0]['credits']);self.assertEqual(self.ms(),old)
        self.assertEqual(new[3][-1]['lanes']['COMMITS']['generation'],previous['generation']+1)
        bad=dict(successor,authority_root='8'*64)
        with self.assertRaises(ValueError):rt.check_rebind(previous,bad,prior[3][-1]['lanes']['COMMITS'])

    def test_cancel_before_attempt(self):
        k,a=self.begin();r=a['repository'];self.t.svc.at=rb.ATTEMPT;cancel=dict(a,operation='CANCEL',run='992',at=rb.ATTEMPT);self.auth['992']=cancel
        self.lane().journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'cancel',r,k,cancel_run='992')
        self.assertEqual(self.ms()['journal']['intents'][k]['resolution']['status'],'CANCELLED');self.assertIsNone(self.ms()['journal']['intents'][k]['attempt'])
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],22)

    def test_native_original_verifier_uses_v2_receipt(self):
        from mc01_rb_native import acquire
        k,a=self.begin(repo='1472046653');r=a['repository'];self.t.svc.at=rb.ATTEMPT;outer=self
        class P:
            def publish(self,*args):args[-1]();outer.make_original(k,a)
        self.lane().journal(self.t.svc.storage,self.t.svc.output,rb.ATTEMPT,'attempt',r,k,publisher=P())
        i=self.ms()['journal']['intents'][k];c=i['origin']['config'];n=self.originals[i['origin_pin']]
        run=dict(id=int(n['run']),workflow_id=int(c['receipt_workflow']),path=c['receipt_caller'],event='release',run_attempt=1,status='completed',conclusion='success',repository={'id':int(r)},head_repository={'id':int(r)},actor={'id':c['executor']},triggering_actor={'id':c['executor']},head_sha=a['target'],created_at=CREATED,referenced_workflows=[dict(sha=c['receipt_ref'],path='BeerBelgio/Digital-EcoSystem/'+c['receipt_reusable']+'@'+c['receipt_ref'])])
        job=dict(id=int(n['job']),run_id=int(n['run']),name=c['receipt_job'],head_sha=a['target'],conclusion='success',started_at=CREATED,completed_at=FINISH)
        from types import SimpleNamespace
        class A:
            repo=r;name=REGISTRY[r];base='/repos/'+REGISTRY[r]
            def guard(self):return {'id':r,'payload':{'full_name':self.name,'private':False,'archived':False,'default_branch':'main'}}
            def head(self):return a['target']
            def get(self,path):return SimpleNamespace(body=run)
            def pages(self,path,**kw):return ([job],{}) if path.endswith('/jobs') else ([run],{'total_count':1})
            def stable(self,fn):return fn()
        class Proof:
            def read_blob(self,*args):return RAW
            def read_source_blob(self,*args):return RAW
            def read_receipt(self,ad,jobid,label):outer.assertEqual(label,MILESTONE_RECEIPT);return n['receipt']
        self.assertEqual(acquire(A(),i,Proof(),LATER),n)
        broken=deepcopy(n);broken['receipt']=json.dumps(dict(json.loads(n['receipt']),prerelease=False));self.originals[i['origin_pin']]=broken
        with self.assertRaises(ValueError):self.lane().journal(self.t.svc.storage,self.t.svc.output,LATER,'resolve',r,k)

class NativeSeams(unittest.TestCase):
    def test_native_inventory_eight_and_draft_visibility(self):
        from mc01_milestone_native import stable_scan
        from mc01_prod_source import Api
        inv=deepcopy(OBS);bases={'/repos/'+v['locator']:(r,v) for r,v in inv['sources'].items()};visibility=True
        def exchange(method,path,headers,data):
            self.assertEqual(method,'GET');self.assertIsNone(data)
            base=next(x for x in sorted(bases,key=len,reverse=True) if path==x or path.startswith(x+'/'));r,src=bases[base];p=path[len(base):].split('?')[0]
            if p=='':out=dict(id=int(r),full_name=src['locator'],private=False,archived=False,default_branch='main',permissions={'push':visibility})
            elif p=='/git/ref/heads/main':out=dict(ref='refs/heads/main',object=dict(type='commit',sha=src['head']))
            elif p=='/releases':out=[dict(id=int(x['id']),tag_name=x['tag'],draft=x['draft'],prerelease=x['prerelease'],published_at=x['published_at']) for x in src['releases']]
            elif p=='/git/matching-refs/tags':out=[dict(ref='refs/tags/'+t,object=dict(type=x['type'],sha=x['sha'])) for t,x in src['tags'].items()]
            elif p=='/tags':out=[dict(name=t,commit=dict(sha=x['target'])) for t,x in src['tags'].items()]
            else:self.fail(path)
            return 200,{},json.dumps(out).encode()
        self.assertEqual(stable_scan(Api('SYNTHETIC',exchange=exchange,read_only=True,budget=500),draft_visibility=True),inv)
        visibility=False
        with self.assertRaisesRegex(ValueError,'draft visibility'):stable_scan(Api('SYNTHETIC',exchange=exchange,read_only=True,budget=500),draft_visibility=True)
        with self.assertRaises(ValueError):stable_scan(Api('SYNTHETIC',exchange=exchange))

    def test_exact_native_workflow_bytes_all_eight(self):
        import base64,hashlib
        from mc01_prod_source import OriginalProofs,Api
        proof=RAW;blob=hashlib.sha1(b'blob '+str(len(proof)).encode()+b'\0'+proof).hexdigest();head='1'*40
        paths={'42':'.github/workflows/mc01-controlled-publish.yml','43':'.github/workflows/mc01-controlled-receipt.yml'}
        ids={v:r for r,v in REGISTRY.items()}
        def exchange(method,path,headers,data):
            self.assertEqual(method,'GET')
            if path[7:] in ids:out=dict(id=int(ids[path[7:]]),full_name=path[7:],archived=False,private=False,default_branch='main')
            elif '/actions/workflows/' in path:
                ident=path.split('/')[-1];out=dict(id=int(ident),path=paths[ident],state='active')
            elif path.endswith('/git/ref/heads/main'):out={'object':{'sha':head}}
            elif '/contents/' in path:out=dict(type='file',path=path.split('/contents/')[1].split('?')[0],sha=blob,content=base64.b64encode(proof).decode())
            else:self.fail(path)
            return 200,{},json.dumps(out).encode()
        reader=Api('fixture',read_only=True,exchange=exchange,budget=500);original=OriginalProofs(reader,'s',reader,'c',None)
        for r in REGISTRY:
            cfg=dict(schema=MILESTONE_CONFIG,repository=r,workflow_id='42',workflow_sha=head,dispatch_workflow_sha256=HASH,receipt_workflow='43',receipt_caller=paths['43'],receipt_caller_sha256=HASH,receipt_ref=head,receipt_reusable='.github/workflows/mc01-controlled-receipt-v1.yml',receipt_verifier=HASH)
            self.assertTrue(original.source_ready(cfg))

    def test_actual_one_patch_prerelease_profile_and_promotion(self):
        from mc01_prod_source import Api, SourcePublisher
        r='1432354652';repo=REGISTRY[r];base='/repos/'+repo;target='a'*40
        asset=dict(id=19,name='test',state='uploaded',size=5,digest='sha256:'+'1'*64,content_type='text/plain',label=None)
        row=dict(id=2,draft=True,prerelease=True,tag_name='r2-fixture-only',target_commitish=target,published_at=None,name='fixture',body='synthetic',assets=[asset]);patches=[]
        def exchange(method,path,headers,data):
            if path.startswith('/installation/'):out={'total_count':1,'repositories':[{'id':int(r)}]}
            elif path==base:out=dict(id=int(r),full_name=repo,archived=False,private=False,default_branch='main')
            elif path==base+'/commits/'+target:out={'sha':target}
            elif path==base+'/git/ref/heads/main':out={'object':{'sha':target}}
            elif path==base+'/git/ref/tags/'+row['tag_name']:
                if row['draft']:return 404,{},b'{}'
                out={'ref':'refs/tags/'+row['tag_name'],'object':{'type':'commit','sha':target}}
            elif path.startswith(base+'/releases/2/assets?'):out=[asset]
            elif path.startswith(base+'/releases?'):out=[row]
            elif path==base+'/releases/2':
                if method=='PATCH':patches.append(path);row.update(draft=False,published_at=PUBLISHED)
                out=row
            else:self.fail(path)
            return 200,{},json.dumps(out).encode()
        cfg={'schema':MILESTONE_CONFIG,'repository':r};p=SourcePublisher(Api('fixture',exchange=exchange),r,cfg)
        a=dict(schema=MILESTONE_AUTH,repository=r,draft='2',tag=row['tag_name'],target=target,prerelease=True);a['draft_digest']=draft_checked(row,a)
        p.publish(r,a,a['draft_digest'],lambda:None);self.assertEqual(len(patches),1);self.assertTrue(row['prerelease'])
        row['prerelease']=False;self.assertEqual(p.source.published_digest('2',a),a['draft_digest'])
        with self.assertRaises(ValueError):p.publish(r,a,a['draft_digest'],lambda:None)
