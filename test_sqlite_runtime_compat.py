"""Synthetic restore publication boundary tests; no network or real archives."""
import sqlite3
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

import private_archive as archive
from evidence import Journal
from fixture import Mock, T0
from adapters import Adapter


class SQLiteRuntimeCompatibility(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent=Path(self.tmp.name)
        self.dest=self.parent/'restored'
        self.j=Journal(':memory:')
        self.addCleanup(self.j.close)
        self.j.sync(Adapter(Mock(),101,'demo/project',page_size=2),'repository',T0)
        self.data,self.manifest=archive.export_private(self.j,confirm_private=True)

    def restore(self):
        return archive.restore_to_directory(self.data,self.manifest,
            trusted_manifest_sha256=archive.sha(self.manifest),destination=self.dest,
            source_root=Path(__file__).resolve().parent)

    def test_published_single_file_delete_then_normal_wal(self):
        p=self.restore()
        self.assertEqual({x.name for x in self.dest.iterdir()},
                         {'journal.sqlite','restore-manifest.json'})
        with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0],'delete')
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with closing(Journal(p,source_root=Path(__file__).resolve().parent)) as j:
            self.assertEqual(j.db.execute('PRAGMA journal_mode').fetchone()[0],'wal')
            self.assertEqual(archive.export_private(j,confirm_private=True),(self.data,self.manifest))

    def test_restore_never_opens_disk_journal(self):
        def memory_only(path,**kwargs):
            self.assertEqual(str(path),':memory:')
            return Journal(path,**kwargs)
        with patch.object(archive,'Journal',side_effect=memory_only):
            self.restore()

    def test_readback_connection_is_read_only(self):
        p=self.restore()
        with archive._restore_stage_connection(p,read_only=True) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('CREATE TABLE forbidden(x)')
        self.assertFalse(any(x.name.startswith('journal.sqlite-') for x in self.dest.iterdir()))

    def test_sidecar_injection_blocks_and_cleans(self):
        original=archive._restore_stage_connection
        @contextmanager
        def inject(path,*,read_only=False):
            with original(path,read_only=read_only) as db:
                yield db
            if read_only:
                # A dangling symlink must also block publication.
                Path(str(path)+'-wal').symlink_to(path.parent/'missing')
        with patch.object(archive,'_restore_stage_connection',inject):
            with self.assertRaisesRegex(ValueError,'unexpected SQLite sidecars'):
                self.restore()
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_readback_mismatch_blocks_and_cleans(self):
        original=archive._restore_stage_connection
        @contextmanager
        def inject(path,*,read_only=False):
            if read_only:
                with closing(sqlite3.connect(str(path),isolation_level=None)) as db:
                    db.execute('CREATE TABLE unexpected(x)')
            with original(path,read_only=read_only) as db:
                yield db
        with patch.object(archive,'_restore_stage_connection',inject):
            with self.assertRaises(ValueError):
                self.restore()
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_delete_mode_refusal_blocks_and_cleans(self):
        @contextmanager
        def refuse(path,*,read_only=False):
            raise ValueError('restore stage DELETE mode unavailable')
            yield
        with patch.object(archive,'_restore_stage_connection',refuse):
            with self.assertRaisesRegex(ValueError,'DELETE mode unavailable'):
                self.restore()
        self.assertEqual(list(self.parent.iterdir()),[])

if __name__=='__main__':unittest.main()
