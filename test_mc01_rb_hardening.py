"""Hardening regressions: no real tokens, repositories, network writes.
Local GitFiles/CAS and the original-shaped RB fixture remain real application code.
"""
import json,os,unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from mc01_candidate import OWNER,SOURCES,pin
from mc01_rb_pilot_scope import CUSTODY,SANDBOX,source_locator,control_identity,seal
from mc01_rb_pilot_storage import PilotStorage,REF,URL,PUBLISH,RECOVER,push_guard
from mc01_rb_publisher import Api,Source,owner_receipt,release_receipt
from mc01_rb_pilot_seed import prepare
from mc01_rb_intents import dispatch,request_key
from mc01_rb_state import authorize,read_rb
from mc01_rb_recover import recover
from mc01_recovery import STATE,SNAPSHOT
from test_mc01_rb import RB,R,AUTH_AT,ATTEMPT,EXEC,REF as SHA
from test_mc01_r import LATER
from test_mc01_i3_prepare import AFTER
from test_mc01_rb_b2_publisher import Wire
from fixture import B
CID='900001001';SID='900001002' # TEST ONLY, never install or treat as assigned IDs

class Hardening(unittest.TestCase):
    def config(self,kind='PRODUCT'):
        f=RB('test_zero_lost_response_increment_replay_and_retention');f.setUp();self.addCleanup(f.doCleanups)
        old,_=f.configs[R];b,_,denied=f.boots[R];s=f.scopes[R]
        c=dict(old,control_repository=CID,control_locator=CUSTODY,pilot_kind=kind,
               source_locator=SANDBOX if kind=='SANDBOX' else 'BeerBelgio/index-html')
        if kind=='SANDBOX':
            c['repository']=SID;s=dict(s,repository=SID,represented=[],review=[],transition=[]);b=dict(b,repository=SID,releases=[],tags=[]);denied=[]
            c.update(scope_pin=pin(s),bootstrap_pin=pin(b),denied_pin=pin(denied))
        cp=pin(c);bundle=dict(config=c,scope=s,bootstrap=b,denied=denied)
        # use existing local fixture and preserve its snapshot bytes
        tip,files=f.x.store.current();raw=prepare(files,c,cp,bundle,pin(bundle))
        f.x.store.save(tip,raw)
        return f,c,cp,bundle
    def gate(self,c,cp):
        return dict(scope='AUTHENTIC_PILOT_ONLY',storage_ref=REF,control_repository=CID,control_locator=CUSTODY,
                    workflow_sha=SHA,config_pin=cp,draft_id='2',draft_tag='v2',target=B)
    def test_ref_and_repository_negative_before_transport(self):
        calls=[]
        g=dict(scope='AUTHENTIC_PILOT_ONLY',storage_ref=REF,control_repository=CID,control_locator=CUSTODY,workflow_sha=SHA,config_pin=pin('config'))
        env=dict(MC01_RB_PILOT_GATE_PIN=pin(g),GITHUB_REPOSITORY_ID=CID,GITHUB_REPOSITORY=CUSTODY,GITHUB_EVENT_NAME='schedule',
                 GITHUB_WORKFLOW_REF=CUSTODY+'/'+RECOVER+'@refs/heads/main',GITHUB_REF='refs/heads/main',GITHUB_SHA=SHA,GITHUB_RUN_ATTEMPT='1')
        with patch.dict(os.environ,env):
            st=PilotStorage(None,URL,lambda *a,**k:calls.append(a),REF,(STATE,SNAPSHOT),gate=g,gate_pin=pin(g))
            with self.assertRaises(ValueError):st.check_publish()
            for url in ['https://github.com/BeerBelgio/DataBrag.git','https://github.com/BeerBelgio/DiGEST.git','https://github.com/BeerBelgio/BeerBelgio.git','https://github.com/BeerBelgio/Digital-EcoSystem.git']:
                with self.assertRaises(ValueError):PilotStorage(None,url,None,REF,(STATE,SNAPSHOT),gate=g,gate_pin=pin(g))
                with self.assertRaises(ValueError):st.g('push','--porcelain',url,SHA+':'+REF)
            for ref in ['refs/heads/main','refs/heads/storage','refs/heads/snapshot-output','refs/heads/recovery-shadow']:
                with self.assertRaises(ValueError):st.g('push','--porcelain',URL,SHA+':'+ref)
            with self.assertRaises(ValueError):st.g('push','--force',URL,SHA+':'+REF)
            self.assertEqual(calls,[])
            with patch.dict(os.environ,{'GITHUB_REPOSITORY_ID':'1471968926'}):
                with self.assertRaises(ValueError):st.check()
            with patch.dict(os.environ,{'GITHUB_WORKFLOW_REF':CUSTODY+'/'+PUBLISH+'@refs/heads/main'}):
                with self.assertRaises(ValueError):st.check()
    def test_read_only_api_blocks_patch_before_exchange(self):
        calls=[];a=Api('test-token',read_only=True,exchange=lambda *x:calls.append(x))
        with self.assertRaises(ValueError):a.request('PATCH','/repos/BeerBelgio/index-html/releases/2',dict(draft=False,target_commitish=B))
        self.assertEqual(calls,[]);self.assertEqual(a.requests,0)
    def test_sandbox_distinct_identity_and_no_credit(self):
        f,c,cp,b=self.config('SANDBOX');self.assertNotIn(SID,SOURCES);self.assertEqual(source_locator(c),SANDBOX)
        with self.assertRaises(ValueError):source_locator(dict(c,repository=R))
        with self.assertRaises(ValueError):control_identity(dict(c,control_repository=SID))
        with self.assertRaises(ValueError):source_locator(dict(c,repository='1471968926'))
        w=Wire();w.repo=SANDBOX
        # exact explicit ID returned by native-shaped repository metadata
        original=w.__call__
        def wire(method,path,h,data):
            if path=='/repos/'+SANDBOX:return w.reply(dict(id=int(SID),full_name=SANDBOX,archived=False,private=False,default_branch='main'))
            return original(method,path,h,data)
        src=Source(Api('test-token',exchange=wire,budget=300),SID,c)
        e=dict(sender={'id':OWNER},repository={'id':int(CID)},inputs={'source':SANDBOX,'draft_tag':'v2'})
        a=owner_receipt(e,src,'100','42',SHA,OWNER,AUTH_AT)
        class Port:
            scope='ISOLATED_ONLY'
            def control_ready(self,r,p):return r==SID and p==cp
            def authorization(self,*args):return a
            def draft(self,r,d):return src.draft(d)
        h,k=authorize(f.x.store,a,pin(a),c,cp,Port(),AUTH_AT,b['scope'],b['bootstrap'],b['denied'])
        _,_,j=read_rb(f.x.store.read(h));self.assertEqual(j['intents'][k]['origin']['authorization']['repository'],SID)
        self.assertEqual(j['pilot_seal']['scope'],'NO_CREDIT');self.assertFalse(w.writes())
        self.assertEqual(f.values()['RELEASES'],19)
        with self.assertRaises(ValueError):f.step(LATER) # pilot journal cannot enter projection
    def test_recover_after_cancelled_workflow_no_second_patch(self):
        f,c,cp,b=self.config();f.configs[R]=(c,cp);f.port.authorization=lambda run,*args:f.port.auth[run]
        f.draft();a=f.authorization();h,k=f.authorize(a);f.port.mode='after'
        with self.assertRaises(OSError):dispatch(f.x.store,k,f.port,ATTEMPT)
        original=f.port.original
        class Read:
            scope='ISOLATED_ONLY'
            def original(self,i,at):return original(i,at)
        gate=self.gate(c,cp);before=f.x.store.current()[1][SNAPSHOT]
        # Independent later run, original run no longer needed, original job
        # receipt native-shaped fixture still independently fetched.
        f.port.auth.clear()
        head,status=recover(f.x.store,gate,c,cp,Read(),LATER)
        self.assertEqual(status,'PUBLISHED');self.assertEqual(f.port.calls,1)
        self.assertEqual(f.x.store.read(head)[SNAPSHOT],before)
        self.assertEqual(recover(f.x.store,gate,c,cp,Read(),AFTER),(head,'PUBLISHED'))
        self.assertEqual(f.values()['RELEASES'],19)
    def test_recovery_unattempted_and_missing_receipt_never_dispatch(self):
        f,c,cp,b=self.config();f.configs[R]=(c,cp);f.port.authorization=lambda run,*args:f.port.auth[run]
        class Read:
            scope='ISOLATED_ONLY'
            def original(self,i,at):return None
        g=self.gate(c,cp)
        self.assertEqual(recover(f.x.store,g,c,cp,Read(),LATER)[1],'NO_INTENT')
        f.draft();a=f.authorization();h,k=f.authorize(a)
        self.assertEqual(recover(f.x.store,g,c,cp,Read(),LATER),(h,'HOLD_UNATTEMPTED'))
        f.port.mode='before'
        with self.assertRaises(OSError):dispatch(f.x.store,k,f.port,ATTEMPT)
        h=f.x.store.head();self.assertEqual(recover(f.x.store,g,c,cp,Read(),LATER),(h,'HOLD_UNRESOLVED'))
        self.assertEqual(f.port.calls,1)
        with self.assertRaises(ValueError):recover(f.x.store,g,c,cp,f.port,LATER)
    def test_templates_read_jobs_have_no_publisher_key(self):
        from pathlib import Path
        root=Path(__file__).parent/'mc01-rb-pilot-kit'
        y=(root/'mc01-controlled-publish.yml.template').read_text();rec=(root/'mc01-controlled-recover.yml.template').read_text()
        auth,pub=y.split('\n  publish:\n');pub,after=pub.split('\n  reconcile:\n')
        for s in (auth,after,rec):
            self.assertNotIn('RB_PUBLISHER_PRIVATE_KEY',s);self.assertNotIn('RB_SOURCE_TOKEN:',s);self.assertIn('RB_SOURCE_READ_TOKEN',s)
        self.assertIn('RB_PUBLISHER_PRIVATE_KEY',pub)
        self.assertIn('schedule:',rec);self.assertNotIn('mc01_rb_pilot.py publish',rec)
        self.assertIn('BeerBelgio/mc01-rb-pilot-custody',y);self.assertIn('draft_tag:',y)
if __name__=='__main__':unittest.main()
