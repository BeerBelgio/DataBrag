"""Qualify the prospective route with isolated Git and independent event evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

from fixture import A, B, commit, release, run
from memory import Blocked
from recovery_git import GitFiles
from recovery_intake import shadow_cycle
from recovery_operational import HISTORY, PAGES_WORKFLOWS, SNAPSHOT, STATE_PATH, read_state
from recovery_standing import OWNER, RULES, configured, grant
from snapshot_output import git
from snapshot_provider import encode, sha
from test_recovery_operational import AT, LATER, Sources, approved, bare

INDEX = '1383674086'
C = 'c' * 40
D = 'd' * 40
E = 'e' * 40
F = 'f' * 40
G = '1' * 40
AT2 = '2026-12-10T02:00:00Z'
AT3 = '2026-12-10T03:00:00Z'
EXPIRES = '2026-12-11T00:00:00Z'
KEY = 'SHA256:fixtureOwnerKey'


class StandingPeer(Sources):
    def __init__(self):
        super().__init__()
        self.index = self.items['BeerBelgio/index-html']
        self.queries = []
        self.signatures = {}

    def add(self, *oids, owner=True):
        base = self.index.head
        rows = []
        parent = base
        for oid in oids:
            row = commit(oid, [parent])
            account = dict(id=OWNER if owner else 55, type='User', login='fixture-account')
            row.update(author=account, committer=account)
            self.signatures[oid] = dict(__typename='SshSignature', isValid=True, state='VALID',
                                        wasSignedByGitHub=False, signer={'databaseId': OWNER},
                                        keyFingerprint=KEY)
            rows.append(row)
            parent = oid
        self.index.head = parent
        self.index.commits = [*reversed(rows), *self.index.commits]
        self.index.compare = (
            dict(status='ahead', ahead_by=len(rows), behind_by=0, total_commits=len(rows),
                 base_commit={'sha':base}, merge_base_commit={'sha':base}), rows)
        return rows

    def signature(self, source, oid):
        self.queries.append((source, oid))
        assert source == INDEX
        return self.signatures.get(oid)


def standing(migration_pin):
    raw = encode(dict(schema=RULES, migration=migration_pin, owner=OWNER, valid_from=AT,
                      expires=EXPIRES, sources={INDEX:['commit', 'pages']},
                      keys={'SshSignature':[KEY]}))
    return grant(raw, sha(raw), migration_pin, AT), sha(raw)


def collect(storage, seed, peer, at, *, notice=None, standing_args=None, first=None):
    if first is None:
        a, pin, catalog = approved(seed)
    else:
        a, pin, catalog = first
    return shadow_cycle(storage, seed, a, pin, peer.rest(), notice, catalog, at,
                        standing=standing_args, signatures=peer.signature)


def notice(native, kind='commit'):
    return dict(source=INDEX, kind=kind, native=native)


class StandingOperational(unittest.TestCase):
    def setUp(self):
        pin = os.environ.get('RECOVERY_SEED_FILE')
        if not pin:
            self.skipTest('explicitly pinned public seed required')
        self.seed = Path(pin).read_bytes()
        self.a, self.pin, self.catalog = approved(self.seed)
        self.rules = standing(self.pin)
        self.peer = StandingPeer()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.remote = bare(self.root, 'state')
        self.store = self.workspace('work')

    def workspace(self, name):
        return GitFiles(bare(self.root, name), str(self.remote), git, 'refs/heads/isolated', (STATE_PATH, SNAPSHOT))

    def cycle(self, at, n=None, *, use=None):
        return collect(use or self.store, self.seed, self.peer, at, notice=n, standing_args=self.rules)

    def test_two_successive_notifications_recovery_and_dedup(self):
        initial, _, original = self.cycle(AT)
        self.assertEqual(self.a['bounds']['COMMITS']['covered'], [])
        self.assertEqual(original['standing'], self.rules[1])
        self.peer.add(C)
        first, snap, evidence = self.cycle(LATER, notice(C))
        self.assertNotEqual(first, initial)
        self.assertEqual(json.loads(snap)['metrics']['COMMITS']['value'], HISTORY['COMMITS'] + 1)
        self.assertEqual(self.peer.queries, [(INDEX, C)])
        # D caused no notification. E independently reconciles the complete
        # first-parent range from the restored prior head in a fresh runner.
        self.peer.add(D, E)
        self.peer.index.runs.append(run(3, head_sha=E, workflow_id=PAGES_WORKFLOWS[INDEX],
                                        head_repository={'id':int(INDEX)}))
        reopened = self.workspace('fresh')
        after, snap, state = self.cycle(AT2, notice(E, 'pages-head'), use=reopened)
        metrics = json.loads(snap)['metrics']
        self.assertEqual(metrics['COMMITS']['value'], HISTORY['COMMITS'] + 3)
        self.assertEqual(metrics['BUILDS']['value'], HISTORY['BUILDS'] + 1)
        self.assertEqual(metrics['MERGES']['value'], HISTORY['MERGES'])
        self.assertEqual(set(metrics), set(HISTORY) | {'PROJECTS', 'ACTIVITIES'})
        self.assertEqual(state['standing'], evidence['standing'])
        self.assertEqual(self.peer.queries, [(INDEX, C), (INDEX, D), (INDEX, E)])
        self.assertEqual(self.cycle(AT3, notice(C), use=reopened)[0], after)
        self.assertEqual(len(self.peer.queries), 3)
        self.assertEqual(len(read_state(reopened.read(after))['credits']['COMMITS']), 3)

    def test_review_exclusion_and_failed_signature(self):
        _, old_snapshot, _ = self.cycle(AT)
        rows = self.peer.add(C, D, E, F)
        self.peer.signatures[C]['keyFingerprint'] = 'SHA256:UnexpectedKey'
        rows[1]['committer'] = {'id':55, 'type':'Bot'}
        rows[2]['commit']['message'] += '\nCo-authored-by: fixture'
        self.peer.signatures[F]['wasSignedByGitHub'] = True
        _, snapshot, state = self.cycle(LATER, notice(F))
        self.assertEqual(snapshot, old_snapshot)
        self.assertEqual(state['review']['COMMITS'], 3)
        self.assertEqual(self.peer.queries, [(INDEX, C), (INDEX, F)])
        self.assertEqual({r['verdict'] for r in state['assessments'].values()}, {'REVIEW', 'EXCLUDED'})

    def test_missing_and_modified_observation_preserve_credits(self):
        self.cycle(AT)
        self.peer.add(C)
        self.peer.index.releases.append(release(2))
        _, prior_snap, prior_state = self.cycle(LATER, notice(C))
        # A mutable release changes its public state. Then it disappears from
        # a stable enumeration. Neither observation authorizes deletion.
        self.peer.index.releases[1]['draft'] = True
        _, snap, state = self.cycle(AT2, notice('2','release'))
        history = state['scopes'][INDEX]['release']['retired']
        self.assertEqual([x['reason'] for x in history], ['MODIFIED'])
        self.assertEqual(snap, prior_snap)
        self.peer.index.releases.pop()
        _, snap, state = self.cycle(AT3, notice('2','release'))
        self.assertEqual({x['reason'] for x in state['scopes'][INDEX]['release']['retired']}, {'MODIFIED', 'ABSENT'})
        self.assertEqual(state['credits'], prior_state['credits'])
        self.assertEqual(snap, prior_snap)

    def test_incomplete_scope_and_revocation_leave_tip_intact(self):
        first, _, _ = self.cycle(AT)
        self.peer.add(C, D)
        self.peer.index.compare[1].pop(0)
        with self.assertRaisesRegex(Blocked, 'coverage|truncated|frontier'):
            self.cycle(LATER, notice(D))
        self.assertEqual(self.store.head(), first)
        with self.assertRaisesRegex(Blocked, 'revoked'):
            collect(self.store, self.seed, self.peer, LATER)
        with self.assertRaisesRegex(Blocked, 'inactive'):
            self.cycle(EXPIRES)
        self.assertEqual(self.store.head(), first)
        with self.assertRaisesRegex(Blocked, 'live requires'):
            configured({'RECOVERY_MODE':'live', 'RECOVERY_STANDING_ENABLED':'no'}, self.pin, AT)

    def test_grant_scope_and_binding_fail_closed(self):
        doc, _ = self.rules
        for changes in (dict(migration='0'*64), dict(sources={'1420481523':['commit']}),
                        dict(owner=12), dict(expires=AT)):
            altered = encode(dict(doc, **changes))
            with self.assertRaises(Blocked):
                grant(altered, sha(altered), self.pin, AT)
        raw = encode(doc)
        with self.assertRaises(Blocked):
            grant(raw, '6'*64, self.pin, AT)


class KeyScopedGrant(unittest.TestCase):
    def setUp(self):
        self.migration = '4' * 64
        self.doc = dict(schema=RULES, migration=self.migration, owner=OWNER,
                        valid_from=AT, expires=EXPIRES, sources={'1478953693':['merge']}, keys={})

    def checked(self, **changes):
        raw = encode(dict(self.doc, **changes))
        return grant(raw, sha(raw), self.migration, AT)

    def test_keyless_independently_evidenced_routes(self):
        import base64
        for sources in ({'1478953693':['merge']}, {INDEX:['release']},
                        {'1478953693':['merge','release'], INDEX:['release']}):
            with self.subTest(sources=sources):
                doc = self.checked(sources=sources)
                raw = encode(doc)
                env = dict(RECOVERY_MODE='shadow', RECOVERY_STANDING_ENABLED='yes',
                           RECOVERY_STANDING_SHA256=sha(raw),
                           RECOVERY_STANDING_B64=base64.b64encode(raw).decode())
                self.assertEqual(configured(env, self.migration, AT), (doc, sha(raw)))

    def test_keyless_signature_routes_and_mixed_grants_fail_closed(self):
        for sources in ({INDEX:['commit']}, {INDEX:['pages']}, {INDEX:['collaboration']},
                        {'1478953693':['merge'], INDEX:['commit','release']},
                        {INDEX:['pages','release']}, {INDEX:['collaboration','release']}):
            with self.subTest(sources=sources):
                with self.assertRaisesRegex(Blocked, 'signing keys required'):
                    self.checked(sources=sources)
        for keys in (None, [], {'SshSignature':[]}, {'Other':['SHA256:fixtureOwnerKey']}):
            with self.subTest(keys=keys):
                with self.assertRaises(Blocked):
                    self.checked(keys=keys)
        self.assertEqual(self.checked(sources={INDEX:['commit','pages']},
                                      keys={'SshSignature':[KEY]})['keys'], {'SshSignature':[KEY]})
        for sources in ({INDEX:['merge']}, {'1420481523':['release']}, {}):
            with self.assertRaises(Blocked):
                self.checked(sources=sources)

    def test_binding_expiry_and_digest_unchanged(self):
        raw = encode(self.doc)
        for pin, migration, at in (('0'*64, self.migration, AT),
                                   (sha(raw), '0'*64, AT),
                                   (sha(raw), self.migration, EXPIRES)):
            with self.assertRaises(Blocked):
                grant(raw, pin, migration, at)


class KeylessObservationalGrant(unittest.TestCase):
    def test_keyless_grant_cannot_unlock_null_migration_proofs(self):
        from recovery_workflow import GitHubProofs
        from recovery_operational import authority
        seed_file = os.environ.get('RECOVERY_SEED_FILE')
        self.assertTrue(seed_file, 'explicitly pinned public seed required')
        seed = Path(seed_file).read_bytes()
        original, _, catalog = approved(seed)
        # Match the approved observational restriction, without copying
        # any real migration inventory or creating a coverage proof.
        candidate = dict(original, bounds={k:dict(proof=None, covered=[], represented=v['represented'])
                                           for k,v in original['bounds'].items()},
                         decisions=[], local=[])
        raw = encode(candidate)
        pin = sha(raw)
        a = authority(raw, pin)
        doc = dict(schema=RULES, migration=pin, owner=OWNER, valid_from=AT,
                   expires=EXPIRES, sources={'1478953693':['merge'], INDEX:['release']}, keys={})
        grant_raw = encode(doc)
        rules = grant(grant_raw, sha(grant_raw), pin, AT), sha(grant_raw)
        peer = StandingPeer()
        workflow = GitHubProofs({}, None, None, None)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = GitFiles(bare(root, 'work'), str(bare(root, 'remote')), git,
                             'refs/heads/isolated', (STATE_PATH, SNAPSHOT))
            previous, _, _ = shadow_cycle(store, seed, a, pin, peer.rest(), None, catalog, AT)
            head, snapshot, state = shadow_cycle(store, seed, a, pin, peer.rest(), None, catalog, LATER,
                                                standing=rules, signatures=peer.signature, workflow=workflow)
            self.assertNotEqual(head, previous)
            self.assertEqual(state['standing'], rules[1])
            self.assertFalse(peer.queries)
            self.assertEqual(state['credits'], {name:{} for name in HISTORY})
            self.assertEqual(state['workflow_evidence']['decisions'], {})
            for name in HISTORY:
                metric = json.loads(snapshot)['metrics'][name]
                self.assertEqual((metric['value'], metric['mode']), (HISTORY[name], 'BASELINE_ONLY'))
