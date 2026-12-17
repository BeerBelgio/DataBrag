"""Synthetic native HTTP and orchestration regressions. No network or credentials."""
import json, tempfile, unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch, Mock
from mc01_candidate import OWNER, pin
from mc01_prod_source import (Api, Source, SourcePublisher, IndexDraftApi, IndexDraftSource,
                              OriginalProofs, MilestoneDraftApi, MilestoneDraftSource, owner_receipt, INDEX_DRAFT_REPOSITORY as R,
                              INDEX_DRAFT_LOCATOR as NAME)
from mc01_rb_intents import MILESTONE_CONFIG, MILESTONE_AUTH, draft_checked
import mc01_milestone_hosted as hosted

BASE='/repos/'+NAME
HEAD='a'*40
TAG='0.27.0'
D='483934243'
AT='2026-12-16T08:00:00Z'
CFG={'schema':MILESTONE_CONFIG,'repository':R,'workflow_id':'453830148'}
EVENT={'sender':{'id':OWNER},'repository':{'id':1471968926},'inputs':{'source':NAME,'draft_tag':TAG,'operation':'PUBLISH'}}

class HTTPFixture:
    def __init__(self):
        self.row=dict(id=int(D),draft=True,prerelease=False,tag_name=TAG,target_commitish=HEAD,
                      published_at=None,name='fixture only',body='synthetic only',assets=[])
        self.calls=[]; self.scope=[{'id':int(R),'full_name':NAME}];self.tag_exists=False
        self.duplicates=False;self.head=HEAD;self.hidden=False;self.publication_at=AT
    def exchange(self,method,path,headers,data):
        self.calls.append((method,path)); token=headers['Authorization']; app=token=='Bearer app-fixture'
        if path.startswith('/installation/'):
            out=dict(total_count=len(self.scope),repositories=self.scope)
        elif path==BASE:out=dict(id=int(R),full_name=NAME,archived=False,private=False,default_branch='main')
        elif path==BASE+'/git/ref/heads/main':out=dict(ref='refs/heads/main',object=dict(type='commit',sha=self.head))
        elif path==BASE+'/git/ref/tags/'+TAG:
            if not self.tag_exists:return 404,{},b'{}'
            out=dict(ref='refs/tags/'+TAG,object=dict(type='commit',sha=HEAD))
        elif path==BASE+'/commits/'+HEAD:out={'sha':HEAD}
        elif path.startswith(BASE+'/compare/'):out=dict(status='ahead',behind_by=0,base_commit={'sha':HEAD},merge_base_commit={'sha':HEAD})
        elif path.startswith(BASE+'/releases?'):
            out=[] if not app or self.hidden else [self.row]+([dict(self.row,id=int(D)+1)] if self.duplicates else [])
        elif path==BASE+'/releases/'+D:
            if not app or self.hidden:return 403,{},b'{}'
            if method=='PATCH':self.row.update(draft=False,published_at=self.publication_at);self.tag_exists=True
            out=self.row
        elif path.startswith(BASE+'/releases/'+D+'/assets?'):
            if not app or self.hidden:return 403,{},b'{}'
            out=[]
        else:raise AssertionError(path)
        return 200,{},json.dumps(out).encode()
    def draft_api(self):return IndexDraftApi('app-fixture',exchange=self.exchange)
    def ordinary(self):return Api('reader-fixture',read_only=True,exchange=self.exchange)
    def auth(self,src):return owner_receipt(EVENT,src,'99','453830148',HEAD,OWNER,AT)

