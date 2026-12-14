"""R1 changes only. Native-shaped synthetic readers, memory-only publisher, real local Git CAS."""
import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from mc01_candidate import pin,encode
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_prod_releases import ReleaseLane, V2, INDEX
from mc01_rb_intents import PRODUCT_CONFIG,draft_checked,request_key
from mc01_prod_source import source_event
import mc01_prod_runtime as rt
import test_mc01_rb as rb
import test_mc01_prod_runtime as a2
from test_mc01_r import RAW, HASH, PUBLISHED, FINISH, CREATED
from test_recovery_operational import LATER

class Matrix(TestCase):
    def setUp(self):
        target=a2.Runtime('test_entrypoint_native_increment_revocation_and_renewal')
        target.setUp();self.addCleanup(target.doCleanups)
        self.t=target
        f=target.f.f
        self.f=f
        cfg=deepcopy(target.f.rc)
        cfg['workflow']=target.e['RECOVERY_RUNTIME_WORKFLOW_SHA256']
        configs={}
        for rid,(candidate,_) in f.configs.items():
            c=dict(candidate,schema=PRODUCT_CONFIG,scope='PRODUCTIVE',workflow_sha=target.e['RECOVERY_DB_HEAD'],receipt_caller_sha256=HASH)
            configs[rid]=c
            cfg['sources'][rid]['producer_config']=pin(c)
        self.bundle=dict(schema='mc01-releases-control/1',enrollment=cfg,boundary=f.boundary[0],bootstraps=f.boots,configs=configs,armed=[INDEX])
        self.f.port.read_source_blob=lambda *args:RAW
        self.f.port.source_ready=lambda c:c in self.bundle['configs'].values()
        self.current=pin(self.bundle)
        def releases(e):
            def get(path,token):
                self.assertEqual(path,rt.CONTROL_PATH.rsplit('/',1)[0]+'/MC01_RELEASES_CONTROL')
                self.assertEqual(token,'SYNTHETIC_READ_ONLY_NO_NETWORK')
                return dict(name='MC01_RELEASES_CONTROL',value=encode(self.bundle).decode())
            bundle=rt.read_release_control(e,get)
            return ReleaseLane(bundle,e['MC01_RELEASES_CONTROL_SHA256'],lambda:self.current,
                   f.rest(),f.port,rt.runtime_args(e,target.svc.native()),target.svc.clock)
        target.svc.releases=releases
        self.enable()
    def enable(self):
        self.current=pin(self.bundle);self.t.e['MC01_RELEASES_CONTROL_SHA256']=self.current
    def step(self,at):
        return self.t.apply(at,self.t.cc)
    def state(self):
        return rt.read_runtime(self.t.s.current()[1])
    def begin(self):
        self.step(rb.ZERO)
        self.assertEqual(self.state()[2]['schema'],V2)
        f=self.f;f.draft()
        a=f.authorization();a['draft_digest']=draft_checked(f.port.draft(INDEX,a['draft']),a);f.port.auth[a['run']]=a
        lane=self.t.svc.releases(self.t.e)
        head,key=lane.journal(self.t.svc.storage,self.t.svc.output,rb.AUTH_AT,'intent',INDEX,a['run'])
        return lane,key,a
    def test_zero_receipt_recovery_replay(self):
        lane,key,a=self.begin();t=self.t
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],19)
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['mode'],'BASELINE_DELTA')
        test=self
        class Publisher:
            def publish(self,r,auth,expected,final_guard):
                final_guard()
                j=test.state()[3][6]
                test.assertIsNotNone(j['intents'][key]['attempt'])
                row=next(x for x in test.f.port.peer(r).releases if str(x['id'])==auth['draft'])
                row.update(draft=False,published_at=PUBLISHED)
                # Synthetic native GitHub event, issuer, run and original log. No network.
                cfg=lane.configs[r][0];n=77
                row.setdefault('name',None);row.setdefault('body',None)
                event={'action':'published','release':row,'repository':{'id':int(r),'full_name':rb.LOCATORS[r]},'sender':{'id':rb.EXEC}}
                context=dict(GITHUB_EVENT_NAME='release',GITHUB_RUN_ATTEMPT='1',GITHUB_REPOSITORY_ID=r,
                             GITHUB_REPOSITORY=rb.LOCATORS[r],GITHUB_ACTOR_ID=str(rb.EXEC),GITHUB_REF='refs/tags/'+row['tag_name'],
                             GITHUB_RUN_ID=str(n),GITHUB_SHA=auth['target'],observed_at=FINISH)
                _,record=source_event(event,context,cfg,pin(cfg),j)
                for field,value in [('GITHUB_RUN_ATTEMPT','2'),('GITHUB_REF','refs/heads/main'),('GITHUB_ACTOR_ID','1')]:
                    with test.assertRaises(ValueError):source_event(event,dict(context,**{field:value}),cfg,pin(cfg),j)
                alternate=dict(event,sender={'id':1})
                with test.assertRaises(ValueError):source_event(alternate,dict(context,GITHUB_ACTOR_ID='1'),cfg,pin(cfg),j)
                alternate=dict(alternate,release=dict(row,id=99,tag_name='alternative'))
                test.assertEqual(source_event(alternate,dict(context,GITHUB_ACTOR_ID='1',GITHUB_REF='refs/tags/alternative'),cfg,pin(cfg),j)[0],'OBSERVED_NO_CREDIT')
                test.f.port.runrows[r]=[dict(id=n,workflow_id=int(cfg['receipt_workflow']),path=cfg['receipt_caller'],event='release',run_attempt=1,status='completed',conclusion='success',repository={'id':int(r)},head_repository={'id':int(r)},actor={'id':rb.EXEC},triggering_actor={'id':rb.EXEC},head_sha=auth['target'],created_at=CREATED,referenced_workflows=[dict(sha=cfg['receipt_ref'],path='BeerBelgio/Digital-EcoSystem/'+cfg['receipt_reusable']+'@'+cfg['receipt_ref'])])]
                test.f.port.jobs[n]=[dict(id=177,run_id=n,name=cfg['receipt_job'],head_sha=auth['target'],conclusion='success',started_at=CREATED,completed_at=FINISH)]
                test.f.port.logs[177]=json.dumps(record,sort_keys=True)
                raise OSError('synthetic response lost')
        before=deepcopy(self.state()[0]['credits'])
        with self.assertRaisesRegex(OSError,'response lost'):
            lane.journal(t.svc.storage,t.svc.output,rb.ATTEMPT,'attempt',INDEX,key,publisher=Publisher())
        self.assertEqual(lane.journal(t.svc.storage,t.svc.output,rb.ATTEMPT,'attempt',INDEX,key,publisher=Publisher())[1],'RECONCILE_ONLY')
        # Recovery is performed by intake itself with the source reader.
        self.assertIn('RELEASES_QUALIFIED',self.step(LATER)[1])
        q,doc,_,parts=self.state()
        self.assertEqual(doc['metrics']['RELEASES']['value'],20)
        self.assertEqual(parts[6]['intents'][key]['resolution']['native']['receipt'],self.f.port.logs[177])
        for n in before:
            if n!='RELEASES':self.assertEqual(q['credits'][n],before[n])
        tip=t.s.head();self.assertEqual(self.step(LATER)[0],tip);self.assertEqual(rt.consumer_state(t.s.current()[1]),q)
    def test_disabled_and_technical_successor(self):
        t=self.t;t.e.pop('MC01_RELEASES_CONTROL_SHA256');t.apply(rb.ZERO,t.cc)
        original=self.state()
        prev=deepcopy(t.cc);newhead='9'*40
        t.e.update(RECOVERY_DB_HEAD=newhead,GITHUB_SHA=newhead,GITHUB_WORKFLOW_SHA=newhead)
        cfg=dict(prev,candidate=newhead,generation=2,previous=pin(prev))
        def run(cfg):
            t.svc.set(dict(a2.control(t.e,t.m,cfg),schema='mc01-runtime-control/2',technical_rebind=prev),t.m)
            with patch('mc01_prod_a.providers',side_effect=lambda rest,en,capture:{rb.DES:a2.PublicOriginal(t.f.x.f.peer.des.prs,capture)}):
                return rt.intake(a2.event(),t.e,t.svc)
        self.assertEqual(run(prev)[1],'HOLD')
        self.assertEqual(run(dict(cfg,authority_root='8'*64))[1],'HOLD')
        self.assertEqual(run(cfg)[1],'QUALIFIED')
        q,doc,_,parts=self.state()
        self.assertEqual(q['credits'],original[0]['credits']);self.assertEqual(parts[0],original[3][0])
        self.assertEqual(parts[4],original[3][4]);self.assertEqual(parts[-1]['lanes']['COMMITS']['history'][0],original[3][-1]['lanes']['COMMITS']['history'][0])
        t.f.x.add_first();t.svc.at=a2.AFTER
        self.assertEqual(run(cfg)[1],'QUALIFIED')
        self.assertEqual(self.state()[1]['metrics']['COMMITS']['value'],1372)
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],19)

    def test_control_drift_and_pilot_rejection(self):
        self.current='f'*64
        self.assertIn('RELEASES_HOLD',self.step(rb.ZERO)[1])
        self.assertEqual(self.state()[2]['schema'],rt.SCHEMA)
        self.bundle['configs'][INDEX]['scope']='ISOLATED_ONLY';self.enable()
        self.assertIn('RELEASES_HOLD',self.step(rb.ZERO)[1])

    def test_real_hosted_release_services(self):
        from contextlib import contextmanager
        from pathlib import Path
        t=self.t;e=dict(t.e,MC01_RELEASES_SOURCE_READ_TOKEN='TEST_SOURCE_ONLY')
        def native(path,token):
            if path.endswith('/git/ref/heads/main'):return {'object':{'sha':e['RECOVERY_DB_HEAD']}}
            if path.endswith('/variables/MC01_RELEASES_CONTROL'):
                self.assertEqual(token,e['MC01_CONTROL_READ_TOKEN'])
                return {'name':'MC01_RELEASES_CONTROL','value':encode(self.bundle).decode()}
            self.assertTrue(path.endswith('/actions/runs/'+e['GITHUB_RUN_ID']))
            return a2.run(e)
        @contextmanager
        def sandbox(repo,token):
            yield Path('/synthetic'),rt.URL,lambda *args,**kw:None
        def checkout(args,**kw):
            return e['RECOVERY_DB_HEAD']+'\n' if 'rev-parse' in args else b''
        with patch.object(rt,'verify_repository'),patch.object(rt,'get_json',side_effect=native),patch.object(rt,'github_workspace',sandbox),patch.object(rt.subprocess,'check_output',side_effect=checkout):
            with rt.hosted(a2.event(),e) as services:
                self.assertIs(type(services.storage),rt.Port)
                self.assertIs(type(services.output),rt.Port)
                lane=services.releases(e)
                lane.fresh()
                self.assertTrue(lane.proofs.source_api.read_only)
                self.assertTrue(lane.proofs.central_api.read_only)
                self.assertEqual(lane.proofs.source_credential,e['MC01_RELEASES_SOURCE_READ_TOKEN'])
                self.assertFalse(hasattr(services,'publish'))
                with self.assertRaises(ValueError):
                    services.releases(dict(e,MC01_RELEASES_SOURCE_READ_TOKEN=e['GH_TOKEN']))

    def test_denials_crash_and_revoked_recovery_window(self):
        lane,key,auth=self.begin()
        t=self.t;before=t.s.head()
        self.assertEqual(self.state()[3][6]['intents'][key]['attempt'],None)
        denied=deepcopy(lane.bundle);denied['armed']=[]
        self.bundle=denied;self.enable()
        revoked_arm=t.svc.releases(t.e)
        with self.assertRaises(ValueError):revoked_arm.journal(t.svc.storage,t.svc.output,rb.ATTEMPT,'attempt',INDEX,key,publisher=object())
        self.assertEqual(t.s.head(),before)
        self.bundle=lane.bundle;self.enable()
        class Crash:
            calls=0
            def publish(self,*args):
                self.calls+=1
                raise OSError('crashed before sending')
        port=Crash()
        with self.assertRaises(OSError):lane.journal(t.svc.storage,t.svc.output,rb.ATTEMPT,'attempt',INDEX,key,publisher=port)
        self.assertEqual(port.calls,1)
        self.assertEqual(lane.journal(t.svc.storage,t.svc.output,rb.ATTEMPT,'attempt',INDEX,key,publisher=port)[1],'RECONCILE_ONLY')
        self.assertEqual(port.calls,1)
        cfg=self.bundle['enrollment']
        self.bundle=dict(self.bundle,enrollment=dict(cfg,generation=2,previous=pin(cfg),status='REVOKED'))
        self.enable();rev=t.svc.releases(t.e)
        self.assertEqual(rev.journal(t.svc.storage,t.svc.output,LATER,'resolve',INDEX,key)[1],'HOLD_ORIGINAL')
        with self.assertRaises(ValueError):rev.journal(t.svc.storage,t.svc.output,LATER,'intent',INDEX,auth['run'])
        self.assertIn('RELEASES_REVOKED_OR_EXPIRED',self.step(LATER)[1])
        self.assertIsNotNone(self.state()[3][6]['intents'][key]['attempt'])
        self.assertEqual(self.state()[0]['credits']['RELEASES'],{})

    def test_mixed_versions_consumer_and_stale_owner(self):
        lane,key,auth=self.begin();t=self.t
        c=RecoveryCodec();files=t.s.current()[1];q=c.unseal(files[STATE])
        for version in ('mc01-productive-runtime-state/99',rt.SCHEMA):
            bad=deepcopy(q);bad[rt.KEY]['schema']=version
            with self.assertRaises(ValueError):rt.consumer_state(dict(files,**{STATE:c.seal(bad)}))
        bad=deepcopy(q);bad['public_pin']='f'*64
        with self.assertRaises(ValueError):rt.consumer_state(dict(files,**{STATE:c.seal(bad)}))
        self.assertEqual(rt.consumer_state(files)['credits']['RELEASES'],{})
        for change in ({'actor':1},{'attempt':2},{'workflow_sha':'0'*40},{'workflow_id':'8'},{'draft_digest':'4'*64}):
            self.f.port.auth[auth['run']]=dict(auth,**change)
            with self.assertRaises(ValueError):lane.journal(t.svc.storage,t.svc.output,rb.AUTH_AT,'intent',INDEX,auth['run'])
        self.f.port.auth[auth['run']]=auth
        self.f.port.peer(INDEX).releases.append(dict(self.f.port.draft(INDEX,auth['draft']),id=31337,draft=False,published_at=PUBLISHED))
        self.assertIn('RELEASES_HOLD',self.step(LATER)[1])
        self.assertIn(key,self.state()[3][6]['conflicts'])
        self.assertEqual(self.state()[1]['metrics']['RELEASES']['value'],19)

    def test_late_release_control_loss_keeps_commits_and_no_source_write(self):
        t=self.t; original=t.svc.storage.base.save
        def drift(expected,files,**kwargs):
            self.current='e'*64
            return original(expected,files,**kwargs)
        with patch.object(t.svc.storage.base,'save',side_effect=drift):
            _,status=self.step(rb.ZERO)
        self.assertEqual(status,'QUALIFIED RELEASES_HOLD_CONTROL')
        self.assertEqual(self.state()[2]['schema'],rt.SCHEMA)
        self.assertEqual(self.state()[3][-1]['lanes']['COMMITS']['generation'],1)
        self.assertEqual(self.state()[3][-1]['lanes']['RELEASES']['generation'],0)

    def test_historical_native_id_tag_and_expiry(self):
        from mc01_rb_intents import add,empty
        lane,key,auth=self.begin()
        c,cp=lane.configs[INDEX];scope=self.f.scopes[INDEX]
        draft=self.f.port.draft(INDEX,auth['draft'])
        boot,_,denied=self.f.boots[INDEX]
        for historical,blocked in [(dict(boot,tags=[auth['tag']]),[]),(dict(boot,releases=[{'id':auth['draft']}]),[]),(boot,[auth['draft']])]:
            cfg=dict(c,bootstrap_pin=pin(historical),denied_pin=pin(blocked))
            with self.assertRaisesRegex(ValueError,'historical draft/tag'):
                add(empty(),auth,pin(auth),cfg,pin(cfg),draft,rb.AUTH_AT,scope,historical,blocked)
        self.t.svc.at=c['expires']
        with self.assertRaises(ValueError):
            lane.journal(self.t.svc.storage,self.t.svc.output,c['expires'],'attempt',INDEX,key,publisher=object())
        self.assertIsNone(self.state()[3][6]['intents'][key]['attempt'])

