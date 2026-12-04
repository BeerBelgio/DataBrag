"""Offline checks for the exact trusted-main recipe. No GitHub token or network."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from fc08_writer_trial import WORKFLOW, REF, PINS, RefRejected, decision, main, exercise, fixtures
from snapshot_output import git
from memory import Blocked
from snapshot_provider import sha


class WriterRecipe(unittest.TestCase):
    def test_owner_binding(self):
        env={'GITHUB_REPOSITORY':'BeerBelgio/DataBrag','GITHUB_EVENT_NAME':'workflow_dispatch',
             'GITHUB_REF':'refs/heads/main','GITHUB_RUN_ATTEMPT':'1','GITHUB_WORKFLOW_REF':WORKFLOW,
             'GITHUB_SHA':'a'*40,'GITHUB_WORKFLOW_SHA':'a'*40,'GITHUB_RUN_ID':'12'}
        pin=sha(decision(env))
        self.assertNotEqual(pin,sha(decision(dict(env,GITHUB_RUN_ID='13'))))
        with patch.dict('os.environ',dict(env,FC08_OWNER_GO_SHA256='0'*64),clear=True),self.assertRaises(Blocked):
            main('execute')
        with self.assertRaises(Blocked):decision(dict(env,GITHUB_REF='refs/heads/untrusted'))

    def test_complete_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);remote=root/'sink.git'
            git(root,'init','--bare',str(remote))
            @contextmanager
            def opened(before_push=None):
                with tempfile.TemporaryDirectory(dir=root) as d:
                    cwd=Path(d);git(cwd,'init','--bare')
                    def run(work,*args,data=None):
                        if args[0]=='push' and before_push:
                            before_push()
                            try:return git(work,*args,data=data)
                            except Blocked as e:raise RefRejected('local sibling rejected') from e
                        return git(work,*args,data=data)
                    yield cwd,run
            result=exercise(opened,str(remote),fixtures())
            self.assertEqual(git(remote,'rev-parse',REF).decode().strip(),result['test_tip'])
            self.assertEqual(result['readback_sha256'],PINS[result['winner']])
