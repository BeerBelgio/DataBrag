import unittest, json, hashlib, tempfile, stat
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from private_archive import export_private, restore_private, restore_to_directory, sha, enc
from chronicle import project
from fixture import Mock,T0,T1,T2
from adapters import Adapter
from evidence import Journal

class Archive(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:',overlap=600);self.addCleanup(self.j.close)
        self.f=Mock();self.a=Adapter(self.f,101,'demo/project',page_size=2)
        self.kinds=('repository','commit','pr','branch','release','run')
        for k in self.kinds:self.j.sync(self.a,k,T0)
        self.f.advance()
        for k in self.kinds:self.j.sync(self.a,k,T1)
        seq=self.j.history('101','pr')[0]['seq'];self.j.approve(seq,'fixture-approval',{'approved':True});self.j.correct(seq,'fixture-correction','fixture-approval','private explanation',T1)
    def export(self):return export_private(self.j,confirm_private=True)
    def restore(self,d,m):
        j=restore_private(d,m,trusted_manifest_sha256=sha(m));self.addCleanup(j.close);return j
    def rewrite(self,d,m,fn):
        rows=[json.loads(l) for l in d.splitlines()];fn(rows);d=b''.join(enc(r)+b'\n' for r in rows);meta=json.loads(m);meta['data_sha256']=sha(d);meta['data_bytes']=len(d);return d,enc(meta)+b'\n'
    def test_roundtrip(self):
        before=self.j.snapshot();d,m=self.export();j=self.restore(d,m);self.assertEqual(before,j.snapshot());self.assertEqual(self.j.snapshot(),before);self.assertEqual(j.overlap,600);self.assertEqual(export_private(j,confirm_private=True),(d,m))
    def test_resume(self):
        j=self.restore(*self.export());
        for k in self.kinds:self.j.sync(self.a,k,T2);j.sync(self.a,k,T2)
        self.assertEqual(self.j.snapshot(),j.snapshot())
    def test_projection_equivalence(self):
        j=self.restore(*self.export());args=dict(key=b'x'*32,lineage='fixture');scopes=[('101',k) for k in self.kinds];self.assertEqual(project(j.db,scopes,**args),project(self.j.db,scopes,**args))
    def test_private_content(self):
        d,m=self.export();self.assertIn(b'demo/project',d);self.assertIn(b'private explanation',d);self.assertEqual(json.loads(m)['visibility'],'PRIVATE')
    def test_explicit(self):
        with self.assertRaises(ValueError):export_private(self.j)
    def test_untrusted_manifest(self):
        d,m=self.export()
        with self.assertRaises(ValueError):restore_private(d,m,trusted_manifest_sha256='0'*64)
    def test_tamper(self):
        d,m=self.export()
        with self.assertRaises(ValueError):self.restore(d+b'\n',m)
    def test_truncation(self):
        d,m=self.export()
        with self.assertRaises(ValueError):self.restore(d[:-1],m)
    def test_bad_table_even_with_new_digest(self):
        d,m=self.rewrite(*self.export(),lambda r:r[0].update(table='unexpected'))
        with self.assertRaises(ValueError):self.restore(d,m)
    def test_chain(self):
        def edit(rows):next(r for r in rows if r['table']=='observations')['row'][-1]=999
        d,m=self.rewrite(*self.export(),edit)
        with self.assertRaises(ValueError):self.restore(d,m)
    def test_evidence_fingerprint(self):
        def edit(rows):next(r for r in rows if r['table']=='evidence_log')['row'][-1]='{}'
        d,m=self.rewrite(*self.export(),edit)
        with self.assertRaises(ValueError):self.restore(d,m)
    def test_gap(self):
        self.j.db.execute("DELETE FROM coverage WHERE kind='pr' AND revision=1")
        with self.assertRaises(ValueError):self.export()
        self.assertFalse(self.j.db.in_transaction)
    def test_unknown_schema(self):
        self.j.db.execute('CREATE TABLE extra(x)')
        with self.assertRaises(ValueError):self.export()
    def test_empty(self):
        j=Journal(':memory:');self.addCleanup(j.close);d,m=export_private(j,confirm_private=True);self.assertEqual(d,b'');self.assertEqual(self.restore(d,m).snapshot(),j.snapshot())
    def disk(self,d=None,m=None,*,name='restored',root=None,parent=None,expected=None):
        if d is None:d,m=self.export()
        if parent is None:
            tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);parent=Path(tmp.name)
        if root is None:root=Path(__file__).parent
        return restore_to_directory(d,m,trusted_manifest_sha256=sha(m) if expected is None else expected,destination=parent/name,source_root=root)
    def test_disk_roundtrip_reopen_resume(self):
        d,m=self.export();before=self.j.snapshot();p=self.disk(d,m)
        self.assertEqual(stat.S_IMODE(p.parent.stat().st_mode),0o700)
        self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
        receipt=p.parent/'restore-manifest.json';self.assertEqual(receipt.read_bytes(),m)
        self.assertEqual(stat.S_IMODE(receipt.stat().st_mode),0o600)
        self.assertFalse((p.parent/'.restore-incomplete.sqlite').exists())
        self.assertEqual(self.j.snapshot(),before)
        with closing(Journal(p,source_root=Path(__file__).parent,overlap=json.loads(m)['overlap'])) as j:
            self.assertEqual(export_private(j,confirm_private=True),(d,m))
            self.assertEqual(j.snapshot(),before)
            for k in self.kinds:self.j.sync(self.a,k,T2);j.sync(self.a,k,T2)
            self.assertEqual(j.snapshot(),self.j.snapshot())
            scopes=[('101',k) for k in self.kinds]
            self.assertEqual(project(j.db,scopes,mode='local'),project(self.j.db,scopes,mode='local'))
        with closing(Journal(p,source_root=Path(__file__).parent,overlap=600)) as j:
            self.assertEqual(j.snapshot(),self.j.snapshot())
    def test_disk_existing_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'restored';p.mkdir();marker=p/'keep';marker.write_text('unchanged')
            with self.assertRaises(ValueError):self.disk(parent=Path(tmp))
            self.assertEqual(list(p.iterdir()),[marker]);self.assertEqual(marker.read_text(),'unchanged')
    def test_disk_existing_file_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);p=parent/'restored';p.write_text('unchanged')
            with self.assertRaises(ValueError):self.disk(parent=parent)
            self.assertEqual(p.read_text(),'unchanged');p.unlink();p.symlink_to(parent/'missing')
            with self.assertRaises(ValueError):self.disk(parent=parent)
            self.assertTrue(p.is_symlink())
    def test_disk_outside_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):self.disk(parent=Path(tmp),root=Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_disk_private_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);parent.chmod(0o755)
            with self.assertRaises(ValueError):self.disk(parent=parent)
            self.assertEqual(list(parent.iterdir()),[])
    def test_disk_bad_archive_no_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            d,m=self.export()
            with self.assertRaises(ValueError):self.disk(d+b' ',m,parent=Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_disk_failure_cleanup(self):
        before=self.j.snapshot()
        with tempfile.TemporaryDirectory() as tmp,patch('private_archive.os.rename',side_effect=OSError('injected')):
            with self.assertRaises(OSError):self.disk(parent=Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()),[])
        self.assertEqual(self.j.snapshot(),before)
    def test_disk_empty(self):
        with closing(Journal(':memory:')) as empty:
            d,m=export_private(empty,confirm_private=True);p=self.disk(d,m)
            with closing(Journal(p,source_root=Path(__file__).parent)) as j:self.assertEqual(j.snapshot(),empty.snapshot())
    def test_limits(self):
        for field in ('LIMIT','MAX_ROWS'):
            with patch('private_archive.'+field,1):
                with self.assertRaises(ValueError):self.export()
            self.assertFalse(self.j.db.in_transaction)
    def test_disk_trusted_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):self.disk(parent=Path(tmp),expected='0'*64)
            self.assertEqual(list(Path(tmp).iterdir()),[])
if __name__=='__main__':unittest.main()