class PublisherTransport(TestCase):
    def test_actual_source_publisher_binds_asset_and_one_patch(self):
        from mc01_prod_source import Api, SourcePublisher
        from mc01_adapters import LOCATORS
        from fixture import B
        repo=LOCATORS[INDEX];base='/repos/'+repo
        asset=dict(id=19,name='test',state='uploaded',size=5,digest='sha256:'+'1'*64,content_type='text/plain',label=None)
        release=dict(id=2,draft=True,prerelease=False,tag_name='v2',target_commitish=B,published_at=None,name='v2',body='synthetic',assets=[asset])
        patches=[]
        def exchange(method,path,headers,data):
            if path.startswith('/installation/'):result={'total_count':1,'repositories':[{'id':int(INDEX)}]}
            elif path==base:result=dict(id=int(INDEX),full_name=repo,archived=False,private=False,default_branch='main')
            elif path==base+'/commits/'+B:result={'sha':B}
            elif path==base+'/git/ref/heads/main':result={'object':{'sha':B}}
            elif path==base+'/git/ref/tags/v2':
                if release['draft']:return 404,{},b'{}'
                result={'ref':'refs/tags/v2','object':{'type':'commit','sha':B}}
            elif path.startswith(base+'/releases/2/assets?'):result=[asset]
            elif path.startswith(base+'/releases?'):result=[release]
            elif path==base+'/releases/2':
                if method=='PATCH':
                    self.assertEqual(json.loads(data),dict(draft=False,tag_name='v2',target_commitish=B))
                    patches.append(path);release.update(draft=False,published_at=PUBLISHED)
                result=release
            else:self.fail(path)
            return 200,{},json.dumps(result).encode()
        publisher=SourcePublisher(Api('fixture',exchange=exchange),INDEX)
        auth=dict(repository=INDEX,draft='2',tag='v2',target=B)
        auth['draft_digest']=draft_checked(release,auth)
        with self.assertRaises(ValueError):publisher.publish(INDEX,auth,'0'*64,lambda:None)
        self.assertFalse(patches)
        publisher.publish(INDEX,auth,auth['draft_digest'],lambda:None)
        with self.assertRaises(ValueError):publisher.publish(INDEX,auth,auth['draft_digest'],lambda:None)
        self.assertEqual(len(patches),1)