class Visibility(unittest.TestCase):
    def setUp(self):self.f=HTTPFixture()
    def test_native_hidden_reader_and_positive_app(self):
        f=self.f
        with self.assertRaisesRegex(ValueError,'unique draft tag'):f.auth(Source(f.ordinary(),R,CFG))
        a=f.auth(IndexDraftSource(f.draft_api(),R,CFG));self.assertEqual(a['draft'],D);self.assertEqual(a['target'],HEAD)
        self.assertEqual(a['draft_digest'],draft_checked(f.row,a));self.assertTrue(all(m=='GET' for m,_ in f.calls))
    def test_exclusive_scope_and_identity(self):
        for scope in ([],[{'id':int(R),'full_name':'BeerBelgio/other'}],[{'id':int(R),'full_name':NAME},{'id':1,'full_name':'BeerBelgio/other'}]):
            with self.subTest(scope=scope):
                self.f.scope=scope
                with self.assertRaisesRegex(ValueError,'exclusive INDEX'):self.f.draft_api()
    def test_no_mutations_or_other_endpoints(self):
        a=self.f.draft_api();n=len(self.f.calls)
        for m,p in [('PATCH',BASE+'/releases/'+D),('POST',BASE+'/releases'),('GET','/repos/BeerBelgio/DataBrag/releases'),('GET',BASE+'/actions/runs'),('GET',BASE+'/releases?per_page=100&page=21'),('GET',BASE+'-other/releases')]:
            with self.subTest(m=m,p=p):
                with self.assertRaisesRegex(ValueError,'GET allowlist'):a.request(m,p)
        self.assertEqual(len(self.f.calls),n)
    def test_no_fallback_hidden_or_duplicate(self):
        for key in ('hidden','duplicates'):
            setattr(self.f,key,True)
            with self.assertRaisesRegex(ValueError,'unique draft tag'):self.f.auth(IndexDraftSource(self.f.draft_api(),R,CFG))
            setattr(self.f,key,False)
    def test_no_tag_or_target_drift(self):
        for key,val,restore in [('tag_exists',True,False),('head','b'*40,HEAD)]:
            setattr(self.f,key,val)
            with self.assertRaisesRegex(ValueError,'fresh INDEX draft target'):self.f.auth(IndexDraftSource(self.f.draft_api(),R,CFG))
            setattr(self.f,key,restore)
        self.f.row['target_commitish']='main'
        with self.assertRaisesRegex(ValueError,'fresh INDEX draft target'):self.f.auth(IndexDraftSource(self.f.draft_api(),R,CFG))
    def test_independent_proof_draft_binding_and_drift(self):
        f=self.f;a=f.auth(IndexDraftSource(f.draft_api(),R,CFG));reader=f.ordinary()
        p=OriginalProofs(reader,'reader-fixture',reader,'central-fixture',None,index_draft_api=f.draft_api())
        self.assertIs(p.source_api,reader);self.assertEqual(draft_checked(p.draft(R,D,CFG),a),a['draft_digest'])
        f.row['body']='changed';self.assertNotEqual(draft_checked(p.draft(R,D,CFG),a),a['draft_digest'])
        with self.assertRaisesRegex(ValueError,'INDEX draft source scope'):p.draft('1',D,CFG)
        p2=OriginalProofs(reader,'reader-fixture',reader,'central-fixture',None)
        with self.assertRaises(ValueError):p2.draft(R,D,CFG)
        self.assertTrue(all(m=='GET' for m,_ in f.calls))
    def test_only_publisher_can_patch_once_and_guard_precedes(self):
        f=self.f;a=f.auth(IndexDraftSource(f.draft_api(),R,CFG));p=SourcePublisher(Api('app-fixture',exchange=f.exchange),R,CFG)
        def guard():self.assertFalse(any(m=='PATCH' for m,_ in f.calls))
        p.publish(R,a,a['draft_digest'],guard);self.assertEqual(sum(m=='PATCH' for m,_ in f.calls),1)
        with self.assertRaises(ValueError):p.publish(R,a,a['draft_digest'],guard)
    def test_failed_final_guard_never_patches(self):
        f=self.f;a=f.auth(IndexDraftSource(f.draft_api(),R,CFG));p=SourcePublisher(Api('app-fixture',exchange=f.exchange),R,CFG)
        def guard():raise ValueError('CAS drift')
        with self.assertRaisesRegex(ValueError,'CAS drift'):p.publish(R,a,a['draft_digest'],guard)
        self.assertTrue(all(m=='GET' for m,_ in f.calls))

