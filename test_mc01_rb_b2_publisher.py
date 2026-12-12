"""B2 publisher/producers exercised through fake HTTP, no real publication.
Actual GitFiles/CAS via the RB fixture, with the pilot environment guard
patched ONLY in the test. All upstream records are synthetic.
"""
import json,os,unittest,hashlib
from copy import deepcopy
from unittest.mock import patch
from mc01_candidate import OWNER,pin,Blocked
from mc01_rb_intents import dispatch,draft_checked,request_key
from mc01_rb_state import authorize,read_rb
from mc01_rb_publisher import Api,Source,owner_receipt,release_receipt,classify_release_event
from mc01_rb_pilot_storage import PilotStorage,REF,URL
from mc01_rb_pilot import emit
from mc01_recovery import STATE,SNAPSHOT
from mc01_adapters import LOCATORS
from test_mc01_rb import RB,R,AUTH_AT,ATTEMPT,EXEC,REF as SHA
from test_mc01_r import PUBLISHED,LATER
from fixture import A,B,release

class Wire:
    def __init__(self):
        self.row=release(2,draft=True,published_at=None,target_commitish='main')
        self.assets=[dict(id=81,name='artifact.zip',size=12,state='uploaded',digest='sha256:'+'1'*64,label=None,content_type='application/zip')]
        self.tag=None;self.calls=[];self.fail=False;self.repo=LOCATORS[R];self.head=B
    def __call__(self,method,path,headers,data):
        self.calls.append((method,path,data))
        base='/repos/'+self.repo
        p=path.split('?')[0];require=lambda v: self.assert_true(v)
        if p==base:return self.reply(dict(id=int(R),full_name=self.repo,archived=False,private=False,default_branch='main'))
        if p==base+'/releases/2' and method=='PATCH':
            require(json.loads(data)=={'draft':False,'target_commitish':B})
            self.row.update(draft=False,published_at=PUBLISHED,target_commitish=B);self.tag=B
            if self.fail:raise OSError('response lost after mutation')
            return self.reply(self.row)
        if p==base+'/releases/2':return self.reply(self.row)
        if p==base+'/releases/2/assets':return self.reply(self.assets)
        if p==base+'/releases':return self.reply([self.row])
        if p==base+'/git/ref/tags/v2':
            if self.tag is None:return (404,{},b'{}')
            return self.reply(dict(ref='refs/tags/v2',object=dict(type='commit',sha=self.tag)))
        if p==base+'/git/ref/heads/main':return self.reply(dict(ref='refs/heads/main',object=dict(type='commit',sha=self.head)))
        if p==base+'/commits/'+self.head:return self.reply(dict(sha=self.head))
        raise AssertionError('unexpected path '+path)
    def reply(self,x):return 200,{},json.dumps(x).encode()
    def assert_true(self,v):
        if not v:raise AssertionError('wrong PATCH')
    def writes(self):return [x for x in self.calls if x[0]=='PATCH']

