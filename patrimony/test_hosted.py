import json
import unittest
from pathlib import Path

from patrimony import hosted as h
from patrimony.checkpoint import prepare
from patrimony.projection import encode, read, sha
from patrimony.qualification import exercise


def fixture():
    return json.loads(Path(__file__).with_name('r3-aggregate.json').read_bytes())


def setup():
    env = dict(GITHUB_REPOSITORY_ID='1471968926', GITHUB_REPOSITORY='BeerBelgio/DataBrag',
               GITHUB_REF=h.REF, GITHUB_EVENT_NAME='push', GITHUB_RUN_ATTEMPT='1',
               GITHUB_WORKFLOW_REF=h.WORKFLOW, GITHUB_SHA='a'*40, GITHUB_WORKFLOW_SHA='a'*40,
               GITHUB_RUN_ID='123', GITHUB_JOB='qualification')
    raw, pin = h.issue(fixture(), env, 1000)
    return dict(env, GITHUB_JOB='integration', PATRIMONY_RECEIPT=raw, PATRIMONY_PIN=pin)


class Transfer(unittest.TestCase):
    def test_isolated_cas_and_public_review(self):
        raw = exercise(h.HostedReader(setup(), lambda: 1010))
        self.assertEqual(read(raw, sha(raw))['observation'], fixture())

    def test_wrong_run_attempt_ref_or_credential(self):
        for key, value in [('GITHUB_RUN_ID','124'), ('GITHUB_REF','refs/heads/main'),
                           ('GITHUB_JOB','qualification'), ('GITHUB_RUN_ATTEMPT','2'),
                           ('GITHUB_SHA','b'*40), ('GITHUB_EVENT_NAME','pull_request'),
                           ('GITHUB_WORKFLOW_REF','other'), ('GITHUB_REPOSITORY_ID','1'),
                           ('GH_TOKEN','dummy'), ('PATRIMONY_PIN','0'*64)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.HostedReader(dict(setup(), **{key: value}), lambda: 1010).acquire()

    def test_future_or_expired_and_drift_before_push(self):
        for at in (999, 1001+h.MAX_AGE):
            with self.assertRaises(ValueError):
                h.HostedReader(setup(), lambda: at).acquire()
        clock = iter((1010, 1001+h.MAX_AGE))
        pending = prepare({}, h.HostedReader(setup(), lambda: next(clock)), '2026-12-18T10:00:00Z')
        self.assertEqual(pending.status, 'STORED')
        self.assertFalse(pending.before_push())
        self.assertIsNone(pending.record)
        self.assertEqual(pending.status, 'HOLD_DRIFT')

    def test_unexpected_data_rejected_on_both_sides(self):
        env = setup()
        for extra in ({'rows': []}, {'head_vector': {}}, {'coverage': 8}, {'replay':'FAIL'}):
            data = dict(fixture(), **extra)
            with self.assertRaises(ValueError):
                h.issue(data, dict(env, GITHUB_JOB='qualification'), 1000)
            raw = encode(dict(json.loads(env['PATRIMONY_RECEIPT']), observation=data))
            with self.assertRaises(ValueError):
                h.HostedReader(dict(env, PATRIMONY_RECEIPT=raw.decode().strip(),
                                    PATRIMONY_PIN=sha(raw)), lambda: 1010).acquire()

    def test_exact_provider_cli_to_job_output(self):
        import os
        import tempfile
        from unittest.mock import patch
        from patrimony import patrimony_provider as provider
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/'cli', Path(tmp)/'out'
            env = dict(setup(), GITHUB_JOB='qualification', GITHUB_OUTPUT=str(dst))
            prefix = b'PATRIMONY_SHADOW_PASS_NO_AUTHORITY\nPATRIMONY_PUBLIC_AGGREGATE '
            src.write_bytes(prefix + provider.canonical(fixture()))
            with patch.dict(os.environ, env, clear=True), patch.object(h.sys, 'argv', ['hosted', str(src)]):
                h.main()
                result = dict(line.split('=', 1) for line in dst.read_text().splitlines())
                receiver = dict(setup(), PATRIMONY_RECEIPT=result['receipt'], PATRIMONY_PIN=result['pin'])
                self.assertEqual(h.HostedReader(receiver).acquire(), fixture())
                for invalid in (b'', b'HOLD', src.read_bytes()+b'extra\n',
                                prefix+provider.canonical(dict(fixture(), rows=[]))):
                    src.write_bytes(invalid)
                    with self.assertRaises(ValueError):
                        h.main()
                self.assertEqual(len(dst.read_text().splitlines()), 2)
