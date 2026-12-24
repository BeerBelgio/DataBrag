"""Real R2 local CAS through Intake; proof and control are fictional adapters."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from mc01_candidate import OWNER, pin
from mc01_milestones import REGISTRY, identity, tag_identity
from mc01_owner_release import LABEL
from mc01_owner_state import KEY, CONTROL, OwnerLane, technical_history, validate_state
from mc01_prod_milestone import Lane, compatibility, pack, preserve_state
from mc01_recovery import STATE, SNAPSHOT
import mc01_prod_runtime as rt
import test_mc01_prod_r2_persistent as fixture
import test_mc01_rb as rb
from test_mc01_r import PUBLISHED, CREATED, FINISH
from test_recovery_operational import LATER

R='1472046653'
START='2026-12-10T00:07:00Z'
TAG='owner-fixture-0.16.0'
TARGET='b'*40
ID='888888888'

def grant(s, start):
    return dict(schema=CONTROL,scope='PRODUCTIVE_OWNER_PUBLICATION',owner=OWNER,
                root='7'*64,milestone_root=s['history'][0]['root'],boundary=s['boundary_pin'],
                generation=1,previous=None,status='ENABLED',start=start,
                expires=s['history'][-1]['expires'],sources=sorted(REGISTRY))

class OwnerIntegration(unittest.TestCase):
    def setUp(self):
        f=fixture.Persistent('test_zero_and_disabled_continuity');f.setUp()
        self.addCleanup(f.doCleanups);self.f=f
        f.zero();self.g=grant(f.ms(),START);self.gp=pin(self.g);self.available=False
        f.t.svc.milestones=lambda e:self.lane()
    def lane(self):
        l=self.f.lane()
        l.owner=OwnerLane(self.g,pin(self.g),lambda:self.gp,self.proof,self.f.t.svc.clock)
        return l
    def proof(self,r,row,tag,c,start,at,historical=()):
        if not self.available:return None
        d=dict(schema=LABEL,repository=r,release=row['id'],tag=row['tag'],
            target=tag['target'],prerelease=row['prerelease'],published_at=row['published_at'],
            actor=OWNER,run='987654321',provider=c['workflow_sha'])
        return dict(receipt=d,receipt_pin=pin(d),job='987654322',config_pin=pin(c),
                    started_at=CREATED,completed_at=FINISH)
    def zero(self):
        f=self.f;before=f.state();old=f.ms()
        _,status=f.step(START);self.assertIn('QUALIFIED',status)
        self.assertIn(KEY,f.ms());self.assertEqual(f.ms()[KEY]['origins'],{})
        self.assertEqual(before[0]['credits'],f.state()[0]['credits'])
        self.assertEqual(before[1]['metrics'],f.state()[1]['metrics'])
        self.assertEqual(old['journal'],f.ms()['journal'])
        self.assertEqual(old['reserved'],f.ms()['reserved'])
    def publish(self,*,rid=ID,tag=TAG,at=PUBLISHED):
        s=self.f.inv['sources'][R]
        s['releases'].append(dict(id=rid,tag=tag,draft=False,prerelease=True,published_at=at))
        s['releases'].sort(key=lambda x:int(x['id']))
        s['tags'][tag]=dict(type='commit',sha=TARGET,target=TARGET)
    def test_zero_roundtrip_pending_then_credit_replay_promotion_delete(self):
        self.zero();f=self.f;self.publish()
        _,status=f.step(LATER);self.assertIn('HOLD_OWNER_ORIGINAL',status)
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)
        self.assertNotIn(identity(R,ID),f.ms()['reserved']['ids'])
        self.assertNotIn(tag_identity(R,TAG),f.ms()['reserved']['tags'])
        self.assertIn(identity(R,ID),f.ms()[KEY]['observed'])
        self.available=True
        _,status=f.step(LATER);self.assertIn('MILESTONES_QUALIFIED',status)
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],23)
        saved=deepcopy(f.ms()[KEY]);self.assertEqual(len(saved['origins']),1)
        self.assertEqual(rt.consumer_state(f.t.s.current()[1])['credits']['RELEASES'],f.state()[0]['credits']['RELEASES'])
        f.step(LATER);self.assertEqual(saved,f.ms()[KEY])
        src=f.inv['sources'][R];src['releases'][-1]['prerelease']=False
        f.step(LATER);self.assertEqual(saved,f.ms()[KEY])
        src['releases']=[x for x in src['releases'] if x['id']!=ID];src['tags'].pop(TAG)
        f.step(LATER);self.assertEqual(saved,f.ms()[KEY])
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],23)
    def test_historical_provider_credit_is_bound_to_retained_generation(self):
        self.zero();f=self.f;self.publish();self.available=True
        old=f.ms();prior=old['history'][-1]
        new=deepcopy(prior);new.update(generation=prior['generation']+1,previous=pin(prior),candidate='9'*40)
        for c in new['configs'].values():c['workflow_sha']=new['candidate']
        staged=deepcopy(old);staged['history'].append(new)
        lane=self.lane().owner;baseline=deepcopy(old[KEY])
        f.t.svc.at=LATER
        staged=lane.stage(staged,f.inv,LATER)
        calls=[]
        def original(r,row,tag,c,start,at,historical):
            calls.append((c,historical));self.assertEqual(historical,(prior['configs'][R],))
            return self.proof(r,row,tag,historical[0],start,at)
        lane.proof=original
        out,pending=lane.collect(staged,f.inv,LATER)
        self.assertFalse(pending);self.assertEqual(len(calls),1)
        credit=out[KEY]['origins'][identity(R,ID)]
        self.assertEqual(credit['milestone'],pin(prior))
        self.assertEqual(credit['proof']['config_pin'],pin(prior['configs'][R]))
        self.assertEqual(out['history'],staged['history'])
        self.assertEqual(out[KEY]['history'],baseline['history'])
        validate_state(out);self.assertEqual(lane.collect(out,f.inv,LATER),(out,False))
        # A non-technical successor cannot revive another configuration.
        changed=deepcopy(staged);changed['history'][-1]['armed']=[R]
        self.assertEqual(list(technical_history(changed,R,LATER)),[pin(new['configs'][R])])
        lane.proof=lambda r,row,tag,c,start,at,historical:self.proof(r,row,tag,prior['configs'][R],start,at)
        with self.assertRaises(ValueError):lane.collect(changed,f.inv,LATER)
        self.assertEqual(changed[KEY]['origins'],{})
    def test_pending_deleted_tag_cannot_be_reused(self):
        self.zero();f=self.f;self.publish();f.step(LATER)
        saved=deepcopy(f.ms()[KEY]['observed'])
        src=f.inv['sources'][R];src['releases']=[x for x in src['releases'] if x['id']!=ID];src['tags'].pop(TAG)
        f.step(LATER);self.assertEqual(saved,f.ms()[KEY]['observed'])
        self.publish(rid='888888889');self.available=True
        _,status=f.step(LATER);self.assertIn('MILESTONES_HOLD',status)
        self.assertEqual(saved,f.ms()[KEY]['observed'])
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)

    def test_old_reservation_and_prospective_boundary(self):
        self.zero();f=self.f;self.available=True;self.publish(at=START)
        f.step(LATER);self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)
        self.assertIn(identity(R,ID),f.ms()['reserved']['ids'])
        f.inv['sources'][R]['releases'][-1]['published_at']=PUBLISHED
        f.step(LATER);self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)
        self.assertEqual(f.ms()[KEY]['origins'],{})
    def test_missing_control_and_drift_do_not_reserve_or_adopt(self):
        self.zero();f=self.f;self.publish();self.available=True
        f.t.svc.milestones=lambda e:f.lane()
        _,status=f.step(LATER);self.assertIn('MILESTONES_HOLD',status)
        self.assertNotIn(identity(R,ID),f.ms()['reserved']['ids'])
        f.t.svc.milestones=lambda e:self.lane();self.gp='9'*64
        _,status=f.step(LATER);self.assertIn('MILESTONES_HOLD',status)
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)
    def test_app_and_owner_coexist(self):
        f=self.f
        # Use the original local App fixture before installing owner authority.
        f.t.svc.milestones=lambda e:f.lane()
        f.update(armed=[R]);f.t.svc.at=rb.AUTH_AT;cfg=f.bundle['configs'][R]
        from mc01_rb_intents import MILESTONE_AUTH, draft_checked
        d=dict(id=999999999,tag_name='app-fixture',target_commitish='a'*40,draft=True,
            prerelease=True,published_at=None,name='fixture',body='synthetic only',assets=[])
        a=dict(schema=MILESTONE_AUTH,repository=R,draft=str(d['id']),tag=d['tag_name'],
            target=d['target_commitish'],actor=OWNER,triggering_actor=OWNER,event='workflow_dispatch',
            attempt=1,run='991',workflow_id=cfg['workflow_id'],workflow_sha=cfg['workflow_sha'],
            at=rb.AUTH_AT,operation='PUBLISH',prerelease=True)
        a['draft_digest']=draft_checked(d,a);f.drafts[(R,a['draft'])]=d;f.auth[a['run']]=a
        _,k=f.lane().journal(f.t.svc.storage,f.t.svc.output,rb.AUTH_AT,'intent',R,a['run'])
        f.t.svc.milestones=lambda e:self.lane();self.zero()
        f.t.svc.at=rb.ATTEMPT
        class P:
            def publish(self,*args):args[-1]();f.make_original(k,a)
        f.lane().journal(f.t.svc.storage,f.t.svc.output,rb.ATTEMPT,'attempt',R,k,publisher=P())
        self.publish();self.available=True;f.step(LATER)
        s=f.ms();self.assertEqual(len(s['adopted']),1);self.assertEqual(len(s[KEY]['origins']),1)
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],24)
        self.assertEqual(len(f.state()[0]['credits']['RELEASES']),2)
    def test_revocation_preserves_credit_and_blocks_new(self):
        self.zero();f=self.f;self.publish();self.available=True;f.step(LATER)
        saved=deepcopy(f.ms()[KEY]['origins'])
        self.g=dict(self.g,generation=2,previous=pin(self.g),status='REVOKED');self.gp=pin(self.g)
        self.publish(rid='888888889',tag='second-fixture')
        f.step(LATER);self.assertEqual(saved,f.ms()[KEY]['origins'])
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],23)
    def test_late_control_drift_drops_owner_candidate(self):
        self.zero();f=self.f;self.publish();self.available=True
        original=f.t.svc.storage.base.save
        def drift(expected,files,**kw):
            self.gp='9'*64;return original(expected,files,**kw)
        with patch.object(f.t.svc.storage.base,'save',side_effect=drift):
            _,status=f.step(LATER)
        self.assertIn('HOLD_CONTROL_DRIFT',status)
        self.assertEqual(f.state()[1]['metrics']['RELEASES']['value'],22)
        self.assertEqual(f.ms()[KEY]['origins'],{})

if __name__=='__main__':unittest.main()
