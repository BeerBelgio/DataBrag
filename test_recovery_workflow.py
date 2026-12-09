"""Offline cross-checks for release, AG03/AG04, Pages and collaboration evidence."""
from copy import deepcopy
import json
import unittest

from adapters import Response
from fixture import A, B, BASE, commit, pr, release, run
from memory import Blocked
from recovery_intake import shadow_cycle
from recovery_operational import HISTORY, PAGES_WORKFLOWS, store_provenance
from recovery_workflow import (DES, DOCUMENT_CI, OWNER, POLICY, PROBE, PROBE_SCRIPT, VERIFIER,
                               SOURCE_CALLER, SOURCE_CODE,
                               GitHubProofs, collaboration, merge_qualification, provenance_record,
                               qualitative_projects, registry, release_publication)
from snapshot_provider import encode, sha
from test_recovery_standing import AT, AT2, INDEX, C, D, LATER, StandingOperational, notice

MERGED = '2026-12-10T01:03:00Z'
START = '2026-12-10T01:00:00Z'
END = '2026-12-10T01:02:00Z'
ACTIVATED = dict(commit=A, at='2026-12-01T11:04:15Z')
SOURCES = {INDEX: {'project': 'index-html'}, DES: {'project': 'digital-ecosystem'}}
ACCOUNT = {'id': OWNER}
PAGE_WORKFLOW = PAGES_WORKFLOWS[INDEX]


def merge_inputs():
    actual = pr(12, MERGED, merged_at=MERGED, merged=True, state='closed',
                merge_commit_sha=D, user=ACCOUNT, merged_by=ACCOUNT,
                base={'ref': 'main', 'repo': {'id': int(DES)}},
                head={'sha': C, 'repo': {'id': int(DES)}})
    git_commit = commit(D, (B, C))
    git_commit['committer'] = {'login': 'web-flow'}
    git_commit['commit']['verification'] = {'verified': True, 'reason': 'valid'}
    declaration = dict(repository_id=int(DES), pull_request=12, executor_role='OWNER_DELEGATED',
                       executors=['Codex', 'Echo'], collaboration='INTERNAL')
    blobs = dict(policy=(B, POLICY, b'policy'), workflow=(B, PROBE, b'workflow'),
                 probe=(B, PROBE_SCRIPT, b'probe'), verifier=(B, VERIFIER, b'verifier'),
                 manifest=(C, 'SYSTEM/ATTRIBUTION/mandates/pr-12.json', encode(declaration)))
    receipt = dict(scope='AG03_PREMERGE_EVIDENCE_V1', status='PASS', policy='DES_ATTRIBUTION_1_0',
                   event='pull_request_target', repository_id=int(DES), pull_request=12, base=B,
                   head=C, workflow_sha=B, schema='DES_ATTRIBUTION_V1', actor_id=OWNER,
                   run_id=21, run_attempt=1, credit_authorized=False,
                   **{k + '_sha256': sha(v[2]) for k, v in blobs.items()})
    probe = dict(id=21, event='pull_request_target', path=PROBE, head_sha=C, run_attempt=1,
                 actor=ACCOUNT, triggering_actor=ACCOUNT, conclusion='success', run_started_at=START)
    job = dict(id=22, run_id=21, head_sha=C, name='probe', started_at=START, completed_at=END,
               conclusion='success')
    ci = [dict(probe, id=31, event='pull_request', path=DOCUMENT_CI,
               jobs=[dict(job, id=32, run_id=31, name='validate')])]
    content = {(commit, path): raw for commit, path, raw in blobs.values()}
    return [actual, git_commit, receipt, probe, job, ci], content


