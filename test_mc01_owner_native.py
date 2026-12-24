"""Native adapter exercises independently retrieved run/job/release evidence."""
from copy import deepcopy
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch
from mc01_candidate import OWNER,pin,encode
from mc01_owner_native import acquire
from mc01_owner_state import read_control,CONTROL_ENV,CONTROL_NAME
from mc01_owner_release import LABEL,raw_event_receipt
from test_mc01_owner_release import NativeOwnerRelease,R,NAME,START,AT,TARGET,CALLER,REUSABLE,PROVIDER
from recovery_intake import context,WORKFLOW
from test_mc01_owner_state import grant

class Native(unittest.TestCase):
    def setUp(self):
        f=NativeOwnerRelease('test_owner_prerelease');f.setUp();self.f=f
        self.runs=[deepcopy(f.run)];self.original=deepcopy(f.run);self.job=deepcopy(f.job)
        self.raw=json.dumps(f.receipt());self.other=None;self.head=TARGET
        self.adapter=SimpleNamespace(repo=R,name=NAME,base='/repos/'+NAME,
            guard=lambda:dict(id=R,payload=dict(full_name=NAME,private=False,archived=False,default_branch='main')),
            head=lambda:self.head,stable=self.stable,pages=self.pages,get=self.get)
        self.proofs=SimpleNamespace(read_blob=lambda *a:REUSABLE,read_source_blob=lambda *a:CALLER,
                                    read_receipt=lambda a,j,l:self.raw if j==self.job['id'] else self.other)
    def stable(self,fn):
        a,b=fn(),fn()
        if a!=b:raise ValueError('fixture drift')
        return a
    def pages(self,path,**kw):
        if '/workflows/' in path:return deepcopy(self.runs),{'total_count':len(self.runs)}
        j=deepcopy(self.job)
        if '/runs/41/' in path:j.update(id=51,run_id=41)
        return [j],{'total_count':1}
    def get(self,path,**kw):
        if '/releases/' in path:
            row=self.f.row;data=dict(id=int(row['id']),tag_name=row['tag'],draft=row['draft'],
                                      prerelease=row['prerelease'],published_at=row['published_at'])
        elif '/git/ref/tags/' in path:data=dict(ref='refs/tags/'+self.f.row['tag'],object=dict(type='commit',sha=TARGET,url='fixture'))
        elif '/attempts/1' in path:data=self.original
        elif '/runs/41' in path:data=self.runs[1]
        elif '/runs/40' in path:data=self.runs[0]
        elif '/compare/' in path:data=dict(status='diverged',behind_by=1,base_commit={'sha':TARGET},merge_base_commit={'sha':'d'*40})
        else:raise AssertionError(path)
        return SimpleNamespace(body=deepcopy(data))
    def acquire(self):
        return acquire(self.adapter,self.proofs,self.f.row,self.f.tag,self.f.c,START,AT)
    def test_original(self):
        self.assertEqual(self.acquire(),self.f.verify())
        self.assertEqual(raw_event_receipt(self.f.event,self.f.ctx,PROVIDER),self.f.receipt())
    def test_original_provider_survives_technical_rebind(self):
        old=deepcopy(self.f.c);current=dict(old,workflow_sha='e'*40)
        # Receipt and job remain untouched; only the admitted provider changed.
        self.assertEqual(acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT,(old,)),
                         self.f.verify())
        with self.assertRaises(ValueError):
            acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT)
        bad=dict(old,receipt_caller_sha256='0'*64)
        with self.assertRaises(ValueError):
            acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT,(bad,))
        self.raw=json.dumps(dict(self.f.receipt(),provider='f'*40))
        with self.assertRaises(ValueError):
            acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT,(old,))
    def test_historical_provider_still_requires_original_receipt_and_bytes(self):
        old=deepcopy(self.f.c);current=dict(old,workflow_sha='e'*40)
        self.raw=None
        self.assertIsNone(acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT,(old,)))
        self.raw=json.dumps(self.f.receipt());self.proofs.read_source_blob=lambda *a:b'changed caller'
        with self.assertRaises(ValueError):
            acquire(self.adapter,self.proofs,self.f.row,self.f.tag,current,START,AT,(old,))
    def test_pending_missing_failed_and_other_actor(self):
        self.raw=None;self.assertIsNone(self.acquire());self.raw=json.dumps(self.f.receipt())
        self.runs[0]['status']='in_progress';self.assertIsNone(self.acquire())
        self.runs[0].update(status='completed',conclusion='failure');self.assertIsNone(self.acquire())
        self.runs[0].update(conclusion='success',actor={'id':999});self.assertIsNone(self.acquire())
    def test_rerun_does_not_replace_original(self):
        self.runs[0]['run_attempt']=2
        self.assertEqual(self.acquire(),self.f.verify())
        self.original['conclusion']='failure';self.assertIsNone(self.acquire())
    def test_ambiguity_and_missing_ancestry(self):
        self.runs.append(dict(self.f.run,id=41))
        self.other=json.dumps(dict(self.f.receipt(),run='41'))
        with self.assertRaises(ValueError):self.acquire()
        self.runs.pop();self.head='d'*40
        with self.assertRaises(ValueError):self.acquire()
    def test_other_release_and_uncertain_run(self):
        self.runs.append(dict(self.f.run,id=41));self.other=json.dumps(dict(self.f.receipt(),run='41',release='32'))
        self.assertEqual(self.acquire(),self.f.verify())
        self.other=None;self.assertIsNone(self.acquire())

