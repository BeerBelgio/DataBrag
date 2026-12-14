"""New R2 preparation seam only. No M3/R1 campaign replay or remote writes."""
import json,unittest,os
from copy import deepcopy
from pathlib import Path
from mc01_candidate import pin
from mc01_milestones import (REGISTRY, INDEX, DES, EXCLUDED, inventory_checked, counts,
    stable_inventory,boundary_proposal,initial_state,identity,tag_identity,fixture_adopt,
    observe_alternative,project_metric,coverage_proposal,state_checked)
from mc01_milestone_source import receipt_preview,CALLER
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_milestone_provider import proposal
from des_snapshot import metric

HERE=Path(__file__).resolve().parent
OBS=json.loads((HERE/'fixtures/mc01-r2-observed.json').read_text())
AT='2026-12-14T11:00:00Z'; AFTER='2026-12-14T12:00:00Z'
BASE={'id':'ag04-pr8-b2','value':19,'cutoff':'2026-12-02T14:21:23Z','scope':'releases-owner','policy':'DES-RECOVERY/1'}
OLD=metric(19,'BASELINE_ONLY','releases-owner',BASE,baseline=BASE)

def candidate():
    b=boundary_proposal(OBS,deepcopy(OBS),AT,OLD,visibility='CONNECTOR_VISIBLE')
    return b,initial_state(b,pin(b))

def origin(s,repo=INDEX,**changes):
    return dict(schema='mc01-milestone-fixture-origin/1',scope='ISOLATED_FIXTURE_ONLY',boundary=s['boundary_pin'],
                repository=repo,release='999999999',tag='synthetic-r2-fixture',target='a'*40,prerelease=True,
                published_at=AFTER,journal_pin='b'*64,receipt_pin='c'*64,**{}) | changes

