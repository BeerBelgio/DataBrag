"""Fictional inputs and isolated Git only. Never invoke a real GitHub remote."""
import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import fc08_publish as pub
import fc08_github_writer as gh
from fc08_admission import admission
from memory import Blocked
from snapshot_output import git
from snapshot_provider import sha
from test_fc08_binding import BindingTest as FixtureBinding


class FirstPublication(unittest.TestCase):
    def setUp(self):
        case = FixtureBinding()
        case.setUp()
        self.raw = admission(case.raw, case.pin, case.f, case.c)
        self.stack = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.stack)
        self.remote = self.root / 'sink.git'
        git(self.root, 'init', '--bare', str(self.remote))
        tree = git(self.remote, 'mktree', data=b'').decode().strip()
        head = git(self.remote, 'commit-tree', tree, data=b'fictional\n').decode().strip()
        git(self.remote, 'update-ref', 'refs/heads/main', head)
        git(self.remote, 'update-ref', pub.SYNTHETIC_REF, head)
        self.enterContext(patch.multiple(pub, CANDIDATE_PIN=sha(self.raw),
                                       CANDIDATE_SIZE=len(self.raw), SYNTHETIC_TIP=head))
        self.env = dict(GITHUB_REPOSITORY='BeerBelgio/DataBrag',
                        GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REF='refs/heads/main',
                        GITHUB_RUN_ATTEMPT='1', GITHUB_WORKFLOW_REF=pub.WORKFLOW,
                        GITHUB_SHA=head, GITHUB_WORKFLOW_SHA=head, GITHUB_RUN_ID='12',
                        GITHUB_ACTOR='BeerBelgio', GITHUB_TRIGGERING_ACTOR='BeerBelgio')
        self.env['FC08_PUBLICATION_GO_SHA256'] = sha(pub.decision(self.env))
        self.env['FC08_PUBLICATION_PAYLOAD_B64'] = base64.b64encode(self.raw).decode()
        self.pushes = []
        self.native = subprocess.run

    def wire(self, cmd, **kw):
        if gh.URL in cmd:
            if 'push' in cmd:
                self.assertEqual(cmd[-2], gh.URL)
                self.assertTrue(cmd[-1].endswith(':'+pub.REF))
                self.assertNotIn('--force', cmd)
                self.pushes.append(cmd)
            cmd = [str(self.remote) if x == gh.URL else x for x in cmd]
        else:
            self.assertNotIn('https://', ' '.join(cmd))
        env = dict(kw['env'], GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_COUNT='0')
        env.pop('GIT_CONFIG_KEY_0', None)
        env.pop('GIT_CONFIG_VALUE_0', None)
        kw['env'] = env
        return self.native(cmd, **kw)

    def perform(self, env=None, token=None):
        env = self.env if env is None else env
        with patch.dict(os.environ, env, clear=True), patch.object(subprocess, 'run', side_effect=self.wire):
            return pub.execute(env, token or (lambda: 'fictional.token'))

    def test_seed_and_independent_postcheck(self):
        self.assertEqual(self.perform(), 'UPDATED')
        with patch.object(subprocess, 'run', side_effect=self.wire):
            receipt = pub.inspect(self.env['GITHUB_SHA'], published=True)
        self.assertEqual(receipt['sha256'], sha(self.raw))
        self.assertEqual(receipt['parent_count'], 0)
        self.assertEqual(git(self.remote, 'show', receipt['commit']+':snapshots/current.json'), self.raw)
        self.assertEqual(git(self.remote, 'show', '-s', '--format=%an', receipt['commit']).decode().strip(),
                         'FC08 publication')
        self.assertEqual(len(self.pushes), 1)
        self.assertEqual(set(git(self.remote, 'for-each-ref', '--format=%(refname)').decode().splitlines()),
                         {'refs/heads/main', pub.SYNTHETIC_REF, pub.REF})
        with self.assertRaises(Blocked):
            self.perform(token=lambda: self.fail('credential accessed on existing ref'))
        self.assertEqual(len(self.pushes), 1)

    def test_wrong_owner_pin(self):
        with self.assertRaises(Blocked):
            self.perform(dict(self.env, FC08_PUBLICATION_GO_SHA256='0'*64),
                         token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])

    def test_untrusted_runtime(self):
        for key, value in [('GITHUB_REF','refs/heads/other'), ('GITHUB_RUN_ATTEMPT','2'),
                           ('GITHUB_RUN_ID','13'), ('GITHUB_WORKFLOW_SHA','a'*40),
                           ('GITHUB_EVENT_NAME','pull_request'), ('GITHUB_REPOSITORY','other/repo'),
                           ('GITHUB_WORKFLOW_REF','other'), ('GITHUB_ACTOR','other'),
                           ('GITHUB_TRIGGERING_ACTOR','other')]:
            with self.subTest(key=key), self.assertRaises(Blocked):
                self.perform(dict(self.env, **{key:value}), token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])

    def test_bad_payload(self):
        for bad in ('', '!'*len(self.env['FC08_PUBLICATION_PAYLOAD_B64']),
                    base64.b64encode(b'x'*len(self.raw)).decode(),
                    self.env['FC08_PUBLICATION_PAYLOAD_B64']+'\n'):
            with self.subTest(length=len(bad)), self.assertRaises((Blocked, ValueError)):
                self.perform(dict(self.env, FC08_PUBLICATION_PAYLOAD_B64=bad),
                             token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])

    def test_divergent_main(self):
        tree = git(self.remote, 'mktree', data=b'').decode().strip()
        other = git(self.remote, 'commit-tree', tree, data=b'divergent\n').decode().strip()
        git(self.remote, 'update-ref', 'refs/heads/main', other)
        with self.assertRaises(Blocked):
            self.perform(token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])

    def test_divergent_output(self):
        git(self.remote, 'update-ref', pub.REF, self.env['GITHUB_SHA'])
        with self.assertRaises(Blocked):
            self.perform(token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])
        self.assertEqual(git(self.remote, 'rev-parse', pub.REF).decode().strip(), self.env['GITHUB_SHA'])

    def test_plan_without_payload_or_pin(self):
        env = {k:v for k,v in self.env.items() if not k.startswith('FC08_')}
        self.assertEqual(sha(pub.decision(env)), self.env['FC08_PUBLICATION_GO_SHA256'])
        with patch.object(subprocess, 'run', side_effect=self.wire):
            self.assertIsNone(pub.inspect(env['GITHUB_SHA']))
        self.assertEqual(self.pushes, [])

    def test_valid_digest_invalid_decoder(self):
        raw = b'{}'
        with patch.multiple(pub, CANDIDATE_SIZE=len(raw), CANDIDATE_PIN=sha(raw)):
            env = dict(self.env, FC08_PUBLICATION_PAYLOAD_B64=base64.b64encode(raw).decode())
            env['FC08_PUBLICATION_GO_SHA256'] = sha(pub.decision(env))
            with self.assertRaises((Blocked, ValueError, KeyError)):
                self.perform(env, token=lambda: self.fail('credential access'))
        self.assertEqual(self.pushes, [])


if __name__ == '__main__':
    unittest.main()
