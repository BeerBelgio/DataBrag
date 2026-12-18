"""Real R2 entrypoint and GitFiles against temporary local bare repos only."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
import mc01_prod_milestone as ms
import mc01_prod_runtime as rt
from patrimony import checkpoint as cp
from patrimony.projection import encode, read, sha
import test_mc01_prod_r2_persistent as r2

HERE = Path(__file__).parent
AT = '2026-12-10T00:15:00Z'
NEXT = '2026-12-10T01:00:00Z'
AFTER = '2026-12-10T02:00:00Z'


def fixture():
    return json.loads((HERE / 'r3-aggregate.json').read_bytes())


def changed():
    data = fixture()
    data['evidence_sha256'] = 'b' * 64
    data['detail']['source']['loc_unique'] -= 1
    data['metrics']['LOC'] -= 1
    return data


class Reader:
    def __init__(self):
        self.data = fixture()
        self.calls = 0

    def acquire(self):
        self.calls += 1
        return deepcopy(self.data)

    def fresh(self, expected):
        return sha(encode(self.data)) == expected


class Checkpoint(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('PATRIMONY_CHECKPOINT'), 'requires pinned R2 checkpoint')
    def test_pinned_r2_checkpoint_roundtrip(self):
        files = {STATE: Path(os.environ['PATRIMONY_CHECKPOINT']).read_bytes(),
                 SNAPSHOT: Path(os.environ['PATRIMONY_LEGACY']).read_bytes()}
        self.assertEqual(sha(files[STATE]), '8ef0efc08cab144fd4103711c05b9408ad17310af37308ea0f795ef2d6f6a328')
        self.assertEqual(sha(files[SNAPSHOT]), 'f04ec110540309dff93d9f374d72bba109f31cac9fc7118ec66848939a94b45f')
        core = rt.consumer_state(files)
        base, state = ms.compatibility(files)
        self.assertNotIn(cp.KEY, state)
        self.assertTrue(ms.pack(base, state) == files)
        state[cp.KEY] = cp.select(None, fixture(), '2026-12-18T10:00:00Z')
        result = ms.pack(base, state)
        self.assertTrue(result[SNAPSHOT] == files[SNAPSHOT])
        self.assertTrue(rt.consumer_state(result) == core)
        raw = cp.review_projection(result)
        self.assertEqual(read(raw, sha(raw))['observation'], fixture())
        # Reverse the format change in memory only, without restoring stale refs.
        original, restored = ms.compatibility(result)
        del restored[cp.KEY]
        self.assertTrue(ms.pack(original, restored) == files)

    def test_strict_monotonic_transition(self):
        a = cp.select(None, fixture(), AT)
        self.assertEqual(cp.select(a, fixture(), NEXT), a)
        b = cp.select(a, changed(), NEXT)
        self.assertEqual(b['observation']['metrics']['LOC'], 97108)
        for t in (AT, NEXT):
            with self.assertRaises(ValueError):
                cp.select(b, fixture(), t)
        clash = changed()
        clash['evidence_sha256'] = fixture()['evidence_sha256']
        with self.assertRaises(ValueError):
            cp.select(a, clash, NEXT)

    def test_no_private_payload_partial_or_fabricated_zero(self):
        reader = Reader()
        for key, val in [('head_vector', {}), ('rows', []), ('coverage', 8),
                         ('replay', 'MISMATCH'), ('provider_sha256', 'a'*64)]:
            reader.data = dict(fixture(), **{key: val})
            pending = cp.prepare({}, reader, AT)
            self.assertEqual(pending.status, 'HOLD_INVALID')
            self.assertIsNone(pending.record)
        reader.data = fixture()
        reader.data['detail']['source']['private_path'] = 'sensitive'
        self.assertIsNone(cp.prepare({}, reader, AT).record)
        reader.data = fixture()
        reader.data['metrics']['LOC'] = reader.data['detail']['source']['loc_unique'] = 0
        self.assertIsNone(cp.prepare({}, reader, AT).record)
        for group in reader.data['detail'].values():
            for k in group:
                group[k] = 0
        reader.data['metrics'] = {k: 0 for k in reader.data['metrics']}
        self.assertEqual(cp.prepare({}, reader, AT).status, 'STORED')

    def test_no_reader_or_bootstrap_and_corrupt_prior(self):
        reader = Reader()
        self.assertIsNone(cp.prepare(None, reader, AT).record)
        self.assertEqual(reader.calls, 0)
        state = {cp.KEY: cp.select(None, fixture(), AT)}
        self.assertEqual(cp.prepare(state, None, NEXT).status, 'HELD')
        state[cp.KEY]['observation_sha256'] = '0'*64
        with self.assertRaises(ValueError):
            cp.prepare(state, reader, NEXT)
        self.assertEqual(reader.calls, 0)


class Intake(unittest.TestCase):
    def setUp(self):
        self.fx = r2.Persistent('test_zero_and_disabled_continuity')
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.t = self.fx.t
        self.reader = Reader()
        self.t.svc.patrimony = self.reader

    def install(self):
        self.fx.zero()
        self.assertEqual(self.reader.calls, 0)
        self.assertNotIn(cp.KEY, self.fx.ms())
        with self.assertRaises(ValueError):
            cp.review_projection(self.t.s.current()[1])
        old = self.t.o.current()
        head, status = self.fx.step(AT)
        self.assertIn('PATRIMONY_STORED', status)
        self.assertEqual(old, self.t.o.current())
        self.assertEqual(self.fx.ms()[cp.KEY], cp.select(None, fixture(), AT))
        return head

    def test_roundtrip_replay_and_new_trio(self):
        head = self.install()
        files = self.t.s.read(head)
        before = rt.read_runtime(files)
        self.assertEqual(set(files), {STATE, SNAPSHOT})
        self.assertEqual(self.fx.step(AT)[0], head)
        self.assertIn('PATRIMONY_REPLAY', self.fx.step(AT)[1])
        self.reader.data = changed()
        self.assertIn('PATRIMONY_STORED', self.fx.step(NEXT)[1])
        current = self.t.s.current()[1]
        self.assertEqual(current[SNAPSHOT], files[SNAPSHOT])
        self.assertEqual(before[0]['credits'], rt.consumer_state(current)['credits'])
        projection = cp.review_projection(current)
        doc = read(projection, sha(projection))
        self.assertEqual(doc['metrics']['LOC']['value'], 97108)
        self.assertFalse(doc['publication_authorized'])
        self.assertEqual(doc['credit_delta'], 0)
        for k in ('RELEASES','COMMITS','MERGES','PROJECTS','ACTIVITIES'):
            self.assertEqual(doc['metrics'][k], before[1]['metrics'][k])

    def test_provider_failure_during_release_recovery(self):
        key, auth = self.fx.begin()
        self.fx.step('2026-12-10T00:07:00Z')
        record = self.fx.ms()[cp.KEY]
        self.t.svc.at = r2.rb.ATTEMPT
        outer = self
        class Publisher:
            def publish(self, *args):
                args[-1]()
                outer.fx.make_original(key, auth)
        self.fx.lane().journal(self.t.svc.storage, self.t.svc.output,
                               r2.rb.ATTEMPT, 'attempt', auth['repository'], key,
                               publisher=Publisher())
        self.assertEqual(self.fx.ms()[cp.KEY], record)
        with patch.object(self.reader, 'acquire', side_effect=OSError('private diagnostic')):
            _, status = self.fx.step(NEXT)
        self.assertIn('PATRIMONY_HOLD_ACQUISITION', status)
        self.assertNotIn('private', status)
        self.assertEqual(self.fx.ms()[cp.KEY], record)
        self.assertEqual(len(self.fx.ms()['adopted']), 1)
        projection = cp.review_projection(self.t.s.current()[1])
        doc = read(projection, sha(projection))
        self.assertEqual(doc['metrics']['RELEASES']['value'], 23)
        self.assertEqual(doc['observation'], fixture())

    def test_late_drift_keeps_ordinary_progress(self):
        self.install()
        record = self.fx.ms()[cp.KEY]
        self.reader.data = changed()
        self.t.f.x.add_first()
        with patch.object(self.reader, 'fresh', return_value=False) as guard:
            _, status = self.fx.step(AFTER)
        guard.assert_called_once_with(sha(encode(changed())))
        self.assertIn('PATRIMONY_HOLD_DRIFT', status)
        self.assertEqual(self.fx.ms()[cp.KEY], record)
        self.assertEqual(self.t.val()['COMMITS'], 1372)
        self.assertEqual(self.t.val()['MERGES'], 120)

    def test_competing_writer_wins_without_retry(self):
        head = self.install()
        original = self.t.s.current()[1]
        self.reader.data = changed()
        base, state = ms.compatibility(original)
        # Another process commits a genuine new R2 control generation.
        self.fx.update(armed=[r2.INDEX])
        winner = ms.pack(base, self.fx.lane().admit(base, state, NEXT))
        def move(_):
            self.t.s.save(head, winner)
            return True
        with patch.object(self.reader, 'fresh', side_effect=move) as guard:
            with self.assertRaises(ValueError):
                self.fx.step(NEXT)
        self.assertEqual(guard.call_count, 1)
        self.assertEqual(self.t.s.current()[1], winner)
        self.assertEqual(self.fx.ms()[cp.KEY], state[cp.KEY])
        self.assertIsNone(self.t.svc.storage.cas_guard)

    def test_resealed_corruption_and_journal_loss_rejected(self):
        self.install()
        state = self.fx.ms()
        dropped = deepcopy(state)
        del dropped[cp.KEY]
        with self.assertRaises(ValueError):
            ms.preserve_state(state, dropped)
        files = self.t.s.current()[1]
        codec = RecoveryCodec()
        q = codec.unseal(files[STATE])
        q[ms.KEY]['state'][cp.KEY]['observed_at'] = 'bad'
        with self.assertRaises(ValueError):
            rt.read_runtime({STATE: codec.seal(q), SNAPSHOT: files[SNAPSHOT]})

    def test_pending_publication_recovers_before_scan(self):
        self.install()
        self.t.f.x.add_first()
        self.reader.data = changed()
        with patch.object(self.t.svc.output, 'save', side_effect=OSError('output unavailable')):
            with self.assertRaises(OSError):
                self.fx.step(AFTER)
        with self.assertRaises(ValueError):
            cp.review_projection(self.t.s.current()[1])
        n = self.reader.calls
        self.assertEqual(self.fx.step(AFTER)[1], 'RECOVERED_ONLY')
        self.assertEqual(self.reader.calls, n)
        self.assertEqual(self.fx.ms()[cp.KEY]['observation'], changed())
        self.assertEqual(self.t.val()['COMMITS'], 1372)
