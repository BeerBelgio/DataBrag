"""Hosted adapter regression: synthetic native metadata and inert transports only."""
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import mc01_prod_runtime as rt


class HostedInitialization(unittest.TestCase):
    def test_real_hosted_ports_and_guards(self):
        head = 'a' * 40
        token = 'SYNTHETIC_NO_NETWORK'
        e = dict(RECOVERY_MODE='live', RECOVERY_ALLOW_LIVE='yes',
                 GITHUB_REPOSITORY_ID=rt.PROVIDER_ID, GITHUB_REPOSITORY=rt.REPO,
                 GITHUB_REF='refs/heads/main',
                 GITHUB_WORKFLOW_REF=rt.REPO+'/'+rt.WF+'@refs/heads/main',
                 GITHUB_SHA=head, GITHUB_WORKFLOW_SHA=head, RECOVERY_DB_HEAD=head,
                 GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_RUN_ATTEMPT='1',
                 GITHUB_JOB='intake', RECOVERY_RUNTIME_ENVIRONMENT=rt.ENVIRONMENT,
                 GITHUB_ACTOR_ID=str(rt.OWNER), GITHUB_RUN_ID='123456789',
                 RECOVERY_RUNTIME_WORKFLOW_SHA256=rt.sha(Path(rt.WF).read_bytes()),
                 GH_TOKEN=token)
        event = dict(sender=dict(id=rt.OWNER), repository=dict(id=int(rt.PROVIDER_ID)), inputs={})
        run = dict(id=123456789, workflow_id=rt.WF_ID, path=rt.WF, head_sha=head,
                   head_branch='main', event='workflow_dispatch', status='in_progress',
                   run_attempt=1, repository=dict(id=int(rt.PROVIDER_ID)),
                   head_repository=dict(id=int(rt.PROVIDER_ID)), actor=dict(id=rt.OWNER),
                   triggering_actor=dict(id=rt.OWNER))
        main = {'sha': head}
        calls = []
        def get(path, credential):
            self.assertEqual(credential, token)
            if path == '/repos/'+rt.REPO+'/actions/runs/123456789':
                return run
            self.assertEqual(path, '/repos/'+rt.REPO+'/git/ref/heads/main')
            return {'object': main}
        def checkout(args, **kw):
            if args == ['/usr/bin/git', 'rev-parse', 'HEAD']:
                return head+'\n'
            self.assertEqual(args, ['/usr/bin/git', 'diff', '--name-only', 'HEAD'])
            return b''
        def git(cwd, *args, data=None):
            calls.append(args)
            return b'simulated transport'
        @contextmanager
        def workspace(repo, credential):
            self.assertEqual((repo, credential), (rt.REPO, token))
            yield Path('/synthetic-workspace'), rt.URL, git
        with patch.object(rt, 'verify_repository') as verify, \
             patch.object(rt, 'get_json', side_effect=get), \
             patch.object(rt.subprocess, 'check_output', side_effect=checkout), \
             patch.object(rt, 'github_workspace', workspace):
            with rt.hosted(event, e) as svc:
                verify.assert_called_once_with(rt.REPO, token)
                self.assertEqual(svc.run(), run)
                self.assertEqual(svc.workflow_bytes(), Path(rt.WF).read_bytes())
                for port, ref, paths in ((svc.storage, rt.STORAGE, {rt.STATE, rt.SNAPSHOT}),
                                         (svc.output, rt.OUTPUT, {rt.SNAPSHOT})):
                    self.assertIs(type(port), rt.Port)
                    self.assertIs(type(port.base), rt.GitFiles)
                    self.assertEqual((port.ref, port.base.address, port.base.paths),
                                     (ref, rt.URL, frozenset(paths)))
                    port.guard()
                    self.assertEqual(port.g('push', '--porcelain', rt.URL, head+':'+ref),
                                     b'simulated transport')
                    for args in (('push', '--porcelain', rt.URL, head+':refs/heads/main'),
                                 ('push', '--porcelain', 'https://example.invalid/repo', head+':'+ref),
                                 ('push', '--force', rt.URL, head+':'+ref),
                                 ('push', '--porcelain', rt.URL, '+'+head+':'+ref)):
                        with self.assertRaisesRegex(ValueError, 'remote push allowlist'):
                            port.g(*args)
                self.assertEqual(len(calls), 2)
                svc.guard()
                main['sha'] = 'b'*40
                for guard in (svc.guard, svc.storage.guard, svc.output.guard):
                    with self.assertRaisesRegex(ValueError, 'runtime main drift'):
                        guard()
            with self.assertRaisesRegex(ValueError, 'runtime main drift'):
                with rt.hosted(event, e):
                    self.fail('unexpected adapter construction after main drift')


if __name__ == '__main__':
    unittest.main()