class I10Reader(TestCase):
    def test_pinned_published_input(self):
        import os
        from pathlib import Path
        import hashlib
        root=Path(os.environ['R1_I10_DIR'])
        raw=(root/'state').read_bytes();snapshot=(root/'snapshot').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'232445bea4c09f5fd4cac4e29e98e1efa4ec7ab81f5a8b9a903e11ff2a3f1b13')
        self.assertEqual(hashlib.sha256(snapshot).hexdigest(),'4cf6bcbe401347527b34c170416cbbd71fde51166463c59f49d16c8e7db11812')
        files={STATE:raw,SNAPSHOT:snapshot}
        before=dict(files)
        core,doc,meta,parts=rt.read_runtime(files)
        self.assertEqual(json.loads(raw)['sha256'],'fead1d64aca2b083bf0529da6d854f3890900fa53b9459c984c146025309c8ea')
        self.assertEqual(rt.consumer_state(files),core)
        self.assertEqual(meta['schema'],rt.SCHEMA)
        self.assertEqual(len(core['credits']['MERGES']),13);self.assertEqual(len(core['credits']['COMMITS']),6)
        self.assertEqual(doc['metrics']['RELEASES']['value'],19);self.assertFalse(core['credits']['RELEASES'])
        self.assertEqual(len(parts[0]['origins']['COMMITS']),2);self.assertEqual(len(parts[4]['receipts']),2)
        self.assertEqual(len(parts[-1]['lanes']['COMMITS']['exclusions']),3)
        self.assertEqual(len(parts[2]['lanes']['RELEASES']['archive']),17)
        self.assertEqual(core['public_pin'],rt.sha(snapshot));self.assertEqual(files,before)

