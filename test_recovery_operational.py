"""Exercise the hosted acquisition and writer code with an offline REST peer."""
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from fixture import A, B, OLD, Mock, commit, pr
from memory import Blocked
from recovery_git import GitFiles, sealed
from recovery_intake import context, publish_successor, shadow_cycle
from recovery_operational import (ALLOWED, DES_REGISTRY_CANDIDATE, FC08_PIN, HISTORY, PAGES_WORKFLOWS, SNAPSHOT,
                                  STATE_PATH, authority, read_state)
from snapshot_output import git
from snapshot_provider import encode, sha
from transport import Rest, Wire

AT = '2026-12-10T00:00:00Z'
LATER = '2026-12-10T01:00:00Z'


class Sources:
    def __init__(self):
        self.items = {}
        for rid, (locator, _) in DES_REGISTRY_CANDIDATE.items():
            repo = Mock()
            repo.repo.update(id=int(rid), full_name=locator, private=False)
            if rid in PAGES_WORKFLOWS:
                for row in repo.runs:
                    row['workflow_id'] = PAGES_WORKFLOWS[rid]
            self.items[locator] = repo
        self.des = self.items['BeerBelgio/Digital-EcoSystem']
        self.des.prs = [pr(91, OLD, merged_at=OLD, merge_commit_sha=B, closed_at=OLD,
                           state='closed', base={'ref':'main','sha':A})]

    def exchange(self, target, headers):
        u = urlsplit(target)
        repo = '/'.join(u.path.split('/')[2:4])
        args = {k: int(v[0]) if k in ('page','per_page') else v[0] for k, v in parse_qs(u.query).items()}
        original = u.path.replace('/repos/'+repo, '/repos/demo/project', 1)
        route = original
        if '/actions/workflows/' in route:
            route = '/repos/demo/project/actions/runs'
        response = self.items[repo].get(route, args)
        return Wire(response.status, {'Content-Type':'application/json',
                                      'Link':response.link.replace(route, u.path)},
                    encode(response.body))

    def rest(self):
        return Rest(list(self.items), budget=180, api_version='2022-11-28', exchange=self.exchange)


def approved(seed):
    """Decisions are fixture inputs, specified independently from the collector."""
    public = json.loads(seed)
    scope = {name: dict(proof='5'*64, covered=[], represented=[]) for name in HISTORY}
    for rid in ALLOWED:
        scope['RELEASES']['represented'].append(sha(encode([rid, 'release', 'v1'])))
        if 'run' in ALLOWED[rid]:
            scope['BUILDS']['represented'].append(sha(encode([rid, 'run', A])))
    scope['MERGES']['represented'] = [sha(encode(['1478953693','pr','91']))]
    for b in scope.values():
        b['represented'].sort()
    local = dict(source='demo-project', kind='revision', native='fixture-revision', artifact='8'*64, dedup=None)
    row = dict(source=local['source'], kind=local['kind'], native=local['native'], proof=local['artifact'],
               group=sha(encode(['demo-project','revision','fixture-revision'])), status='candidate')
    fact_pin = sha(encode(row))
    scope['REVISIONS']['covered'] = [fact_pin]
    doc = dict(schema='DES-RECOVERY/1', seed=FC08_PIN, des_head='a'*40,
               frontier=dict.fromkeys(ALLOWED, B), bounds=scope, local=[local],
               decisions=[dict(fact=fact_pin, disposition='ELIGIBLE', proof='9'*64)])
    raw = encode(doc)
    return authority(raw, sha(raw)), sha(raw), (public['projects'], ['fixture-task'])


def bare(root, name):
    out = root/name
    out.mkdir()
    git(out, 'init', '--bare', '--template=')
    return out