class Evidence(unittest.TestCase):
    def assert_merge(self, args, data):
        return merge_qualification(*args, activation=ACTIVATED, main=D,
                                   reaches_main=lambda sha, tip: (sha, tip) in {(A, B), (D, D)},
                                   read_blob=lambda oid, path: data.get((oid, path)))

    def test_merge_independent_binding(self):
        args, data = merge_inputs()
        qualified = self.assert_merge(args, data)
        self.assertEqual(qualified['execution'], 'OWNER_DELEGATED')
        self.assertEqual((qualified['probe']['run'], qualified['probe']['job'],
                          qualified['probe']['run_started_at'], qualified['probe']['completed_at']),
                         (21, 22, START, END))
        self.assertEqual((qualified['document_ci']['run'], qualified['document_ci']['job'],
                          qualified['document_ci']['head'], qualified['document_ci']['completed_at']),
                         (31, 32, C, END))
        for index, key, wrong in ((0, 'merged_by', {'id': 42}), (1, 'parents', [{'sha': C}]),
                                  (2, 'base', '1'*40), (2, 'credit_authorized', True),
                                  (2, 'manifest_sha256', '1'*64), (3, 'run_attempt', 2),
                                  (4, 'completed_at', MERGED), (5, None, [])):
            with self.subTest(key=key):
                altered = deepcopy(args)
                if key:
                    altered[index][key] = wrong
                else:
                    altered[index] = wrong
                self.assertIsNone(self.assert_merge(altered, data))

    def test_provenance_is_not_credit(self):
        rows, _ = merge_inputs()
        owner = rows[0]
        self.assertEqual(collaboration(owner)['execution'], 'AMBIGUOUS')
        self.assertEqual(collaboration(owner, 'OWNER')['execution'], 'OWNER')
        self.assertEqual(collaboration(owner, 'OWNER_DELEGATED')['execution'], 'DELEGATED')
        external = deepcopy(owner)
        external.update(user={'id': 600}, head={'sha': C, 'repo': {'id': 123}})
        record = provenance_record(DES, external, external, D)
        self.assertEqual(record['execution'], 'EXTERNAL')
        self.assertTrue(record['accepted_by_owner'])
        self.assertIsNone(provenance_record(DES, external, dict(external, id=99), D))
        records = {'collaboration': {}}
        store_provenance(records, record)
        store_provenance(records, dict(record, execution='MIXED'))
        store_provenance(records, record)
        self.assertEqual(len(records['collaboration']), 1)
        self.assertEqual(next(iter(records['collaboration'].values()))['execution'], 'MIXED')
        with self.assertRaises(Blocked):
            store_provenance(records, dict(record, head=A))
        projects = [{'id':'digital-ecosystem', 'state':'ACTIVE', 'collaboration':None}]
        self.assertTrue(qualitative_projects(projects, records['collaboration'].values(), SOURCES)[0]['collaboration'])
        self.assertEqual(qualitative_projects(projects, [dict(record, accepted_by_owner=False)], SOURCES), projects)

    def test_adding_a_source_to_shared_registry_discovery(self):
        row = dict(id='1478953693', locator='BeerBelgio/Digital-EcoSystem', project='digital-ecosystem',
                   kinds=['commit', 'pr'], pages=None)
        added = dict(row, id='1234', locator='BeerBelgio/future-source', project='future-source',
                     kinds=['commit', 'release', 'run'], pages=1235)
        raw = dict(schema='des-recovery-sources/1', activation=ACTIVATED, probe=10, sources=[row, added])
        parsed, activation, probe = registry(encode(raw))
        self.assertEqual(parsed[added['id']], added)
        self.assertEqual((activation, probe), (ACTIVATED, 10))

        class ProspectiveSource:
            repo = added['id']
            base = '/repos/' + added['locator']

            def get(self, path):
                self_path = self.base + '/git/ref/tags/v32'
                assert path == self_path
                return Response(200, {'ref': 'refs/tags/v32', 'object': {'type': 'commit', 'sha': B}})

        candidate = release(32, published_at=LATER)
        verdict = release_publication(ProspectiveSource(), candidate, B, [],
                                      lambda row, target: {'run': 99} if target == B else None)
        self.assertEqual((verdict['repository'], verdict['target']), (added['id'], B))
        added['kinds'] = ['commit', 'pr']
        added['pages'] = None
        with self.assertRaises(Blocked):
            registry(encode(raw))


