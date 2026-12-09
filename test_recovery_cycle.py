import copy
from pathlib import Path
import tempfile
import unittest

from des_snapshot import metric
from evidence import Journal
from fixture import A, B, C, D, OLD, T0, T1, T2, Mock, commit, release
from memory import Blocked, digest
from operational_snapshot import HISTORICAL, collect, decode, SYNTHETIC_POLICY
from private_archive import export_private, restore_private
from recovery_cycle import SyntheticStorage, reproject, observe_notice, output_intent, reconcile_output
from snapshot_output import _Writer, REF, git
from snapshot_provider import encode, sha
from test_operational_snapshot import MultiMock, reg, T3


def fixture_cycle(stage, prior=()):
    mock = MultiMock()
    source = mock.items['demo/des']
    registry = reg()
    cutoff = [T1, T2, T3][stage]
    if stage == 0:
        source.releases = [release(1)]
    if stage == 2:
        source.releases.append(release(3, published_at=T2))
    facts, coverage = collect(mock.rest(), registry, {'101': cutoff, '102': cutoff}, page_size=2)
    if stage == 0:
        metrics = {}
        for name, value in zip(HISTORICAL, (6, 12, 4, 8, 2, 1)):
            key = name.lower().replace(' ', '-')
            base = dict(id='demo-seed', value=value, cutoff=T0, scope=key, policy=SYNTHETIC_POLICY)
            metrics[name] = metric(value, 'BASELINE_ONLY', key, base, baseline=base)
        project = dict(id='demo-des', state='ACTIVE', collaboration=None)
        metrics['PROJECTS'] = metric(1, 'FULL', 'des-catalog', [project])
        metrics['ACTIVITIES'] = metric(1, 'FULL', 'des-catalog', ['demo-task'])
        return encode(dict(schema='databrag-snapshot/0.1', policy=SYNTHETIC_POLICY, synthetic=True,
                           cutoff=cutoff, sources=coverage, metrics=metrics, projects=[project]))

    def decision(name, kind, native, at, payload, evidence='e'*64, source='101', status='ELIGIBLE'):
        return dict(metric=name, source=source, kind=kind, native=native, at=at, disposition=status,
                    fact_sha256=digest(payload), evidence_sha256=evidence)

    observations = []
    decisions = []
    if stage == 1:
        for name, kind, native, at, status in (
            ('COMMITS', 'commit', C, facts['101']['commit'][C]['git_committer']['date'], 'ELIGIBLE'),
            ('MERGES', 'pr', '1', T1, 'ELIGIBLE'),
            ('BUILDS', 'run', '3', OLD, 'ELIGIBLE'),
            ('RELEASES', 'release', '2', T1, 'ELIGIBLE'),
            ('COMMITS', 'commit', A, OLD, 'EXCLUDED'),
        ):
            decisions.append(decision(name, kind, native, at, facts['101'][kind][native], status=status))
        for name, kind in (('REVISIONS', 'local_patch_revision'), ('TEST SESSIONS', 'test_session')):
            fact = dict(kind=kind, native='evidence-1', source='demo-des', at=OLD,
                        state='VERIFIED', evidence_sha256='1'*64)
            observations.append(fact)
            decisions.append(decision(name, kind, fact['native'], OLD, fact,
                                      evidence=fact['evidence_sha256'], source=fact['source']))
        decisions.append(copy.deepcopy(decisions[0]))
    else:
        decisions.append(decision('RELEASES', 'release', '3', T2, facts['101']['release']['3']))

    # Fictional independently specified group inventory. Do not derive expected
    # groups from the function under test. Pages occurrences group by head SHA.
    expected = {
        'COMMITS': [['101', 'commit', C]],
        'MERGES': [['101', 'pr', '1']],
        'BUILDS': [['101', 'pages-head', A]],
        'RELEASES': [['101', 'release', '2']],
        'REVISIONS': [['demo-des', 'local_patch_revision', 'evidence-1']],
        'TEST SESSIONS': [['demo-des', 'test_session', 'evidence-1']],
    }
    if stage == 2:
        expected['RELEASES'].append(['101', 'release', '3'])
    scope_pin = digest([registry, facts, coverage, observations])
    bounds = {}
    for name, groups in expected.items():
        anchor = 'demo-prospective-boundary'
        represented = [digest(['101', 'release', '1'])] if name == 'RELEASES' else []
        bounds[name] = dict(anchor=anchor, groups=represented,
                            covered_sha256=digest([scope_pin, name, anchor, represented,
                                                   sorted(digest(group) for group in groups)]))
    authority = dict(synthetic=True, scope_sha256=scope_pin, boundaries=bounds, decisions=decisions,
                     projects=[dict(id='demo-des', state='ACTIVE', collaboration=None),
                               dict(id='demo-index', state='HOLD', collaboration=False)],
                     activities=['demo-task', 'new-test'])
    args = dict(registry_doc=registry, facts=facts, coverage=coverage,
                local_rows=observations, at=cutoff)
    return args, authority


def qualification_step(stage, seed, prior=()):
    args, authority = fixture_cycle(stage, prior)
    raw = encode(authority)
    return reproject(seed, sha(seed), prior, authority_raw=raw, authority_pin=sha(raw), **args)