class Hosted(unittest.TestCase):
    def setUp(self):
        import os
        pin = os.environ.get('RECOVERY_SEED_FILE')
        if pin is None:
            self.skipTest('explicitly pinned public seed required')
        self.seed = Path(pin).read_bytes()
        self.a, self.pin, self.catalog = approved(self.seed)

    def test_public_state_resumes_safe_cumulative_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            address = str(bare(root, 'storage'))
            work = bare(root, 'work')
            store = GitFiles(work, address, git, 'refs/heads/test', (STATE_PATH, SNAPSHOT))
            fixture = Sources()
            head, raw, state = shadow_cycle(store, self.seed, self.a, self.pin, fixture.rest(), None, self.catalog, AT)
            doc = json.loads(raw)
            self.assertEqual(len(doc['metrics']), 8)
            self.assertEqual(doc['metrics']['REVISIONS']['value'], HISTORY['REVISIONS'] + 1)
            self.assertEqual(doc['metrics']['MERGES']['delta'], 0)
            for secret in (b'"author"', b'"message"', b'PR 91', b'demo","type', b'published_at'):
                self.assertNotIn(secret, store.read(head)[STATE_PATH])

            # Restore on a second empty workspace. Observe the later commit
            # while leaving it uncredited until independently reviewed.
            fresh = bare(root, 'fresh')
            resumed = GitFiles(fresh, address, git, 'refs/heads/test', (STATE_PATH, SNAPSHOT))
            fixture.des.advance()
            fixture.des.prs = [pr(91, OLD, merged_at=OLD, merge_commit_sha=B, closed_at=OLD,
                                  state='closed', base={'ref':'main','sha':A})]
            from fixture import C
            n = dict(source='1478953693', kind='commit', native=C)
            next_head, next_raw, next_state = shadow_cycle(resumed, self.seed, self.a, self.pin, fixture.rest(), n,
                                                          self.catalog, LATER)
            self.assertNotEqual(next_head, head)
            self.assertEqual(next_raw, raw)
            self.assertEqual(next_state['scopes']['1478953693']['commit']['head'], C)
            self.assertEqual(shadow_cycle(resumed, self.seed, self.a, self.pin, fixture.rest(), n,
                                          self.catalog, LATER)[0], next_head)
            self.assertEqual(resumed.current()[0], next_head)
            corrupt = resumed.read(next_head)
            state = read_state(corrupt)
            state['local'][0]['title'] = 'unlisted value'
            corrupt[STATE_PATH] = sealed(state)
            with self.assertRaises(Blocked):
                read_state(corrupt)

    def test_hosted_owner_reconciliation_and_strict_app_notices(self):
        env = dict(RECOVERY_MODE='shadow', GITHUB_REPOSITORY_ID='1471968926', GITHUB_REPOSITORY='BeerBelgio/DataBrag',
                   GITHUB_REF='refs/heads/main', GITHUB_WORKFLOW_REF='BeerBelgio/DataBrag/.github/workflows/recovery-intake.yml@refs/heads/main',
                   GITHUB_SHA=A, GITHUB_WORKFLOW_SHA=A, RECOVERY_DB_HEAD=A, GITHUB_EVENT_NAME='workflow_dispatch',
                   GITHUB_RUN_ATTEMPT='1', RECOVERY_INTAKE_SENDER_ID='511')
        owner = {'id': 310602177}
        app = {'id': 511}
        empty = dict(source='', kind='', native='')
        full = dict(source='1478953693', kind='commit', native=A)
        incomplete = dict(source=full['source'], kind=full['kind'])
        for inputs in ({}, empty):
            self.assertIsNone(context(dict(sender=owner, inputs=inputs), env))
            with self.assertRaisesRegex(Blocked, 'owner reconciliation required'):
                context(dict(sender=app, inputs=inputs), env)
        self.assertEqual(context(dict(sender=app, inputs=full), env), full)
        for sender in (owner, app):
            for inputs in (incomplete, {'source': ''}, dict(full, native=''), dict(full, native=None),
                           dict(empty, unexpected='fixture'), dict(full, unexpected='fixture'), None):
                with self.subTest(sender=sender, inputs=inputs):
                    with self.assertRaisesRegex(Blocked, 'notice fields'):
                        context(dict(sender=sender, inputs=inputs), env)
        with self.assertRaisesRegex(Blocked, 'untrusted notice'):
            context(dict(sender=owner, inputs=full), dict(env, RECOVERY_INTAKE_SENDER_ID=str(owner['id'])))
        with self.assertRaisesRegex(Blocked, 'outside trusted main'):
            context(dict(sender=owner, inputs={}), dict(env, RECOVERY_MODE='stopped'))

    def test_standing_authority_cannot_come_from_event(self):
        env = dict(RECOVERY_MODE='shadow', GITHUB_REPOSITORY_ID='1471968926', GITHUB_REPOSITORY='BeerBelgio/DataBrag',
                   GITHUB_REF='refs/heads/main', GITHUB_WORKFLOW_REF='BeerBelgio/DataBrag/.github/workflows/recovery-intake.yml@refs/heads/main',
                   GITHUB_SHA=A, GITHUB_WORKFLOW_SHA=A, RECOVERY_DB_HEAD=A, GITHUB_EVENT_NAME='workflow_dispatch',
                   GITHUB_RUN_ATTEMPT='1', RECOVERY_INTAKE_SENDER_ID='511')
        event = dict(sender={'id':511}, inputs=dict(source='1478953693', kind='commit', native=A))
        self.assertEqual(context(event, env), event['inputs'])
        with self.assertRaises(Blocked):
            context(dict(event, sender={'id':512}), env)
        with self.assertRaises(Blocked):
            context(event, dict(env, RECOVERY_MODE='live'))


