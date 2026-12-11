import unittest
from mc01_history import replay, fingerprint, key
from mc01_candidate import Blocked

def fixture():
    e=dict(metric='github.human_commits',source='github:fixture',id='a'*40,occurred_at='2026-01-01',time_quality='DIRECT_VERIFIED')
    e2=dict(e,id='b'*40);e3=dict(e,id='c'*40)
    def arc(rows):return dict(schema_version='0.1.0',visibility='PRIVATE',events=rows)
    d=dict(event_key=key(e2),responsibility='OWNER_DELEGATED',eligible_personal=True,source_event_sha256=fingerprint(e2),evidence_refs=['fixture'],mandate_ref='fixture',delivery_ref='fixture',acceptance_ref='fixture')
    led=dict(schema_version='0.1.0',visibility='PRIVATE',policy='OWNER_ONLY_SHADOW_CANDIDATE_V1',decisions=[d])
    names=('COMMITS','RELEASES','BUILDS','MERGES','REVISIONS','TEST SESSIONS');t={n:0 for n in names};t['COMMITS']=3;o=dict(t,COMMITS=2)
    run=dict(counters=dict(technical=t,owner_only=o),responsibility_breakdown={'HISTORIC_OWNER_SCOPE_ATTESTED':1,'OWNER_DELEGATED':1,'UNKNOWN':1})
    queue=dict(pending_review=[dict(event_key=key(e3),metric=e3['metric'],reason='UNKNOWN',source_event_sha256=fingerprint(e3))],excluded_external=[],blocked_lineage=[])
    return [arc([e]),arc([e,e2,e3]),led,t,run,queue]

class History(unittest.TestCase):
    def test_exact_membership(self):
        result=replay(*fixture());self.assertEqual(result['counts']['COMMITS'],2);self.assertEqual(result['by_metric']['COMMITS']['OWNER_DELEGATED'],1);self.assertEqual(len(result['review']),1)
    def test_fingerprint_mismatch(self):
        args=fixture();args[2]['decisions'][0]['source_event_sha256']='f'*64
        with self.assertRaises(Blocked):replay(*args)
    def test_queue_mismatch(self):
        args=fixture();args[5]['pending_review']=[]
        with self.assertRaises(Blocked):replay(*args)
    def test_orphan(self):
        args=fixture();args[2]['decisions'][0]['parents']=['missing']
        with self.assertRaises(Blocked):replay(*args)