class RecoveryCycle(unittest.TestCase):
    def setUp(self):
        self.seed = fixture_cycle(0)

    def test_two_successors_replay_and_positive_zero(self):
        one, decisions = qualification_step(1, self.seed)
        two, amended = qualification_step(2, self.seed, decisions)
        self.assertEqual(qualification_step(1, self.seed, decisions), (one, decisions))
        self.assertEqual(qualification_step(2, self.seed, amended), (two, amended))
        self.assertEqual([decode(one, sha(one))['metrics'][name]['delta'] for name in HISTORICAL],
                         [1] * 6)
        self.assertEqual(decode(two, sha(two))['metrics']['RELEASES']['delta'], 2)
        args, auth = fixture_cycle(1)
        auth['decisions'] = [row for row in auth['decisions'] if row['metric'] != 'REVISIONS']
        name = 'REVISIONS'
        b = auth['boundaries'][name]
        b['covered_sha256'] = digest([auth['scope_sha256'], name, b['anchor'], b['groups'], []])
        raw = encode(auth)
        zero, _ = reproject(self.seed, sha(self.seed), [], authority_raw=raw, authority_pin=sha(raw), **args)
        self.assertEqual(decode(zero, sha(zero))['metrics'][name]['delta'], 0)

    def test_missing_coverage_overlap_and_conflict(self):
        args, auth = fixture_cycle(1)
        missing = dict(args, coverage=args['coverage'][:-1])
        for kwargs in (missing, args):
            candidate = copy.deepcopy(auth)
            if kwargs is args:
                candidate['boundaries']['RELEASES']['groups'].append(digest(['101', 'release', '2']))
                candidate['boundaries']['RELEASES']['groups'].sort()
            raw = encode(candidate)
            with self.assertRaises(Blocked):
                reproject(self.seed, sha(self.seed), [], authority_raw=raw, authority_pin=sha(raw), **kwargs)
        auth['decisions'][-1]['evidence_sha256'] = '2'*64
        raw = encode(auth)
        with self.assertRaisesRegex(Blocked, 'conflicting decision'):
            reproject(self.seed, sha(self.seed), [], authority_raw=raw, authority_pin=sha(raw), **args)

    def test_metadata_only_observation_does_not_create_snapshot(self):
        one, _ = qualification_step(1, self.seed)
        doc = decode(one, sha(one))
        doc['metrics']['TEST SESSIONS']['evidence_sha256'] = '3'*64
        self.assertIsNone(output_intent(one, encode(doc)))

    def test_notification_loss_and_out_of_order_recover_through_anchor(self):
        mock = MultiMock()
        original = Mock()
        original.repo['full_name'] = 'demo/des'
        mock.items['demo/des'] = original
        journal = Journal(':memory:')
        try:
            def notice(sha, at):
                return observe_notice(journal, mock.rest(), reg(),
                                      dict(source='101', kind='commit', native=sha), at)
            self.assertEqual(notice(B, T0)[0]['anchor'], B)
            original.advance()
            earlier = original.commits[0]
            newest = commit(D, [C])
            original.head = D
            original.commits.insert(0, newest)
            original.compare = ({'status':'ahead', 'ahead_by':2, 'behind_by':0, 'total_commits':2,
                                 'base_commit':{'sha':B}, 'merge_base_commit':{'sha':B}}, [newest])
            with self.assertRaises(Blocked):
                notice(D, T2)
            self.assertEqual(journal.checkpoint('101', 'commit')['anchor'], B)
            original.compare[1].append(earlier)
            self.assertEqual(notice(D, T2)[0]['anchor'], D)
            self.assertIn(C, {item['rid'] for item in journal.rows('101', 'commit')})
            self.assertEqual(notice(C, T3)[1], 'PRESENT')
            self.assertEqual(journal.checkpoint('101', 'commit')['anchor'], D)
        finally:
            journal.close()

    def test_checkpoint_restore_lost_handoff_and_replay(self):
        first, decisions = qualification_step(1, self.seed)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('db', 'output', 'first', 'fresh'):
                path = root/name
                path.mkdir()
                git(path, 'init', '--bare')
            storage = SyntheticStorage(root/'first', root/'db')
            journal = Journal(':memory:')
            from adapters import Adapter
            adapter = Adapter(MultiMock().rest(), '101', 'demo/des')
            try:
                # The test below binds the lifecycle proof to the original archive format.
                journal.sync(adapter, 'repository', T2)
                archive, manifest = export_private(journal, confirm_private=True)
            finally:
                journal.close()
            state = dict(synthetic=True, decisions=decisions, archive=archive.hex(),
                         manifest=manifest.hex(), manifest_sha256=sha(manifest))
            cp = storage.save(None, state)
            reopened = SyntheticStorage(root/'fresh', root/'db')
            saved = reopened.load(cp)
            restored = restore_private(bytes.fromhex(saved['archive']), bytes.fromhex(saved['manifest']),
                                       trusted_manifest_sha256=saved['manifest_sha256'])
            try:
                self.assertEqual(restored.checkpoint('101', 'repository')['cutoff'], T2)
            finally:
                restored.close()
            self.assertEqual(reopened.save(cp, saved), cp)
            work = root/'fresh'
            remote = str(root/'output')
            writer = _Writer(REF, git)
            seed_head = writer.prepare(work, remote, None, None, self.seed, sha(self.seed))
            writer.publish(work, remote, None, seed_head, None, self.seed, sha(self.seed))
            self.assertIsNone(reconcile_output(writer, work, remote, seed_head, first, sha(first)))
            head = writer.prepare(work, remote, seed_head, sha(self.seed), first, sha(first))
            writer.publish(work, remote, seed_head, head, sha(self.seed), first, sha(first))
            # Simulate interruption after write and before notification.
            self.assertEqual(reconcile_output(writer, work, remote, seed_head, first, sha(first)), head)
            self.assertEqual(qualification_step(2, self.seed, saved['decisions']),
                             qualification_step(2, self.seed, decisions))
            with self.assertRaisesRegex(Blocked, 'stale checkpoint'):
                reopened.save(None, saved)


if __name__ == '__main__':
    unittest.main()