class HostedRouting(unittest.TestCase):
    def setUp(self):
        self.f=HTTPFixture();self.reader=self.f.ordinary();self.proofs=OriginalProofs(self.reader,'reader-fixture',self.reader,'central-fixture',None)
        self.b={'candidate':HEAD};self.lane=Mock();self.env={'GH_TOKEN':'central-fixture','MC01_RELEASES_SOURCE_READ_TOKEN':'reader-fixture','MC01_CONTROL_READ_TOKEN':'control-fixture','MC01_MILESTONE_DRAFT_TOKEN':'app-fixture','MC01_RELEASES_PUBLISH_TOKEN':'app-fixture','GITHUB_RUN_ID':'99'}
    def test_preflight_has_no_app_or_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.env['GITHUB_OUTPUT']=str(Path(tmp)/'out')
            del self.env['MC01_MILESTONE_DRAFT_TOKEN']
            with patch.object(hosted,'authorization_context',return_value=(None,self.reader,self.proofs,self.b,R,CFG,self.lane)),patch.object(hosted,'draft_api') as app,patch.object(hosted,'ports') as ports:
                hosted.authorize_preflight(EVENT,self.env);app.assert_not_called();ports.assert_not_called()
                self.assertEqual(Path(self.env['GITHUB_OUTPUT']).read_text(),'repository=index-html\n')
    def test_authorize_original_receipt_uses_app_and_no_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.env['GITHUB_OUTPUT']=str(Path(tmp)/'out')
            with patch.object(hosted,'authorization_context',return_value=(None,self.reader,self.proofs,self.b,R,CFG,self.lane)),patch.object(hosted,'draft_api',return_value=MilestoneDraftApi('app-fixture',R,exchange=self.f.exchange)),patch('mc01_rb_intents.auth_checked'),patch.object(hosted,'ports') as ports,patch.object(hosted,'now',return_value=AT):
                hosted.authorize(EVENT,self.env);ports.assert_not_called();self.lane.fresh.assert_called_once();self.assertIn('repository=index-html',Path(self.env['GITHUB_OUTPUT']).read_text())
    def test_credential_separation_no_fallback(self):
        for val in ('','reader-fixture','central-fixture','control-fixture'):
            with self.subTest(val=val):
                self.env['MC01_MILESTONE_DRAFT_TOKEN']=val
                with self.assertRaisesRegex(ValueError,'distinct milestone'):hosted.draft_api(self.env,'MC01_MILESTONE_DRAFT_TOKEN',R)
    def test_publish_routes_only_draft_proofs_to_app(self):
        from contextlib import nullcontext
        self.lane.journal.side_effect=[('storage','key'),('storage','status')]
        with patch.object(hosted,'proof_readers',return_value=(None,self.reader,self.proofs)),patch.object(hosted,'read_control',return_value=self.b),patch.object(hosted,'producer_context',return_value=(R,CFG)),patch.object(hosted,'lane',return_value=self.lane),patch.object(hosted,'ports',return_value=nullcontext(('s','o'))),patch.object(hosted,'draft_api',return_value=MilestoneDraftApi('app-fixture',R,exchange=self.f.exchange)),patch.object(hosted,'now',return_value=AT):
            hosted.publish(EVENT,self.env)
        self.assertIs(self.proofs.source_api,self.reader);self.assertIsInstance(self.proofs.draft_api,MilestoneDraftApi)
        self.assertEqual([x.args[3] for x in self.lane.journal.call_args_list],['intent','attempt']);self.assertNotIn('publisher',self.lane.journal.call_args_list[0].kwargs);self.assertIsInstance(self.lane.journal.call_args_list[1].kwargs['publisher'],SourcePublisher)
    def test_workflow_and_intake_separation(self):
        p=Path('.github/workflows/mc01-controlled-publish.yml').read_text();i=Path('.github/workflows/recovery-intake.yml').read_text()
        self.assertLess(p.index('mc01_milestone_hosted.py authorize_preflight'),p.index('id: milestone-draft'));self.assertLess(p.index('id: milestone-draft'),p.index('id: authorize\n'))
        self.assertIn('repositories: ${{ steps.preflight.outputs.repository }}',p);self.assertIn("steps.preflight.outputs.repository != ''",p)
        self.assertIn('environment: ${{ inputs.operation',p);self.assertNotIn('MC01_MILESTONE_DRAFT_TOKEN',i);self.assertNotIn('MC01_RELEASES_PUBLISHER_PRIVATE_KEY',i)
        client='client-id: ${{ vars.MC01_RELEASES_PUBLISHER_CLIENT_ID }}'
        self.assertEqual(p.count(client),2);self.assertNotIn('app-id:',p);self.assertNotIn('MC01_RELEASES_PUBLISHER_APP_ID',p)
        probe=Path('.github/workflows/mc01-capability-probe.yml').read_text()
        self.assertEqual(probe.count(client),1);self.assertNotIn('app-id:',probe);self.assertNotIn('MC01_RELEASES_PUBLISHER_APP_ID',probe)
        self.assertEqual(p.count('private-key: ${{ secrets.MC01_RELEASES_PUBLISHER_PRIVATE_KEY }}'),2)
        self.assertEqual(p.count('permission-contents: write'),2)
        self.assertIn('repositories: ${{ needs.authorize.outputs.repository }}',p)