class Contract(unittest.TestCase):
    def test_inventory_22_and_zero(self):
        c=counts(OBS);self.assertEqual(sum(v['release'] for v in c.values()),18)
        self.assertEqual(sum(v['prerelease'] for v in c.values()),4)
        b,s=candidate();self.assertEqual(b['baseline']['value'],22);self.assertFalse(b['history_complete'])
        self.assertIsNone(b['authority']);self.assertEqual(len(s['reserved']['ids']),22)
        self.assertEqual(project_metric(s)['value'],22);self.assertEqual(project_metric(s)['delta'],0)
        self.assertEqual(b['historical_metric'],OLD);self.assertEqual(b['adopted'],[])
        self.assertEqual(len(coverage_proposal(b,pin(b))['sources']),8)
    def test_draft_plain_tag_and_private_pilot(self):
        x=deepcopy(OBS);src=x['sources'][INDEX]
        src['releases'].append(dict(id='999999998',tag='old-draft',draft=True,prerelease=True,published_at=None))
        src['tags']['old-plain']=dict(type='commit',sha='a'*40,target='a'*40)
        b=boundary_proposal(x,x,AT,OLD,visibility='SYNTHETIC_FIXTURE');s=initial_state(b,pin(b))
        self.assertEqual(project_metric(s)['value'],22)
        self.assertIn(identity(INDEX,'999999998'),s['reserved']['ids']);self.assertIn(tag_identity(INDEX,'old-plain'),s['reserved']['tags'])
        for r in EXCLUDED:
            bad=deepcopy(x);bad['sources'][r]=src
            with self.assertRaises(ValueError):inventory_checked(bad)
    def test_inventory_drift_duplicate_missing_tag(self):
        x=deepcopy(OBS);x['sources'][INDEX]['head']='b'*40
        with self.assertRaises(ValueError):stable_inventory(OBS,x)
        x=deepcopy(OBS);x['sources'][INDEX]['releases'].append(x['sources'][INDEX]['releases'][-1])
        with self.assertRaises(ValueError):inventory_checked(x)
        x=deepcopy(OBS);x['sources'][INDEX]['tags'].pop('0.25.0')
        with self.assertRaises(ValueError):inventory_checked(x)
    def test_prerelease_plus_one_promotion_and_replay(self):
        b,s=candidate();o=origin(s);n,status=fixture_adopt(s,o,pin(o),[INDEX],fresh=lambda:True)
        self.assertEqual(status,'ISOLATED_PLUS_ONE');self.assertEqual(project_metric(n)['value'],23)
        self.assertEqual(project_metric(s)['value'],22)
        p=observe_alternative(n,INDEX,dict(id=o['release'],tag=o['tag'],draft=False,prerelease=False,published_at=AFTER))
        self.assertEqual(p,n);self.assertTrue(p['origins'][identity(INDEX,o['release'])]['prerelease'])
        self.assertEqual(fixture_adopt(p,o,pin(o),[INDEX],fresh=lambda:True),(p,'REPLAY'))
        edit=dict(o,prerelease=False)
        with self.assertRaises(ValueError):fixture_adopt(p,edit,pin(edit),[INDEX],fresh=lambda:True)
        self.assertEqual(project_metric(p)['delta'],1)
    def test_reserved_tag_alias_and_observed_alternative(self):
        b,s=candidate();o=origin(s,tag='0.25.0')
        with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),[INDEX],fresh=lambda:True)
        o=origin(s,release='477090376')
        with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),[INDEX],fresh=lambda:True)
        o=origin(s);row=dict(id=o['release'],tag=o['tag'],draft=False,prerelease=True,published_at=AFTER)
        n=observe_alternative(s,INDEX,row);self.assertEqual(project_metric(n)['value'],22)
        with self.assertRaises(ValueError):fixture_adopt(n,o,pin(o),[INDEX],fresh=lambda:True)
        # A recreated release with another ID but identical tag is never new.
        changed=dict(o,release='999999997')
        with self.assertRaises(ValueError):fixture_adopt(n,changed,pin(changed),[INDEX],fresh=lambda:True)
        # Tombstones cannot be discarded from the bootstrap.
        bad=deepcopy(s);bad['reserved']['ids'].pop(next(iter(bad['reserved']['ids'])))
        with self.assertRaises(ValueError):state_checked(bad)
    def test_arming_drift_scope_and_retroactivity(self):
        b,s=candidate();o=origin(s)
        for arm in ([],[DES],[INDEX,DES]):
            with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),arm,fresh=lambda:True)
        with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),[INDEX],fresh=lambda:False)
        it=iter([True,False])
        with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),[INDEX],fresh=lambda:next(it))
        self.assertEqual(project_metric(s)['value'],22)
        for o in (origin(s,published_at=AT),origin(s,scope='PRODUCTIVE'),origin(s,repository='1494780982')):
            with self.assertRaises(ValueError):fixture_adopt(s,o,pin(o),[o['repository']],fresh=lambda:True)
    def test_receipt_all_eight_sources_and_no_push_loop(self):
        for r,name in REGISTRY.items():
            i=dict(schema='mc01-milestone-intent-preview/1',scope='ISOLATED_FIXTURE_ONLY',repository=r,
                   release='999999999',tag='synthetic-r2-fixture',target='a'*40,prerelease=True,
                   boundary='b'*64,config='c'*64,attempt_head='d'*40,executor=12345,workflow_id='67890',intent_at=AT)
            e={'action':'published','repository':{'id':int(r),'full_name':name},'sender':{'id':12345},'release':{'id':999999999,'tag_name':i['tag'],'draft':False,'prerelease':True,'published_at':AFTER}}
            c=dict(GITHUB_EVENT_NAME='release',GITHUB_REPOSITORY_ID=r,GITHUB_REPOSITORY=name,GITHUB_ACTOR_ID='12345',GITHUB_RUN_ID='999',GITHUB_RUN_ATTEMPT='1',GITHUB_REF='refs/tags/'+i['tag'],GITHUB_SHA=i['target'])
            run=dict(id=999,workflow_id=67890,path=CALLER,event='release',run_attempt=1,repository={'id':int(r)},head_repository={'id':int(r)},actor={'id':12345},triggering_actor={'id':12345},head_sha=i['target'],status='completed',conclusion='success')
            status,rc=receipt_preview(e,c,run,i,pin(i),[r]);self.assertEqual(status,'PREVIEW_NO_CREDIT');self.assertTrue(rc['prerelease'])
            self.assertEqual(receipt_preview(dict(e,action='edited'),c,run,i,pin(i),[r])[0],'IGNORE_NOT_PUBLICATION')
            self.assertEqual(receipt_preview(e,dict(c,GITHUB_EVENT_NAME='push'),run,i,pin(i),[r])[0],'IGNORE_NOT_PUBLICATION')
            with self.assertRaises(ValueError):receipt_preview(e,dict(c,GITHUB_RUN_ATTEMPT='2'),run,i,pin(i),[r])
            with self.assertRaises(ValueError):receipt_preview(e,c,dict(run,conclusion='failure'),i,pin(i),[r])
            with self.assertRaises(ValueError):receipt_preview(dict(e,release=dict(e['release'],prerelease=False)),c,run,i,pin(i),[r])

class ProviderPreview(unittest.TestCase):
    def test_real_r1_reader_preserved_and_preview_other_metrics(self):
        # Reuse setup only; no previous campaign executed. Real R1 reader.
        import test_mc01_prod_runtime as a2
        import mc01_prod_runtime as rt
        t=a2.Runtime('test_entrypoint_native_increment_revocation_and_renewal');t.setUp();self.addCleanup(t.doCleanups)
        files=t.s.current()[1];before=deepcopy(files)
        q,d,_,parts=rt.read_runtime(files);x=deepcopy(OBS)
        for src in x['sources'].values():
            for row in src['releases']:row['published_at']='2026-12-01T00:00:00Z'
        b=boundary_proposal(x,x,'2026-12-02T00:00:00Z',d['metrics']['RELEASES'],visibility='SYNTHETIC_FIXTURE');s=initial_state(b,pin(b))
        meta,raw=proposal(files,s);preview=json.loads(raw)
        self.assertEqual(preview['metrics']['RELEASES']['value'],22)
        self.assertEqual(preview['sources'],d['sources']);self.assertEqual(preview['projects'],d['projects'])
        self.assertEqual({k:v for k,v in preview['metrics'].items() if k!='RELEASES'},{k:v for k,v in d['metrics'].items() if k!='RELEASES'})
        self.assertEqual(files,before);self.assertEqual(rt.consumer_state(files),q)
        # Installed R1/A2 contract must reject the new raw snapshot.
        with self.assertRaises(ValueError):RecoveryCodec().validate(raw,meta['preview_snapshot_sha256'])
        c=RecoveryCodec();payload=c.unseal(files[STATE]);payload['public_pin']='f'*64
        with self.assertRaises(ValueError):proposal({STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]},s)
