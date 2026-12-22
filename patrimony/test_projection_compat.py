"""Regression for the exact persisted census preceding retirement of R3 shadow."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from patrimony import checkpoint as cp
from patrimony.projection import aggregate, current_aggregate, POLICY, PROVIDER, read, sha

HERE = Path(__file__).parent
PREVIOUS = '41dd082f0cf5008cfb224f1071614006cf06152521dda94e278b5e5109f92f3f'
AT = '2026-12-22T10:17:28Z'
NEXT = '2026-12-22T12:00:00Z'


class RetirementCompatibility(unittest.TestCase):
    def setUp(self):
        raw = Path(os.environ['PATRIMONY_LIVE_RECEIPT']).read_bytes()
        doc = json.loads(raw)
        self.record = doc['payload']['patrimony']
        self.assertEqual(self.record['observed_at'], AT)
        self.assertEqual(self.record['observation_sha256'],
                         '842febf69b781413291bd7d03f0ed685057d6def7669086fd9adde083618a3ab')
        self.assertEqual(self.record['observation']['provider_sha256'], PREVIOUS)
        self.assertEqual(self.record['observation']['policy_sha256'], POLICY)

    def test_exact_persisted_checkpoint_is_readable_without_mutation(self):
        record = deepcopy(self.record)
        self.assertEqual(cp.validate(self.record), record)
        self.assertEqual(aggregate(self.record['observation']), record['observation'])
        self.assertEqual(self.record, record)

    def test_old_providers_are_read_only_not_new_census(self):
        old = json.loads((HERE / 'r3-aggregate.json').read_bytes())
        self.assertEqual(aggregate(old), old)
        for observation in (old, self.record['observation']):
            with self.assertRaisesRegex(ValueError, 'obsolete reader'):
                current_aggregate(observation)

    def test_unknown_provider_and_mixed_policy_fail_closed(self):
        for changes in ({'provider_sha256': '0' * 64}, {'policy_sha256': '0' * 64}):
            with self.assertRaisesRegex(ValueError, 'provider/policy drift'):
                aggregate(dict(self.record['observation'], **changes))

    def test_new_provider_can_advance_without_rewriting_history(self):
        old = deepcopy(self.record)
        fresh = dict(old['observation'], provider_sha256=PROVIDER, evidence_sha256='e' * 64)
        self.assertEqual(current_aggregate(fresh), fresh)
        nxt = cp.select(self.record, fresh, NEXT)
        self.assertEqual(nxt['observation'], fresh)
        self.assertEqual(nxt['observed_at'], NEXT)
        self.assertEqual(self.record, old)

    @unittest.skipUnless(os.environ.get('PATRIMONY_LIVE_CHECKPOINT') and os.environ.get('PATRIMONY_LIVE_SNAPSHOT'),
                         'requires exact public persisted state and snapshot')
    def test_full_persisted_runtime_and_projection(self):
        from mc01_recovery import STATE, SNAPSHOT
        import mc01_prod_runtime as rt
        import mc01_prod_milestone as ms
        files = {STATE: Path(os.environ['PATRIMONY_LIVE_CHECKPOINT']).read_bytes(),
                 SNAPSHOT: Path(os.environ['PATRIMONY_LIVE_SNAPSHOT']).read_bytes()}
        self.assertEqual(sha(files[SNAPSHOT]), '65b5f58339ab539946a48db43379eed9bbeee79af4352abce77cac4315dd5101')
        core = rt.consumer_state(files)
        base, state = ms.compatibility(files)
        self.assertEqual(state[cp.KEY], self.record)
        self.assertEqual(ms.pack(base, state), files)
        projection = cp.review_projection(files)
        decoded = read(projection, sha(projection))
        self.assertEqual(decoded['observation'], self.record['observation'])
        self.assertEqual(decoded['metrics']['COMMITS']['value'], 1430)
        self.assertEqual(decoded['metrics']['MERGES']['value'], 139)
        self.assertEqual(decoded['metrics']['LOC']['value'], 98957)
        self.assertEqual(core['snapshot'], sha(files[SNAPSHOT]))
        self.assertFalse(decoded['publication_authorized'])
        self.assertEqual(decoded['credit_delta'], 0)