class DurableIntegration(unittest.TestCase):
    """Existing R2 local Git CAS fixture + actual corrected native draft facade."""
    def setUp(self):
        import test_mc01_prod_r2_persistent as old
        import test_mc01_rb as rb
        self.old=old;self.rb=rb
        t=old.Persistent('test_crash_recovery_adoption_and_promotion');t.setUp();self.addCleanup(t.doCleanups);self.t=t
        t.zero();t.update(armed=[R]);t.t.svc.at=rb.AUTH_AT;self.cfg=t.bundle['configs'][R]
        f=HTTPFixture();f.publication_at=old.PUBLISHED;self.f=f
        a=owner_receipt(EVENT,IndexDraftSource(f.draft_api(),R,self.cfg),'991',self.cfg['workflow_id'],self.cfg['workflow_sha'],OWNER,rb.AUTH_AT)
        t.auth[a['run']]=a;t.drafts[(R,D)]=deepcopy(f.row);self.a=a
        reader=f.ordinary();proofs=OriginalProofs(reader,'reader-fixture',reader,'central-fixture',None,index_draft_api=f.draft_api())
        # Original run/receipt is a synthetic fixture; native draft HTTP and
        # local Git writer are real code paths. No hosted equivalence implied.
        t.draft=proofs.draft
    def begin(self):
        t=self.t;l=t.lane();_,k=l.journal(t.t.svc.storage,t.t.svc.output,self.rb.AUTH_AT,'intent',R,self.a['run'])
        self.assertIsNone(t.ms()['journal']['intents'][k]['attempt']);self.assertFalse(any(m=='PATCH' for m,_ in self.f.calls));return l,k
    def test_native_draft_cas_single_publish_receipt_adoption(self):
        t=self.t;rb=self.rb;f=self.f;l,k=self.begin();t.t.svc.at=rb.ATTEMPT
        actual=SourcePublisher(Api('app-fixture',exchange=f.exchange),R,self.cfg)
        outer=self
        class P:
            def publish(self,r,a,digest,guard):
                outer.assertIsNotNone(t.ms()['journal']['intents'][k]['attempt'])
                outer.assertEqual(t.state()[1]['metrics']['RELEASES']['value'],22)
                actual.publish(r,a,digest,guard);t.make_original(k,a)
        p=P();l.journal(t.t.svc.storage,t.t.svc.output,rb.ATTEMPT,'attempt',R,k,publisher=p)
        self.assertEqual(sum(m=='PATCH' for m,_ in f.calls),1)
        self.assertEqual(l.journal(t.t.svc.storage,t.t.svc.output,rb.ATTEMPT,'attempt',R,k,publisher=p)[1],'RECONCILE_ONLY')
        self.assertEqual(sum(m=='PATCH' for m,_ in f.calls),1)
        self.assertIn('MILESTONES_QUALIFIED',t.step(self.old.LATER)[1]);self.assertEqual(t.state()[1]['metrics']['RELEASES']['value'],23)
    def test_draft_drift_between_intent_and_attempt_blocks_cas_and_patch(self):
        t=self.t;l,k=self.begin();t.t.svc.at=self.rb.ATTEMPT;self.f.row['body']='drift';before=t.t.s.head()
        p=SourcePublisher(Api('app-fixture',exchange=self.f.exchange),R,self.cfg)
        with self.assertRaisesRegex(ValueError,'original owner/draft drift'):
            l.journal(t.t.svc.storage,t.t.svc.output,self.rb.ATTEMPT,'attempt',R,k,publisher=p)
        self.assertEqual(t.t.s.head(),before);self.assertIsNone(t.ms()['journal']['intents'][k]['attempt']);self.assertFalse(any(m=='PATCH' for m,_ in self.f.calls))


