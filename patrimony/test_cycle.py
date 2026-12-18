"""Garden dispatch, synthetic actor and R3 acquisition, no remote access."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from patrimony import cycle as c
from patrimony.checkpoint import prepare
from patrimony.projection import POLICY, PROVIDER, sha, read
from patrimony.qualification import exercise


class GardenCycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'dispatch.json'
        path.write_text(json.dumps(dict(repository=dict(id=1471968926),
                                        inputs={}, sender=dict(id=310602177))))
        self.event = path
        self.env = dict(GITHUB_REPOSITORY_ID='1471968926', GITHUB_REPOSITORY='BeerBelgio/DataBrag',
                        GITHUB_REF='refs/heads/main', GITHUB_EVENT_NAME='workflow_dispatch',
                        GITHUB_WORKFLOW_REF=c.WORKFLOW, GITHUB_RUN_ATTEMPT='1',
                        GITHUB_SHA='a'*40, GITHUB_WORKFLOW_SHA='a'*40,
                        RECOVERY_DB_HEAD='a'*40, PATRIMONY_DB_HEAD='a'*40,
                        RECOVERY_MODE='live', RECOVERY_ALLOW_LIVE='yes',
                        GITHUB_RUN_ID='123', GITHUB_JOB='patrimony', GITHUB_ACTOR_ID='310602177',
                        GITHUB_EVENT_PATH=str(path), GH_TOKEN='synthetic-reader')
        self.data = json.loads(Path(__file__).with_name('r3-aggregate.json').read_bytes())

        self.data.update(policy_sha256=POLICY, provider_sha256=PROVIDER, evidence_sha256='e'*64)

    def test_old_checkpoint_readable_but_not_new_input(self):
        from patrimony.checkpoint import select, validate
        old = json.loads(Path(__file__).with_name('r3-aggregate.json').read_bytes())
        prior = validate(select(None, old, '2026-12-18T10:00:00Z'))
        new = select(prior, self.data, '2026-12-18T10:01:00Z')
        with self.assertRaises(ValueError):
            select(new, old, '2026-12-18T10:02:00Z')
        env = self.handoff()
        for bad in (old, dict(old, provider_sha256=PROVIDER), dict(old, policy_sha256=POLICY)):
            raw = c.encode(dict(json.loads(env['PATRIMONY_RECEIPT']), observation=bad))
            with self.assertRaises(ValueError):
                c.reader(dict(env, PATRIMONY_RECEIPT=raw.decode().strip(), PATRIMONY_PIN=sha(raw))).acquire()

    def handoff(self):
        with patch.object(c, 'acquire_aggregate', return_value=self.data) as scan:
            blob = c.collect(self.env, None)
        scan.assert_called_once()
        return dict(self.env, GITHUB_JOB='intake', GH_TOKEN='synthetic-writer',
                    PATRIMONY_RESULT='success', PATRIMONY_RECEIPT=blob.decode().strip(),
                    PATRIMONY_PIN=sha(blob))

    def test_owner_cycle_one_scan_and_exact_replay(self):
        reader = c.reader(self.handoff())
        self.assertNotIn('GH_TOKEN', reader.env)
        raw = exercise(reader)
        self.assertEqual(read(raw, sha(raw))['observation'], self.data)

    def test_relay_dispatch_no_caller_supplied_data(self):
        event = json.loads(self.event.read_bytes())
        event['sender']['id'] = 367076888
        event['inputs'] = dict(source='1478953693', kind='commit', native='f'*40)
        self.event.write_text(json.dumps(event))
        self.env.update(GITHUB_ACTOR_ID='367076888', RECOVERY_INTAKE_SENDER_ID='367076888')
        self.assertEqual(c.reader(self.handoff()).acquire(), self.data)
        event['inputs']['receipt'] = 'injected'
        self.event.write_text(json.dumps(event))
        with patch.object(c, 'acquire_aggregate') as scan, self.assertRaises(ValueError):
            c.collect(self.env, None)
        scan.assert_not_called()

    def test_disabled_failed_or_stale_never_injects_values(self):
        env = self.handoff()
        self.assertIsNone(c.reader(dict(env, PATRIMONY_DB_HEAD='')))
        for key, v in [('GITHUB_RUN_ID','124'), ('PATRIMONY_DB_HEAD','b'*40),
                       ('PATRIMONY_PIN','0'*64), ('GITHUB_JOB','other'),
                       ('PATRIMONY_RESULT','failure'), ('PATRIMONY_RESULT','skipped'),
                       ('GITHUB_RUN_ATTEMPT','2'), ('RECOVERY_ALLOW_LIVE','no')]:
            held = prepare({}, c.reader(dict(env, **{key:v})), '2026-12-18T10:00:00Z')
            self.assertIsNone(held.record)
            self.assertEqual(held.status, 'HOLD_ACQUISITION')
        with self.assertRaises(ValueError):
            c.CycleReader(env, lambda: time.time()+c.MAX_AGE+2).acquire()

    def test_no_reader_credential_in_writer_or_second_trigger(self):
        wf = Path('.github/workflows/recovery-intake.yml').read_text()
        source, writer = wf.split('\n  intake:\n')
        self.assertNotIn('schedule:', source)
        self.assertIn('permissions:\n      contents: read', source)
        self.assertEqual(source.count('secrets.'), 1)
        self.assertIn('secrets.PATRIMONY_SOURCE_READ_TOKEN', source)
        self.assertNotIn('PATRIMONY_SOURCE_READ_TOKEN', writer)
        self.assertIn('needs: patrimony', writer)
        self.assertIn('!cancelled() &&', writer)
        self.assertEqual(writer.count('/workflows/recovery-render.yml/dispatches'), 1)