class Publisher(unittest.TestCase):
    def setUp(self):
        self.w=Wire();self.source=Source(Api('test-token',exchange=self.w,budget=300),R)
        self.event=dict(sender={'id':OWNER},repository={'id':1471968926},inputs={'source':LOCATORS[R],'draft_tag':'v2'})
    def auth(self):
        return owner_receipt(self.event,self.source,'100','42',SHA,OWNER,AUTH_AT)
    def test_owner_resolves_draft_and_asset_digest(self):
        a=self.auth();self.assertEqual(a['draft'],'2');self.assertEqual(a['target'],B)
        self.assertEqual(a['draft_digest'],draft_checked(self.source.draft('2'),a));self.assertFalse(self.w.writes())
        self.w.assets[0]['digest']='sha256:'+'2'*64
        self.assertNotEqual(a['draft_digest'],draft_checked(self.source.draft('2'),a))
        self.w.assets[0]['digest']=None
        with self.assertRaises(ValueError):self.auth()
    def test_main_and_existing_tag_target_drift(self):
        a=self.auth();self.w.head=A
        self.assertNotEqual(self.source.draft('2')['target_commitish'],a['target'])
        self.w.row['target_commitish']=B;self.w.tag=A
        with self.assertRaises(ValueError):self.source.draft('2')
    def test_api_does_not_follow_redirect_or_retry(self):
        api=Api('test-token',exchange=lambda *_:(302,{'Location':'https://example.invalid'},b'{}'))
        with self.assertRaises(ValueError):api.request('PATCH','/repos/'+LOCATORS[R]+'/releases/2',dict(draft=False,target_commitish=B))
        self.assertEqual(api.requests,1)
        with self.assertRaises(ValueError):api.request('PATCH','/repos/'+LOCATORS[R]+'/releases/2',dict(body='changed'))
        self.assertEqual(api.requests,1)
    def test_pilot_guard_rejects_live_ref(self):
        g=dict(scope='AUTHENTIC_PILOT_ONLY',storage_ref=REF,workflow_sha=SHA,config_pin=pin('config'),control_repository='900001001',control_locator='BeerBelgio/mc01-rb-pilot-custody')
        env=dict(MC01_RB_PILOT_GATE_PIN=pin(g),GITHUB_REPOSITORY_ID='900001001',GITHUB_REPOSITORY='BeerBelgio/mc01-rb-pilot-custody',GITHUB_WORKFLOW_REF='BeerBelgio/mc01-rb-pilot-custody/.github/workflows/mc01-controlled-publish.yml@refs/heads/main',GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_REF='refs/heads/main',
                 GITHUB_SHA=SHA,GITHUB_RUN_ATTEMPT='1',GITHUB_ACTOR_ID=str(OWNER))
        with patch.dict(os.environ,env,clear=False):
            PilotStorage(None,URL,None,REF,(STATE,SNAPSHOT),gate=g,gate_pin=pin(g))
            with self.assertRaises(ValueError):PilotStorage(None,URL,None,'refs/heads/storage',(STATE,SNAPSHOT),gate=g,gate_pin=pin(g))
            with patch.dict(os.environ,{'GITHUB_RUN_ATTEMPT':'2'}):
                with self.assertRaises(ValueError):PilotStorage(None,URL,None,REF,(STATE,SNAPSHOT),gate=g,gate_pin=pin(g))
    def test_actual_cas_publisher_and_native_producer(self):
        f=RB('test_zero_lost_response_increment_replay_and_retention');f.setUp();self.addCleanup(f.doCleanups)
        a=self.auth();c,cp=f.configs[R];b,_,denied=f.boots[R];f.port.auth[a['run']]=a
        gate=dict(config_pin=cp,draft_id='2',draft_tag='v2',target=B)
        original=f.x.store
        # The production gate is not bypassed in the publisher; a test-only
        # patch supplies an isolated local GitFiles destination.
        with patch.object(PilotStorage,'check',return_value=True), patch.object(PilotStorage,'check_publish',return_value=True), patch('mc01_rb_pilot_storage.push_guard',return_value=True):
            store=PilotStorage(original.work,original.address,original.run,original.ref,(STATE,SNAPSHOT),gate=gate,gate_pin=pin(gate))
            f.port.draft=lambda r,d:self.source.draft(d)
            f.port.publish=lambda r,d,tag,target,intent:self.source.publish(store,r,d,tag,target,intent)
            h,k=authorize(store,a,pin(a),c,cp,f.port,AUTH_AT,f.scopes[R],b,denied)
            self.w.fail=True
            with self.assertRaises(OSError):dispatch(store,k,f.port,ATTEMPT)
            self.assertEqual(dispatch(store,k,f.port,ATTEMPT),'RECONCILE_ONLY');self.assertEqual(len(self.w.writes()),1)
            _,_,j=read_rb(store.current()[1]);self.assertIsNotNone(j['intents'][k]['attempt'])
            row=deepcopy(self.w.row);row['assets']=deepcopy(self.w.assets)
            event=dict(action='published',sender={'id':EXEC},repository={'id':int(R),'full_name':LOCATORS[R]},release=row)
            receipt=release_receipt(event,j,'77',B,EXEC,LATER)
            self.assertEqual(receipt['intent'],j['intents'][k]['origin_pin']);self.assertEqual(receipt['draft_digest'],a['draft_digest'])
            event['release']['body']='changed after authorization'
            with self.assertRaises(ValueError):release_receipt(event,j,'77',B,EXEC,LATER)
    def test_alternative_native_event_and_unreserved_publisher(self):
        from mc01_rb_intents import empty
        row=release(3,published_at=PUBLISHED)
        e=dict(action='published',sender={'id':OWNER},repository={'id':int(R),'full_name':LOCATORS[R]},release=row)
        label,v=classify_release_event(e,empty(),'77',B,OWNER,LATER,EXEC)
        self.assertEqual(label,'MC01_RB_ALTERNATIVE_OBSERVED');self.assertEqual(v['id'],'3')
        e['sender']['id']=EXEC
        with self.assertRaises(ValueError):classify_release_event(e,empty(),'77',B,EXEC,LATER,EXEC)
        e['sender']['id']=OWNER;e['release']['prerelease']=True
        self.assertEqual(classify_release_event(e,empty(),'77',B,OWNER,LATER,EXEC)[0],'MC01_RB_OUTSIDE_STABLE_DOMAIN')
    def test_no_patch_without_pilot_storage(self):
        with self.assertRaises(ValueError):self.source.publish(None,R,'2','v2',B,'1'*64)
        self.assertFalse(self.w.writes())
if __name__=='__main__':unittest.main()
