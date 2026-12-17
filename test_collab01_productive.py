"""Isolated actual R2 Intake/local Git CAS and independent control tests."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from collab01_productive import (ENV,NAME,PATH,control_shape,control_pin,read_control,
                                  validate_custody,collect)
from memory import Blocked
from snapshot_provider import encode
import test_mc01_prod_r2_persistent as r2
from test_recovery_operational import LATER

R='1383674086'
ROOT='d'*64
START='2026-12-10T00:00:00Z'
EXP='2027-01-09T16:47:24Z'
OLD='2026-12-01T11:34:29Z'
HEAD='1'*40
MERGE='2'*40
HIST=dict(repository=R,pr='42',number=16,head=HEAD,merge=MERGE,fork='88',merged_at=OLD)
RECORD=dict(repository=R,pr='42',number=16,head=HEAD,merge=MERGE,execution='EXTERNAL',accepted_by_owner=True)

def grant(migration):
    return dict(schema='des-collab01-control/1',scope='PRODUCTIVE_QUALITATIVE_ONLY',owner=310602177,
                migration=migration,root=ROOT,generation=1,previous=None,status='ENABLED',
                valid_from=START,expires=EXP,prospective_since=START,sources=[R],historical=[deepcopy(HIST)])

class Controls(unittest.TestCase):
    def test_exact_independent_control(self):
        g=grant('a'*64);p=control_pin(g);env={ENV:p,'MC01_CONTROL_READ_TOKEN':'control','GH_TOKEN':'writer','MC01_RELEASES_SOURCE_READ_TOKEN':'source'}
        def get(path,token):
            self.assertEqual((path,token),(PATH,'control'))
            return dict(name=NAME,value=encode(g).decode())
        self.assertEqual(read_control(env,get),g)
        self.assertIsNone(read_control({},get))
        for bad in [dict(env,**{ENV:'0'*64}),dict(env,MC01_CONTROL_READ_TOKEN='writer'),dict(env,MC01_CONTROL_READ_TOKEN='source')]:
            with self.subTest(bad=bad),self.assertRaises(Blocked):read_control(bad,get)
        for k,v in [('scope','PRODUCTIVE'),('sources',['1478953693']),('owner',1),('previous','e'*64)]:
            with self.subTest(k=k),self.assertRaises(Blocked):control_shape(dict(g,**{k:v}))

class ActualR2(unittest.TestCase):
    def setUp(self):
        q=r2.Persistent('test_zero_and_disabled_continuity');q.setUp();self.addCleanup(q.doCleanups);self.q=q
        q.zero();self.t=q.t
        self.before=q.state()
        self.g=grant(self.before[0]['authority'])
        self.t.e[ENV]=control_pin(self.g)
        self.t.svc.collaboration_control=lambda e:deepcopy(self.g)
        self.t.svc.collaboration_transport=lambda:None
        # Match the public registry: the original numeric-only fixture mapped DES only.
        self.t.svc.f.x.f.workflow.sources[R]={'project':'index-html'}
        self.proof=[(deepcopy(RECORD),dict(merged_at=OLD,fork='88'),'HISTORICAL')]

    def test_actual_intake_replay_revocation(self):
        q,t=self.q,self.t
        with patch('collab01_productive.collect_records',return_value=self.proof) as collect:
            q.step(LATER)
            after=q.state();h=t.s.head();oh=t.o.head()
            self.assertEqual(after[0]['credits'],self.before[0]['credits'])
            self.assertEqual({k:v['value'] for k,v in after[1]['metrics'].items()},
                             {k:v['value'] for k,v in self.before[1]['metrics'].items()})
            self.assertEqual([x['id'] for x in after[1]['projects'] if x['collaboration'] is True],['index-html'])
            self.assertEqual(len(after[0]['workflow_evidence']['qualitative']['adopted']),1)
            self.assertEqual(collect.call_count,1)
            q.step(LATER);self.assertEqual((t.s.head(),t.o.head()),(h,oh))
            self.assertEqual(collect.call_count,2)
            self.assertEqual(collect.call_args.kwargs['retained_historical'],{(R,'42')})
            self.g=dict(self.g,generation=2,previous=control_pin(self.g),status='REVOKED');t.e[ENV]=control_pin(self.g)
            q.step(LATER);self.assertEqual(collect.call_count,2)
            revoked=q.state();self.assertEqual(revoked[1],after[1])
            self.assertEqual(revoked[0]['credits'],after[0]['credits'])
            self.assertEqual(len(revoked[0]['workflow_evidence']['qualitative']['history']),2)
            t.e.pop(ENV);q.step(LATER);self.assertEqual(q.state()[1],after[1])

    def test_drift_at_cas_no_writes(self):
        q,t=self.q,self.t
        h,oh=t.s.head(),t.o.head()
        original=t.svc.storage.base.save
        def drift(expected,files,**kw):
            self.g=dict(self.g,status='REVOKED')
            return original(expected,files,**kw)
        with patch('collab01_productive.collect_records',return_value=self.proof),patch.object(t.svc.storage.base,'save',side_effect=drift):
            with self.assertRaisesRegex(Blocked,'qualitative control drift'):q.step(LATER)
        self.assertEqual((t.s.head(),t.o.head()),(h,oh))

    def test_record_tamper_rejected(self):
        q=self.q
        with patch('collab01_productive.collect_records',return_value=self.proof):q.step(LATER)
        c=q.state()[0];r=deepcopy(c['workflow_evidence']);key=next(iter(r['qualitative']['adopted']))
        r['collaboration'][key]['head']='9'*40
        with self.assertRaises(Blocked):validate_custody(r,c['authority'])

class Admission(unittest.TestCase):
    def test_prospective_owner_scope_expiry_and_revocation(self):
        migration='a'*64;g=grant(migration)
        records={'decisions':{},'collaboration':{}}
        scopes={R:{'commit':{'head':HEAD}}}
        future=dict(RECORD,pr='43',number=17)
        proof=dict(merged_at=LATER,fork='88')
        with patch('collab01_productive.collect_records',return_value=[(future,proof,'PROSPECTIVE')]) as native:
            with self.assertRaisesRegex(Blocked,'owner reconcile'):
                collect(records,scopes,g,LATER,None,migration,False)
            self.assertEqual(native.call_count,0)
            accepted=collect(records,scopes,g,LATER,None,migration,True)
            self.assertEqual(len(accepted['qualitative']['adopted']),1)
            self.assertEqual(accepted['decisions'],{})
            self.assertEqual(collect(accepted,scopes,g,EXP,None,migration,False),accepted)
            self.assertEqual(native.call_count,1)
            revoke=dict(g,generation=2,previous=control_pin(g),status='REVOKED')
            stopped=collect(accepted,scopes,revoke,LATER,None,migration,True)
            self.assertEqual(stopped['collaboration'],accepted['collaboration'])
            self.assertEqual(native.call_count,1)
            with self.assertRaises(Blocked):collect(stopped,scopes,g,LATER,None,migration,True)
            with self.assertRaises(Blocked):
                collect(stopped,scopes,dict(g,generation=3,previous=control_pin(revoke)),LATER,None,migration,True)
            self.assertEqual(native.call_count,1)
