"""Offline regression oracle for DB-EVID-001, independent of any provider."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from evidence import Journal
from memory import Blocked, digest, canonical
from private_archive import export_private, restore_private, restore_to_directory, schema
from chronicle import project
from consumer import load_snapshot

R='101'; B='refs/heads/topic'; P='1'
T0,T1,T2,T3,T4,T5=[f'2026-11-24T{h:02}:00:00Z' for h in range(10,16)]
CHANNEL='removal_receipt/v1'

def row(rid, at=None, payload=None):
    return dict(id=rid,payload=payload or {'head':'same-synthetic-sha'},source_at=at,evidence={'ref':'fixture-listing'})

def proof(rid=B,eid='delivery-1',at=T2,**kw):
    return dict(id=rid,delivery_id=eid,source_at=at,evidence={'ref':'fixture-proof:'+eid,'verified':True,**kw})

def apply(j,kind,until,rows=(),removals=(),full=True,fault=False,**kw):
    cp=j.checkpoint(R,kind)
    b=dict(expected=cp['revision'],until=until,rows=list(rows),removals=list(removals),complete=full,enumeration_verified=full,anchor=None,**kw)
    c=dict(until=until,since=None if full else cp['cutoff'],scope='ENUMERATION' if full else 'UPDATED_WINDOW',quality='OBSERVED_NOT_EXHAUSTIVE_HISTORY',gaps=['BETWEEN_POLLS','ACCESS_VISIBILITY','API_NOT_SNAPSHOT_ISOLATED'],count=len(rows),anchor=None,identity_refresh=None,transport_receipts=[])
    return j.apply_observed(R,kind,b,c,fault=fault)

def receipts(j,kind,rid):
    return [json.loads(r['record']) for r in j.evidence(R,kind,rid,CHANNEL)]

def archived(j): return export_private(j,confirm_private=True)
def restored(data,manifest): return restore_private(data,manifest,trusted_manifest_sha256=hashlib.sha256(manifest).hexdigest())
def view(j,kind):
    d,m=project(j.db,[(R,kind)],mode='local')
    return load_snapshot(d,m,trusted_manifest_sha256=hashlib.sha256(m).hexdigest())
def state(j,kind): return j.rows(R,kind)[0]['state']
def actions(j,kind): return [r['action'] for r in j.history(R,kind)]

class Evidence(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:'); self.addCleanup(self.j.close)
    def absent(self,kind='branch',rid=B):
        apply(self.j,kind,T0,[row(rid,T0 if kind!='branch' else None)])
        apply(self.j,kind,T1)
    def removed(self):
        self.absent(); apply(self.j,'branch',T2,removals=[proof()])
    def recreated(self):
        self.absent(); apply(self.j,'branch',T2,[row(B)])
    def rollback(self,operation):
        before=self.j.snapshot(); old=archived(self.j)
        with self.assertRaises((Blocked,ValueError,sqlite3.DatabaseError)):operation()
        self.assertEqual(before,self.j.snapshot());self.assertEqual(old,archived(self.j));self.assertFalse(self.j.db.in_transaction)
    def assertReceipt(self,record,original,correlation):
        self.assertEqual(record['input'],original); self.assertEqual(record['input_sha256'],digest(original))
        self.assertEqual(record['correlation'],correlation)
    def test_01_same_state_release_retains_proof_after_restore(self):
        self.absent('release',P); before=self.j.history(R,'release'); old=self.j.rows(R,'release'); p=proof(P)
        apply(self.j,'release',T2,removals=[p]); self.assertEqual(before,self.j.history(R,'release'));self.assertEqual(old,self.j.rows(R,'release'))
        self.assertEqual(len(receipts(self.j,'release',P)),1);self.assertReceipt(receipts(self.j,'release',P)[0],p,'CALLER_ASSERTION_ONLY')
        self.assertIsNone(receipts(self.j,'release',P)[0]['proof_observation_seq'])
        with closing(restored(*archived(self.j))) as j:
            self.assertEqual(j.snapshot(),self.j.snapshot()); self.assertEqual(receipts(j,'release',P),receipts(self.j,'release',P))
    def test_02_private_receipt_not_chronicle(self):
        self.absent('release',P)
        with closing(restored(*archived(self.j))) as control:
            apply(control,'release',T2); p=proof(P);apply(self.j,'release',T2,removals=[p])
            self.assertEqual(project(control.db,[(R,'release')],mode='local'),project(self.j.db,[(R,'release')],mode='local'))
            self.assertNotIn(p['evidence']['ref'].encode(),b''.join(project(self.j.db,[(R,'release')],mode='local')))
            self.assertNotEqual(archived(control),archived(self.j));self.assertEqual(len(receipts(self.j,'release',P)),1)
    def test_03_ordered_first_branch_proof_preserves_transition(self):
        self.removed();self.assertEqual(actions(self.j,'branch'),['FIRST_OBSERVED','REVIEW_REQUIRED','REMOVED'])
        q=receipts(self.j,'branch',B);self.assertEqual(len(q),1);self.assertReceipt(q[0],proof(),'CALLER_ASSERTION_ONLY')
        self.assertEqual(q[0]['proof_observation_seq'],self.j.history(R,'branch')[-1]['seq'])
        self.assertIn('REMOVED',[r['action'] for r in view(self.j,'branch')[1]])
    def test_04_distinct_proof_same_state_no_new_transition(self):
        self.removed();old=self.j.history(R,'branch');p=proof(eid='delivery-2',at=T3)
        apply(self.j,'branch',T3,removals=[p]);self.assertEqual(old,self.j.history(R,'branch'));q=receipts(self.j,'branch',B);self.assertEqual(len(q),2)
        self.assertReceipt(q[1],p,'CALLER_ASSERTION_ONLY');self.assertIsNone(q[1]['proof_observation_seq'])
    def test_05_distinct_deliveries_same_second(self):
        self.removed();p=proof(eid='delivery-2',at=T2);apply(self.j,'branch',T2,removals=[p]);q=receipts(self.j,'branch',B)
        self.assertEqual(len(q),2);self.assertReceipt(q[1],p,'REVIEW_REQUIRED');self.assertEqual(actions(self.j,'branch').count('REMOVED'),1)
    def test_06_replay_and_conflict(self):
        self.removed();old=self.j.history(R,'branch');d=self.j.snapshot()['deliveries'];q=receipts(self.j,'branch',B)
        apply(self.j,'branch',T3,removals=[proof()]);self.assertEqual(old,self.j.history(R,'branch'));self.assertEqual(d,self.j.snapshot()['deliveries']);self.assertEqual(q,receipts(self.j,'branch',B));self.assertEqual(len(q),1)
        self.rollback(lambda:apply(self.j,'branch',T4,removals=[proof(at=T4)]))
    def test_07_fault_after_receipt_checkpoint_and_coverage(self):
        self.absent('release',P)
        # Inject at the actual Memory.apply argument and the outer Journal boundary separately.
        for point in ('before_checkpoint','after_checkpoint'):
            original=self.j.apply
            def inject(*a,**k): return original(*a,**dict(k,fault=point))
            with patch.object(self.j,'apply',side_effect=inject): self.rollback(lambda:apply(self.j,'release',T2,removals=[proof(P)]))
        self.rollback(lambda:apply(self.j,'release',T2,removals=[proof(P)],fault=True))
    def test_08_late_branch_after_reappearance_full(self):
        self.recreated();p=proof(at=T1);apply(self.j,'branch',T3,removals=[p]);self.assertEqual(state(self.j,'branch'),'REVIEW_REQUIRED')
        self.assertEqual(actions(self.j,'branch'),['FIRST_OBSERVED','REVIEW_REQUIRED','REAPPEARED','REVIEW_REQUIRED'])
        q=receipts(self.j,'branch',B)[0];self.assertReceipt(q,p,'REVIEW_REQUIRED');self.assertIsNone(q['proof_observation_seq']);self.assertEqual(q['absence_observation_seq'],self.j.history(R,'branch')[-1]['seq']);self.assertIsNone(self.j.history(R,'branch')[-1]['source_at'])
    def test_09_newer_timestamp_does_not_prove_incarnation(self):
        self.recreated();p=proof(at=T3);apply(self.j,'branch',T3,removals=[p],full=False)
        self.assertEqual(state(self.j,'branch'),'PRESENT');q=receipts(self.j,'branch',B)[0];self.assertReceipt(q,p,'REVIEW_REQUIRED');self.assertEqual(q['reason'],'INCARNATION_UNPROVEN');self.assertIsNone(q['absence_observation_seq'])
    def test_10_missing_time_no_inferred_transition(self):
        apply(self.j,'branch',T0,[row(B)]);p=proof(at=None);apply(self.j,'branch',T1,removals=[p],full=False)
        self.assertEqual(state(self.j,'branch'),'PRESENT');self.assertEqual(actions(self.j,'branch'),['FIRST_OBSERVED']);q=receipts(self.j,'branch',B)[0];self.assertReceipt(q,p,'REVIEW_REQUIRED');self.assertEqual(q['reason'],'SOURCE_TIME_MISSING')
    def test_11_same_or_earlier_time_no_removal(self):
        apply(self.j,'branch',T0,[row(B)]);apply(self.j,'branch',T1,[row(B)])
        p=proof(at=T1);apply(self.j,'branch',T2,removals=[p],full=False);self.assertEqual(state(self.j,'branch'),'PRESENT');self.assertEqual(receipts(self.j,'branch',B)[0]['reason'],'ORDER_UNPROVEN')
    def test_12_unknown_resource_not_creation(self):
        apply(self.j,'branch',T0);apply(self.j,'branch',T1,removals=[proof(at=T1)]);apply(self.j,'branch',T2,removals=[proof(eid='delivery-2')]);self.assertEqual(self.j.rows(R,'branch'),[])
        self.assertEqual(actions(self.j,'branch'),['REMOVAL_WITHOUT_PRIOR_OBSERVATION']*2);q=receipts(self.j,'branch',B);self.assertEqual(len(q),2);self.assertTrue(all(x['correlation']=='NO_PRIOR_OBSERVATION' for x in q));view(self.j,'branch')
    def test_13_listing_absence_no_removal_or_receipt(self):
        apply(self.j,'branch',T0,[row(B)]);apply(self.j,'branch',T1,full=False);self.assertEqual(state(self.j,'branch'),'PRESENT');apply(self.j,'branch',T2);self.assertEqual(state(self.j,'branch'),'REVIEW_REQUIRED');self.assertEqual(receipts(self.j,'branch',B),[])
    def test_14_invalid_proof_rollback(self):
        self.absent(); bad=[proof(verified=False),proof(at=T4),proof(ref=''),proof(ref=42),proof(eid=' ')]
        for p in bad:
            with self.subTest(p=p):self.rollback(lambda:apply(self.j,'branch',T2,removals=[p]))
    def test_15_new_receipts_survive_disk_restore_and_resume(self):
        self.removed();data,manifest=archived(self.j)
        with tempfile.TemporaryDirectory() as parent:
            path=restore_to_directory(data,manifest,trusted_manifest_sha256=hashlib.sha256(manifest).hexdigest(),destination=Path(parent)/'restored',source_root=Path(__file__).resolve().parent)
            with closing(Journal(path,source_root=Path(__file__).resolve().parent)) as j:
                self.assertEqual(archived(j),(data,manifest));self.assertEqual(receipts(j,'branch',B),receipts(self.j,'branch',B));apply(j,'branch',T3,removals=[proof(eid='delivery-2',at=T3)]);self.assertEqual(len(receipts(j,'branch',B)),2)
            with closing(Journal(path,source_root=Path(__file__).resolve().parent)) as j:self.assertEqual(len(receipts(j,'branch',B)),2)
    def test_16_archive_semantic_fingerprint_crosslink(self):
        self.removed();data,manifest=archived(self.j);rows=[json.loads(x) for x in data.splitlines()]; self.assertTrue(any(r['table']=='evidence_log' for r in rows));row_e=next(r for r in rows if r['table']=='evidence_log');rec=json.loads(row_e['row'][-1]);rec['input']['delivery_id']='forged-delivery';rec['input_sha256']=digest(rec['input']);row_e['row'][-1]=canonical(rec);row_e['row'][-2]=digest(rec)
        bad=b''.join(canonical(r).encode()+b'\n' for r in rows);m=json.loads(manifest);m['data_sha256']=hashlib.sha256(bad).hexdigest();m['data_bytes']=len(bad);mf=canonical(m).encode()+b'\n'
        with self.assertRaises((Blocked,ValueError)):restored(bad,mf)
        self.assertEqual(archived(self.j),(data,manifest))
    def test_17_independent_absence_on_replay(self):
        self.removed();apply(self.j,'branch',T3,[row(B)]);apply(self.j,'branch',T4,removals=[proof()]);self.assertEqual(state(self.j,'branch'),'REVIEW_REQUIRED');self.assertEqual(len(receipts(self.j,'branch',B)),1);self.assertEqual(actions(self.j,'branch').count('REMOVED'),1)
    def test_18_db_fault_during_receipt_insert(self):
        self.absent();self.j.db.execute("CREATE TEMP TRIGGER fail_receipt BEFORE INSERT ON evidence_log BEGIN SELECT RAISE(ABORT, 'injected write failure'); END")
        self.rollback(lambda:apply(self.j,'branch',T2,removals=[proof()]));self.j.db.execute('DROP TRIGGER fail_receipt');apply(self.j,'branch',T2,removals=[proof()]);self.assertEqual(len(receipts(self.j,'branch',B)),1)
    def test_19_last_good_consumer(self):
        self.removed();d,m=project(self.j.db,[(R,'branch')],mode='local');trusted=hashlib.sha256(m).hexdigest();last=load_snapshot(d,m,trusted_manifest_sha256=trusted);current=last
        for body,expected in [(d+b'\n',trusted),(d,'0'*64)]:
            try:current=load_snapshot(body,m,trusted_manifest_sha256=expected)
            except ValueError:pass
            self.assertIs(current,last)
    def test_20_reserved_channel_cannot_bypass_writer(self):
        self.absent();before=self.j.snapshot()
        with self.assertRaises(Blocked):
            with self.j.tx():self.j.append_evidence(R,'branch',B,CHANNEL,T2,{'fake':True})
        self.assertEqual(before,self.j.snapshot())
    def test_21_legacy_archive_no_backfill(self):
        p=Path(__file__).parent/'legacy';d=(p/'body.ndjson').read_bytes();m=(p/'manifest.json').read_bytes();trusted=(p/'receipt.txt').read_text().strip()
        with closing(restore_private(d,m,trusted_manifest_sha256=trusted)) as j:
            self.assertEqual(archived(j),(d,canonical(dict(json.loads(m),engine_version='0.7.0')).encode()+b'\n'));self.assertEqual(receipts(j,'release',P),[]);self.assertEqual(len(j.snapshot()['deliveries']),1)
            apply(j,'release',T3,removals=[proof(P)]);self.assertEqual(receipts(j,'release',P),[]);self.assertEqual(len(j.snapshot()['deliveries']),1)
            apply(j,'release',T4,removals=[proof(P,'delivery-2',T4)]);self.assertEqual(len(receipts(j,'release',P)),1);self.assertEqual(len(j.snapshot()['deliveries']),2)

    def test_22_legacy_disk_restore_writer_marker(self):
        p=Path(__file__).parent/'legacy';d=(p/'body.ndjson').read_bytes();m=(p/'manifest.json').read_bytes();trusted=(p/'receipt.txt').read_text().strip()
        with tempfile.TemporaryDirectory() as parent:
            path=restore_to_directory(d,m,trusted_manifest_sha256=trusted,destination=Path(parent)/'restored',source_root=Path(__file__).resolve().parent)
            self.assertEqual((path.parent/'restore-manifest.json').read_bytes(),m)
            with closing(Journal(path,source_root=Path(__file__).resolve().parent)) as j:
                self.assertEqual(archived(j),(d,canonical(dict(json.loads(m),engine_version='0.7.0')).encode()+b'\n'))
                self.assertEqual(receipts(j,'release',P),[])
                apply(j,'release',T3,removals=[proof(P,'new-delivery',T3)])
                self.assertEqual(len(receipts(j,'release',P)),1)
    def test_23_unknown_engine_refused(self):
        self.removed();d,m=archived(self.j)
        for version in ('0.5.0','0.8.0','9.9.9',None,True,[]):
            with self.subTest(version=version):
                bad=canonical(dict(json.loads(m),engine_version=version)).encode()+b'\n'
                with self.assertRaises(ValueError):restored(d,bad)
    def test_24_new_writer_marker_and_roundtrip(self):
        self.removed();d,m=archived(self.j);self.assertEqual(json.loads(m)['engine_version'],'0.7.0')
        with closing(restored(d,m)) as j:self.assertEqual(archived(j),(d,m))

if __name__=='__main__':unittest.main(verbosity=2)