class NoticeControl(unittest.TestCase):
    def test_typed_notice_does_not_extend_legacy_sources(self):
        e=dict(RECOVERY_MODE='live',RECOVERY_ALLOW_LIVE='yes',GITHUB_REPOSITORY_ID='1471968926',
               GITHUB_REPOSITORY='BeerBelgio/DataBrag',GITHUB_REF='refs/heads/main',GITHUB_WORKFLOW_REF=WORKFLOW,
               GITHUB_SHA=PROVIDER,GITHUB_WORKFLOW_SHA=PROVIDER,RECOVERY_DB_HEAD=PROVIDER,
               GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_RUN_ATTEMPT='1',RECOVERY_INTAKE_SENDER_ID='999',
               **{CONTROL_ENV:'e'*64})
        notice=dict(source=R,kind='milestone-owner',native='40')
        event=dict(sender={'id':999},inputs=notice)
        self.assertEqual(context(event,e,milestone_owner=True),notice)
        for kw in [dict(milestone_owner=False)]:
            with self.assertRaises(ValueError):context(event,e,**kw)
        for changed in [dict(e,RECOVERY_MODE='shadow'),dict(e,RECOVERY_INTAKE_SENDER_ID='998'),dict(e,**{CONTROL_ENV:''})]:
            with self.assertRaises(ValueError):context(event,changed,milestone_owner=True)
        with self.assertRaises(ValueError):context(dict(event,inputs=dict(notice,kind='release')),e,milestone_owner=True)
        with self.assertRaises(ValueError):context(dict(event,inputs=dict(notice,native='0')),e,milestone_owner=True)
    def test_control_independent(self):
        s=dict(history=[dict(root='a'*64,expires='2027-01-09T16:47:24Z')],boundary_pin='b'*64)
        g=grant(s,START);e=dict(GH_TOKEN='writer',MC01_CONTROL_READ_TOKEN='control',
             MC01_RELEASES_SOURCE_READ_TOKEN='source',**{CONTROL_ENV:pin(g)})
        def get(path,token):
            self.assertTrue(path.endswith('/'+CONTROL_NAME));self.assertEqual(token,'control')
            return dict(name=CONTROL_NAME,value=encode(g).decode())
        self.assertEqual(read_control(e,get),g)
        with self.assertRaises(ValueError):read_control(dict(e,MC01_CONTROL_READ_TOKEN='source'),get)
        with self.assertRaises(ValueError):read_control(dict(e,**{CONTROL_ENV:'c'*64}),get)

if __name__=='__main__':unittest.main()