class Successive(unittest.TestCase):
    workspace = StandingOperational.workspace
    fixture_setup = StandingOperational.setUp
    def setUp(self):
        self.fixture_setup()
        rules = dict(self.rules[0], sources={INDEX:['pages', 'release']})
        self.rules = rules, sha(encode(rules))
        self.events = []
        self.tags = {}
        self.release_jobs = {}
        def replies(repo, path, q):
            if path == BASE + '/events':
                return Response(200, self.events)
            if path == BASE + '/actions/runs' and q.get('event') == 'release':
                proof_runs = [item[0] for item in self.release_jobs.values()
                              if item[0]['head_sha'] == q['head_sha']]
                return Response(200, dict(total_count=len(proof_runs), workflow_runs=proof_runs))
            if path.endswith('/attempts/1/jobs'):
                found = next(item[1] for item in self.release_jobs.values()
                             if str(item[0]['id']) == path.split('/')[-4])
                return Response(200, dict(total_count=1, jobs=[found]))
            if path.startswith(BASE + '/git/ref/tags/'):
                tag = path.split('/')[-1]
                return Response(200, {'ref':'refs/tags/'+tag, 'object':{'type':'commit','sha':self.tags[tag]}})
            if path.startswith(BASE+'/releases/'):
                return Response(200, next(r for r in repo.releases if str(r['id']) == path.split('/')[-1]))
            if path.startswith(BASE+'/commits/'):
                return Response(200, next(r for r in repo.commits if r['sha'] == path.split('/')[-1]))
            if path.startswith(BASE+'/actions/runs/'):
                return Response(200, next(r for r in repo.runs if str(r['id']) == path.split('/')[-1]))
        self.peer.index.hook = replies

    def turn(self, at, n=None, use=None):
        return shadow_cycle(use or self.store, self.seed, self.a, self.pin, self.peer.rest(), n, self.catalog, at,
                            standing=self.rules, signatures=self.peer.signature,
                            workflow=GitHubProofs(SOURCES, ACTIVATED, 1, None, pin=B,
                                                 read_receipt=lambda _, job, label: self.release_jobs[job][2]))

    def publication(self, native, target, *, at=LATER, tag=None, actor=OWNER):
        candidate = release(native, published_at=at, target_commitish=target)
        if tag:
            candidate['tag_name'] = tag
        self.peer.index.releases.append(candidate)
        self.tags[candidate['tag_name']] = target
        proof_run, proof_job = native+90, native+900
        original = dict(repository=INDEX, actor=actor, release=native, tag=candidate['tag_name'],
                        target=target, at=at, run=proof_run)
        source_workflow = dict(id=proof_run, path=SOURCE_CALLER, event='release', head_sha=target,
                               run_attempt=1, actor={'id':actor}, triggering_actor={'id':actor},
                               repository={'id':int(INDEX)}, head_repository={'id':int(INDEX)},
                               created_at=at,
                               referenced_workflows=[dict(path='BeerBelgio/Digital-EcoSystem/'+SOURCE_CODE+'@'+B, sha=B)])
        job = dict(id=proof_job, name='notify / Record original release event', head_sha=target,
                   run_id=proof_run, conclusion='success', started_at=at, completed_at=at)
        self.release_jobs[proof_job] = (source_workflow, job, encode(original).decode().strip())
        self.events.append(dict(type='ReleaseEvent', actor={'id':actor}, id=str(native+400),
                                repo={'id':int(INDEX)}, payload=dict(action='published', release=candidate)))
        return candidate

    def test_release_pages_and_restore_without_commits_credit(self):
        self.turn(AT)
        self.peer.add(C)
        self.publication(2, C)
        self.peer.index.runs.append(run(3, t=LATER, head_sha=C, workflow_id=PAGE_WORKFLOW,
                                        head_repository={'id':int(INDEX)}))
        first, raw, state = self.turn(LATER, notice('2', 'release'))
        for metric, delta in [('RELEASES', 1), ('BUILDS', 1), ('COMMITS', 0)]:
            self.assertEqual(json.loads(raw)['metrics'][metric]['value'], HISTORY[metric] + delta)
        archived = state['workflow_evidence']['decisions']
        self.assertEqual(len(archived), 1)
        proof = next(iter(archived.values()))['release']['source']
        self.assertEqual((proof['github']['head'], proof['github']['job'], proof['github']['completed_at'],
                          proof['reusable_sha']), (C, 902, LATER, B))
        self.assertEqual(json.loads(proof['receipt'])['target'], C)
        # Both the event and live run/job evidence expire before a fresh runner restores the checkpoint.
        self.events.clear()
        self.release_jobs.clear()
        self.peer.add(D)
        self.publication(3, D, at=AT2)
        fresh = self.workspace('independent')
        second, raw, state = self.turn(AT2, use=fresh)
        self.assertNotEqual(first, second)
        self.assertEqual(json.loads(raw)['metrics']['RELEASES']['value'], HISTORY['RELEASES'] + 2)
        self.assertTrue(archived.items() <= state['workflow_evidence']['decisions'].items())
        self.assertEqual(self.turn(AT2, notice('3', 'release'), use=fresh)[0], second)
        with self.assertRaisesRegex(Blocked, 'revoked'):
            shadow_cycle(fresh, self.seed, self.a, self.pin, self.peer.rest(), None, self.catalog, AT2)
        self.assertEqual(fresh.head(), second)

    def test_release_wrong_actor_remains_review_and_tag_conflict_does_not_save(self):
        self.turn(AT)
        self.peer.add(C)
        self.publication(2, C, actor=42)
        first, _, state = self.turn(LATER, notice('2', 'release'))
        self.assertEqual(state['review']['RELEASES'], 1)
        self.events.clear()
        self.peer.index.releases.pop()
        self.publication(2, C)
        accepted, _, _ = self.turn(LATER, notice('2', 'release'))
        self.assertNotEqual(first, accepted)
        self.publication(3, C, at=AT2, tag='v2')
        with self.assertRaisesRegex(Blocked, 'release tag or identity conflict'):
            self.turn(AT2, notice('3','release'))
        self.assertEqual(self.store.head(), accepted)


del StandingOperational