class OriginalSourceReadiness(TestCase):
    def test_native_bytes_required_for_all_producers(self):
        from mc01_prod_source import OriginalProofs,Api
        import base64,hashlib
        from mc01_adapters import LOCATORS
        proof=RAW;blob=hashlib.sha1(b'blob '+str(len(proof)).encode()+b'\0'+proof).hexdigest()
        sha='1'*40
        paths={'42':'.github/workflows/mc01-controlled-publish.yml','43':'.github/workflows/mc01-controlled-receipt.yml'}
        cfg=dict(repository=INDEX,workflow_id='42',workflow_sha=sha,dispatch_workflow_sha256=HASH,receipt_workflow='43',
                 receipt_caller=paths['43'],receipt_caller_sha256=HASH,receipt_ref=sha,receipt_reusable='.github/workflows/mc01-controlled-receipt-v1.yml',receipt_verifier=HASH)
        def exchange(method,path,headers,data):
            self.assertEqual(method,'GET')
            if path=='/repos/'+LOCATORS[INDEX]:result=dict(id=int(INDEX),full_name=LOCATORS[INDEX],archived=False,private=False,default_branch='main')
            elif '/actions/workflows/' in path:
                ident=path.split('/')[-1];result=dict(id=int(ident),path=paths[ident],state='active')
            elif path.endswith('/git/ref/heads/main'):result={'object':{'sha':sha}}
            elif '/contents/' in path:result=dict(type='file',path=path.split('/contents/')[1].split('?')[0],sha=blob,content=base64.b64encode(proof).decode())
            else:self.fail(path)
            return 200,{},json.dumps(result).encode()
        reader=Api('fixture',read_only=True,exchange=exchange)
        original=OriginalProofs(reader,'s',reader,'c',None)
        self.assertTrue(original.source_ready(cfg))
        with self.assertRaises(ValueError):original.source_ready(dict(cfg,receipt_caller_sha256='0'*64))
