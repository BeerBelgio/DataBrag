"""Actual synthetic 0.7.1 writer fixture; version-only migration contract."""
import json, tempfile, unittest
from contextlib import closing
from pathlib import Path
import private_archive as a
from chronicle import project
from consumer import load_snapshot
from evidence import Journal
from fixture import Mock, T2
from adapters import Adapter

ROOT = Path(__file__).resolve().parent
FIX = ROOT / 'legacy_071'
KINDS = ('repository', 'commit', 'pr', 'branch', 'release', 'run')
SCOPES = [('101', k) for k in KINDS]

class Archive080(unittest.TestCase):
    def setUp(self):
        self.data = (FIX / 'body.ndjson').read_bytes()
        self.manifest = (FIX / 'manifest.json').read_bytes()
        self.trust = (FIX / 'receipt.txt').read_text().strip()
        self.assertEqual(a.sha(self.manifest), self.trust)
        self.assertEqual(json.loads(self.manifest)['engine_version'], '0.7.1')
        self.expected = a.enc(dict(json.loads(self.manifest), engine_version='0.8.0')) + b'\n'

    def read(self):
        return a.restore_private(self.data, self.manifest, trusted_manifest_sha256=self.trust)

    def disk(self, parent):
        return a.restore_to_directory(self.data, self.manifest, trusted_manifest_sha256=self.trust,
                                      destination=Path(parent) / 'restored', source_root=ROOT)

    def test_explicit_version_and_schema(self):
        # Distribution version advances; the archive engine and wire format do not.
        self.assertEqual((ROOT/'VERSION').read_text().strip(), '0.10.0')
        self.assertEqual(a.ENGINE, '0.8.0')
        self.assertEqual(a.READ_ENGINES, ('0.6.0', '0.7.0', '0.7.1', '0.8.0'))
        self.assertEqual(a.SCHEMA, 'private-journal-archive/0.2')

    def test_real_071_writer_fixture_memory_roundtrip(self):
        with closing(self.read()) as j:
            self.assertEqual(j.overlap, 600)
            self.assertEqual(a.export_private(j, confirm_private=True), (self.data, self.expected))
            with closing(a.restore_private(self.data, self.expected, trusted_manifest_sha256=a.sha(self.expected))) as restored:
                self.assertEqual(a.export_private(restored, confirm_private=True), (self.data, self.expected))

    def test_071_disk_restore_preserves_original_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.disk(tmp)
            receipt = p.parent / 'restore-manifest.json'
            self.assertEqual(receipt.read_bytes(), self.manifest)
            with closing(Journal(p, source_root=ROOT, overlap=600)) as j:
                self.assertEqual(a.export_private(j, confirm_private=True), (self.data, self.expected))
            self.assertEqual(receipt.read_bytes(), self.manifest)

    def test_071_disk_resume_matches_memory(self):
        with tempfile.TemporaryDirectory() as tmp, closing(self.read()) as expected:
            p = self.disk(tmp)
            f = Mock(); f.advance()
            with closing(Journal(p, source_root=ROOT, overlap=600)) as j:
                for k in KINDS:
                    j.sync(Adapter(f, 101, 'demo/project', page_size=2), k, T2)
                    expected.sync(Adapter(f, 101, 'demo/project', page_size=2), k, T2)
                    self.assertEqual(j.checkpoint('101', k)['revision'], 3)
                self.assertEqual(a.export_private(j, confirm_private=True), a.export_private(expected, confirm_private=True))
            self.assertEqual((p.parent/'restore-manifest.json').read_bytes(), self.manifest)

    def test_projection_byte_contract_both_modes(self):
        expected = json.loads((FIX/'projections.json').read_text())
        with closing(self.read()) as j:
            for mode in ('local', 'pseudonymous'):
                with self.subTest(mode=mode):
                    args = {} if mode == 'local' else dict(key=b'x'*32, lineage='fixture')
                    d, m = project(j.db, SCOPES, mode=mode, **args)
                    meta, rows = load_snapshot(d, m, trusted_manifest_sha256=expected[mode]['manifest_sha256'])
                    self.assertEqual(meta['schema'], 'chronicle-projection/0.2')
                    self.assertEqual(dict(data_sha256=a.sha(d), manifest_sha256=a.sha(m), record_count=len(rows)), expected[mode])

    def test_unknown_writer_and_bad_trust_refused(self):
        for ver in ('0.9.0', '0.7.2', '8.0.0', None):
            with self.subTest(ver=ver):
                bad = a.enc(dict(json.loads(self.manifest), engine_version=ver)) + b'\n'
                with self.assertRaises(ValueError):
                    a.restore_private(self.data, bad, trusted_manifest_sha256=a.sha(bad))
        with self.assertRaises(ValueError):
            a.restore_private(self.data, self.manifest, trusted_manifest_sha256='0'*64)

    def test_destination_refused_preserving_receipt_and_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.disk(tmp)
            original = a.sha(p.read_bytes())
            with self.assertRaises((ValueError, FileExistsError)):
                self.disk(tmp)
            self.assertEqual(a.sha(p.read_bytes()), original)
            self.assertEqual((p.parent/'restore-manifest.json').read_bytes(), self.manifest)

if __name__ == '__main__':
    unittest.main()