class RepositoryMetadata(unittest.TestCase):
    def test_metadata_credential_is_not_a_git_credential(self):
        from unittest.mock import patch
        from recovery_git import github_workspace
        with patch('recovery_git.verify_repository') as verify, patch('recovery_git.subprocess.run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b''
            with github_workspace('BeerBelgio/DiGEST', metadata_token='fixture-reader') as (_, _, _git):
                pass
            verify.assert_called_once_with('BeerBelgio/DiGEST', 'fixture-reader')
            self.assertNotIn('GIT_CONFIG_COUNT', run.call_args.kwargs['env'])
            self.assertNotIn('fixture-reader', str(run.call_args.kwargs['env']))

    def test_writer_credential_remains_scoped_to_git_destination(self):
        from unittest.mock import patch
        from recovery_git import github_workspace
        with patch('recovery_git.verify_repository') as verify, patch('recovery_git.subprocess.run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b''
            with github_workspace('BeerBelgio/DataBrag', 'fixture-writer', metadata_token='fixture-reader'):
                pass
            verify.assert_called_once_with('BeerBelgio/DataBrag', 'fixture-reader')
            env = run.call_args.kwargs['env']
            self.assertEqual(env['GIT_CONFIG_KEY_0'], 'http.https://github.com/BeerBelgio/DataBrag.git.extraHeader')
            self.assertNotIn('fixture-reader', str(env))

    def test_authenticated_metadata_is_exact_and_failure_is_closed(self):
        from unittest.mock import patch
        import json
        from recovery_git import verify_repository
        with patch('recovery_git.http.client.HTTPSConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(dict(id=1472046653, private=False,
                default_branch='main', full_name='BeerBelgio/DiGEST')).encode()
            verify_repository('BeerBelgio/DiGEST', 'fixture-reader')
            headers = conn.return_value.request.call_args.kwargs['headers']
            self.assertEqual(headers['Authorization'], 'Bearer fixture-reader')
            for invalid in (dict(id=0), dict(private=True), dict(default_branch='other'),
                            dict(full_name='Other/DiGEST')):
                doc = dict(id=1472046653, private=False, default_branch='main', full_name='BeerBelgio/DiGEST')
                doc.update(invalid)
                response.read.return_value = json.dumps(doc).encode()
                with self.assertRaisesRegex(Blocked, 'identity drift'):
                    verify_repository('BeerBelgio/DiGEST', 'fixture-reader')
            response.status = 403
            with self.assertRaisesRegex(Blocked, 'HTTP 403'):
                verify_repository('BeerBelgio/DiGEST', 'fixture-reader')
            response.status = 404
            with self.assertRaisesRegex(Blocked, 'HTTP 404'):
                verify_repository('BeerBelgio/DiGEST', 'fixture-reader')