class AllSources(unittest.TestCase):
    def fixture(self,r,name):
        f=HTTPFixture()
        f.scope=[{'id':int(r),'full_name':name}]
        newbase='/repos/'+name
        def exchange(method,path,headers,data):
            if path==newbase:
                f.calls.append((method,path))
                return 200,{},json.dumps(dict(id=int(r),full_name=name,archived=False,private=False,default_branch='main')).encode()
            if path.startswith(newbase+'/'):
                return f.exchange(method,BASE+path[len(newbase):],headers,data)
            if path=='/installation/repositories?per_page=100&page=1':
                return f.exchange(method,path,headers,data)
            self.fail('unexpected transport path '+path)
        return f,exchange

    def test_all_eight_read_only_authorize_and_one_patch(self):
        from mc01_milestones import REGISTRY
        for r,name in REGISTRY.items():
            with self.subTest(repository=name):
                f,exchange=self.fixture(r,name)
                f.row['prerelease']=r in ('1471968926','1472046653')
                cfg=dict(CFG,repository=r)
                event=deepcopy(EVENT);event['inputs']['source']=name
                api=MilestoneDraftApi('app-fixture',r,exchange=exchange)
                src=MilestoneDraftSource(api,r,cfg)
                a=owner_receipt(event,src,'99','453830148',HEAD,OWNER,AT)
                self.assertEqual(a['repository'],r)
                self.assertEqual(a['draft_digest'],draft_checked(f.row,a))
                self.assertEqual(a['prerelease'],f.row['prerelease'])
                ordinary=Api('reader-fixture',read_only=True,exchange=exchange)
                p=OriginalProofs(ordinary,'reader-fixture',ordinary,'central-fixture',None,draft_api=api)
                self.assertEqual(draft_checked(p.draft(r,D,cfg),a),a['draft_digest'])
                self.assertTrue(all(m=='GET' for m,_ in f.calls))
                other=next(k for k in REGISTRY if k!=r)
                before=len(f.calls)
                with self.assertRaises(ValueError):api.request('GET','/repos/'+REGISTRY[other]+'/releases')
                with self.assertRaises(ValueError):p.draft(other,D,dict(CFG,repository=other))
                with self.assertRaises(ValueError):api.request('PATCH','/repos/'+name+'/releases/'+D)
                self.assertEqual(len(f.calls),before)
                publisher=SourcePublisher(Api('app-fixture',exchange=exchange),r,cfg)
                publisher.publish(r,a,a['draft_digest'],lambda:self.assertTrue(f.row['draft']))
                self.assertEqual(sum(m=='PATCH' for m,_ in f.calls),1)
                self.assertEqual(publisher.source.published_digest(D,a),a['draft_digest'])
                with self.assertRaises(ValueError):publisher.publish(r,a,a['draft_digest'],lambda:None)

    def test_all_eight_reject_broad_or_wrong_app_scope(self):
        from mc01_milestones import REGISTRY
        for r,name in REGISTRY.items():
            f,exchange=self.fixture(r,name)
            other=next(k for k in REGISTRY if k!=r)
            for scope in ([],[{'id':int(other),'full_name':REGISTRY[other]}],
                          [{'id':int(r),'full_name':name},{'id':int(other),'full_name':REGISTRY[other]}]):
                f.scope=scope
                with self.subTest(repository=name,scope=scope):
                    with self.assertRaises(ValueError):MilestoneDraftApi('app-fixture',r,exchange=exchange)

    def test_all_eight_hosted_preflight_selects_exact_source(self):
        from mc01_milestones import REGISTRY
        for r,name in REGISTRY.items():
            e=deepcopy(EVENT);e['inputs']['source']=name
            with self.subTest(repository=name),tempfile.TemporaryDirectory() as tmp:
                env={'GITHUB_OUTPUT':str(Path(tmp)/'out')}
                with patch.object(hosted,'authorization_context',return_value=(None,None,None,None,r,None,None)),patch.object(hosted,'draft_api') as mint,patch.object(hosted,'ports') as ports:
                    hosted.authorize_preflight(e,env)
                    self.assertEqual(Path(env['GITHUB_OUTPUT']).read_text(),'repository='+name.split('/')[1]+'\n')
                    mint.assert_not_called();ports.assert_not_called()
                    env['MC01_MILESTONE_DRAFT_TOKEN']='unexpected'
                    with self.assertRaises(ValueError):hosted.authorize_preflight(e,env)

    def test_cancel_never_gets_temporary_draft_capability(self):
        f=HTTPFixture();reader=f.ordinary();event=deepcopy(EVENT);event['inputs']['operation']='CANCEL'
        env={'MC01_MILESTONE_DRAFT_TOKEN':'unexpected'}
        with patch.object(hosted,'authorization_context',return_value=(None,reader,None,{'candidate':HEAD},R,CFG,Mock())),patch.object(hosted,'draft_api') as mint:
            with self.assertRaises(ValueError):hosted.authorize_preflight(event,env)
            with self.assertRaises(ValueError):hosted.authorize(event,env)
            mint.assert_not_called()

if __name__=='__main__':unittest.main()
