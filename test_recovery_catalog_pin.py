"""Catalogue reader qualification. No production dispatch, authority change or writes."""
import hashlib
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from types import ModuleType

import recovery_intake as ri
from memory import Blocked
from operational_snapshot import catalog_from_des

OLD = '50b978fafcbc55c3c118796a0b9065535a55480d'
APPROVED = '129315907a846654a97c7cba8964c34371fb0e07'
HEAD = 'a' * 40
CODE = b'marker = "qualified fixture"\n'
SHOW = ('show', APPROVED + ':scripts/build_dashboard.py')
ANCESTORS = [('merge-base', '--is-ancestor', OLD, 'HEAD'),
             ('merge-base', '--is-ancestor', OLD, APPROVED),
             ('merge-base', '--is-ancestor', APPROVED, 'HEAD')]


class CatalogPinTests(unittest.TestCase):
    def invoke(self, *, code=CODE, bad=None, dirty=False, identity=True):
        calls = []
        def git(path, *args):
            calls.append(args)
            if args == bad:
                raise Blocked('fixture ancestry rejected')
            if args in ANCESTORS:
                return b''
            if args == ('rev-parse', 'HEAD'):
                return (HEAD + '\n').encode()
            if args == ('status', '--porcelain', '--untracked-files=all'):
                return b'M PROJECTS/sample/STATUS.md' if dirty else b''
            if args == SHOW:
                return code
            self.fail('unexpected Git command: ' + str(args))
        with patch.object(ri, 'verify_repository') as verify, \
             patch.object(ri, 'CATALOG_READER_SHA256', hashlib.sha256(CODE).hexdigest()), \
             patch.object(ri, 'catalog_from_des') as catalog:
            if not identity:
                verify.side_effect = Blocked('fixture identity rejected')
            catalog.side_effect = lambda path, module: (
                [{'id': 'demo'}], ['DEMO-001']) if module.marker == 'qualified fixture' else self.fail('wrong module')
            if bad or dirty or not identity or code != CODE:
                with self.assertRaises(Blocked):
                    ri.load_catalog(Path('.'), OLD, git, 'fixture-read-only')
                catalog.assert_not_called()
            else:
                self.assertEqual(ri.load_catalog(Path('.'), OLD, git, 'fixture-read-only'),
                                 (HEAD, ([{'id': 'demo'}], ['DEMO-001'])))
                catalog.assert_called_once()
            verify.assert_called_once_with('BeerBelgio/Digital-EcoSystem', 'fixture-read-only')
        return calls

    def test_exact_pin_not_mutable_head_or_authority_reader(self):
        self.assertEqual(ri.CATALOG_READER_REF, APPROVED)
        self.assertEqual(ri.CATALOG_READER_SHA256, 'b5d00e7f1b4e9dab726cd1448aa63063cb1a151cc04efd58c2f9ae5ac3c6e268')
        self.assertEqual(self.invoke(), ANCESTORS + [
            ('rev-parse', 'HEAD'), ('status', '--porcelain', '--untracked-files=all'), SHOW])

    def test_unrelated_authority_and_reader_lineage_fail_closed(self):
        for bad in ANCESTORS:
            with self.subTest(bad=bad):
                self.assertNotIn(SHOW, self.invoke(bad=bad))

    def test_dirty_diaries_fail_before_code_read(self):
        self.assertNotIn(SHOW, self.invoke(dirty=True))

    def test_wrong_digest_fails_before_exec(self):
        # If executed, the altered code raises a different exception (not Blocked).
        self.invoke(code=b'raise AssertionError("unapproved parser executed")')

    def test_wrong_repository_fails_before_git(self):
        self.assertEqual(self.invoke(identity=False), [])

    @unittest.skipUnless(os.environ.get('DES_CATALOG_FIXTURE'), 'pinned DES checkout unavailable')
    def test_real_approved_catalog(self):
        path = Path(os.environ['DES_CATALOG_FIXTURE']).resolve()
        def git(root, *args):
            p = subprocess.run(['git', '-C', str(root), *args], capture_output=True, timeout=30)
            if p.returncode:
                raise Blocked('fixture Git rejected')
            return p.stdout
        self.assertEqual(git(path, 'rev-parse', 'HEAD').decode().strip(), APPROVED)
        old = ModuleType('_old_verified_reader')
        old.__file__ = str(path / 'scripts/build_dashboard.py')
        old_code = git(path, 'show', OLD + ':scripts/build_dashboard.py')
        exec(compile(old_code, old.__file__, 'exec'), old.__dict__)
        with self.assertRaisesRegex(ValueError, 'completed project requires FINAL'):
            catalog_from_des(path, old)
        # Repository identity is independently checked by the qualification job.
        with patch.object(ri, 'verify_repository'):
            head, (projects, activities) = ri.load_catalog(path, OLD, git, None)
        self.assertEqual(head, APPROVED)
        self.assertEqual(len(projects), 10)
        self.assertEqual(len(activities), 6)
        self.assertNotIn('DATABRAG-002', activities)
        self.assertNotIn('DIGEST-002', activities)
        for key in ('databrag', 'digest'):
            self.assertEqual(next(p['state'] for p in projects if p['id'] == key), 'COMPLETED')


if __name__ == '__main__':
    unittest.main()
