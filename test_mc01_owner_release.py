"""Fictional original-event proofs; no native publication or productive credit."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from mc01_candidate import OWNER
from mc01_owner_release import event_receipt, verify_original, LABEL

R='1472046653'
NAME='BeerBelgio/DiGEST'
START='2026-12-17T12:00:00Z'
PUB='2026-12-17T12:01:00Z'
RUN_AT='2026-12-17T12:01:01Z'
JOB_AT='2026-12-17T12:01:02Z'
END='2026-12-17T12:01:03Z'
AT='2026-12-17T12:02:00Z'
TARGET='a'*40
PROVIDER='b'*40
REF='c'*40
CALLER=b'fictional caller'
REUSABLE=b'fictional reusable'
D='e'*64

class NativeOwnerRelease(unittest.TestCase):
    def setUp(self):
        self.c=dict(schema='mc01-controlled-source/2', scope='PRODUCTIVE', repository=R,
            boundary=D,authority=D,verifier=D,scope_pin=D,bootstrap_pin=D,denied_pin=D,
            workflow_sha=PROVIDER,workflow_id='10',dispatch_workflow_sha256=D,
            dispatch_branch='main',receipt_ref=REF,receipt_verifier=sha256(REUSABLE).hexdigest(),
            receipt_workflow='20',receipt_caller='.github/workflows/mc01-controlled-receipt.yml',
            receipt_caller_sha256=sha256(CALLER).hexdigest(),
            receipt_reusable='.github/workflows/mc01-controlled-receipt-v1.yml',
            receipt_job='receipt / receipt',executor=999,start='2026-12-16T00:00:00Z',
            expires='2027-01-09T16:47:24Z')
        self.event=dict(action='published',sender={'id':OWNER},repository={'id':int(R),'full_name':NAME},
            release=dict(id=31,tag_name='0.16.0',draft=False,prerelease=True,published_at=PUB))
        self.ctx=dict(GITHUB_EVENT_NAME='release',GITHUB_RUN_ATTEMPT='1',GITHUB_ACTOR_ID=str(OWNER),
            GITHUB_REPOSITORY_ID=R,GITHUB_REPOSITORY=NAME,GITHUB_REF='refs/tags/0.16.0',
            GITHUB_SHA=TARGET,GITHUB_RUN_ID='40')
        self.run=dict(id=40,workflow_id=20,path=self.c['receipt_caller'],event='release',
            run_attempt=1,status='completed',conclusion='success',repository={'id':int(R)},
            head_repository={'id':int(R)},actor={'id':OWNER},triggering_actor={'id':OWNER},
            head_sha=TARGET,created_at=RUN_AT,referenced_workflows=[dict(sha=REF,
            path='BeerBelgio/Digital-EcoSystem/'+self.c['receipt_reusable']+'@'+REF)])
        self.job=dict(id=50,run_id=40,name=self.c['receipt_job'],head_sha=TARGET,
                      conclusion='success',started_at=JOB_AT,completed_at=END)
        self.row=dict(id='31',tag='0.16.0',draft=False,prerelease=True,published_at=PUB)
        self.tag=dict(type='commit',sha=TARGET,target=TARGET)

    def receipt(self):
        return event_receipt(self.event,self.ctx,self.c,START,AT,PROVIDER)

    def verify(self, **kw):
        args=dict(raw=json.dumps(self.receipt()),run=self.run,job=self.job,row=self.row,
                  tag=self.tag,caller=CALLER,reusable=REUSABLE,c=self.c,start=START,
                  at=AT,reachable=True)
        args.update(kw)
        return verify_original(**args)

    def test_owner_prerelease(self):
        p=self.verify()
        self.assertEqual(p['receipt']['schema'],LABEL)
        self.assertEqual(p['receipt']['actor'],OWNER)
        self.assertEqual(p['receipt']['release'],'31')
        self.assertTrue(p['receipt']['prerelease'])
        self.assertEqual(p,self.verify())

    def test_owner_stable(self):
        self.event['release']['prerelease']=False
        self.row['prerelease']=False
        self.assertFalse(self.verify()['receipt']['prerelease'])

    def test_wrong_event_actor_and_draft(self):
        for key,value in [('action','edited'),('sender',{'id':999})]:
            with self.subTest(key=key):
                original=self.event[key]; self.event[key]=value
                with self.assertRaises(ValueError): self.receipt()
                self.event[key]=original
        self.event['release']['draft']=True
        with self.assertRaises(ValueError): self.receipt()

    def test_wrong_run(self):
        for k,v in [('run_attempt',2),('actor',{'id':999}),('triggering_actor',{'id':999}),
                    ('conclusion','failure'),('head_sha','d'*40),('workflow_id',21),
                    ('head_repository',{'id':1}),('event','workflow_dispatch'),
                    ('referenced_workflows',[])]:
            with self.subTest(field=k):
                with self.assertRaises(ValueError): self.verify(run=dict(self.run,**{k:v}))

    def test_job_drift(self):
        for k,v in [('run_id',41),('conclusion','skipped'),('head_sha','d'*40),
                    ('started_at',START),('name','other')]:
            with self.subTest(field=k):
                with self.assertRaises(ValueError): self.verify(job=dict(self.job,**{k:v}))

    def test_readback_drift(self):
        for k,v in [('id','32'),('tag','0.17.0'),('draft',True),
                    ('prerelease',False),('published_at',END)]:
            with self.subTest(field=k):
                with self.assertRaises(ValueError): self.verify(row=dict(self.row,**{k:v}))
        for kw in [dict(tag=dict(self.tag,target='d'*40)),dict(reachable=False),
                   dict(caller=b'changed'),dict(reusable=b'changed')]:
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError): self.verify(**kw)

    def test_prospective_only(self):
        with self.assertRaises(ValueError): self.verify(start=PUB)
        with self.assertRaises(ValueError): self.verify(at=self.c['expires'])
        with self.assertRaises(ValueError): self.verify(raw=json.dumps(dict(self.receipt(),provider='d'*40)))

    def test_duplicate_and_extra_fields(self):
        raw=json.dumps(self.receipt())
        with self.assertRaises(ValueError): self.verify(raw=raw[:-1]+',"actor":310602177}')
        with self.assertRaises(ValueError): self.verify(raw=json.dumps(dict(self.receipt(),extra=True)))

if __name__ == '__main__': unittest.main()
