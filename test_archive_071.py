"""Explicit version-marker compatibility; synthetic archive, no real data."""
import json, tempfile, unittest
from contextlib import closing
from pathlib import Path
import private_archive as a
from evidence import Journal
from fixture import Mock,T0,T1
from adapters import Adapter
class Archive080Marker(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.addCleanup(self.j.close)
        self.j.sync(Adapter(Mock(),101,'demo/project',page_size=2),'repository',T0)
        self.data,self.current=a.export_private(self.j,confirm_private=True)
        m=json.loads(self.current);self.assertEqual(m['engine_version'],'0.8.0');m['engine_version']='0.7.0';self.old=a.enc(m)+b'\n'
    def test_read_070_reexport_080(self):
        with closing(a.restore_private(self.data,self.old,trusted_manifest_sha256=a.sha(self.old))) as j:
            self.assertEqual(a.export_private(j,confirm_private=True),(self.data,self.current))
    def test_disk_read_070_receipt_preserved_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=a.restore_to_directory(self.data,self.old,trusted_manifest_sha256=a.sha(self.old),destination=Path(tmp)/'restored',source_root=Path(__file__).resolve().parent)
            self.assertEqual((p.parent/'restore-manifest.json').read_bytes(),self.old)
            with closing(Journal(p,source_root=Path(__file__).resolve().parent)) as j:
                self.assertEqual(a.export_private(j,confirm_private=True),(self.data,self.current))
                before=j.checkpoint('101','repository')['revision']
                j.sync(Adapter(Mock(),101,'demo/project',page_size=2),'repository',T1)
                self.assertEqual(j.checkpoint('101','repository')['revision'],before+1)
                self.assertEqual(json.loads(a.export_private(j,confirm_private=True)[1])['engine_version'],'0.8.0')
if __name__=='__main__':unittest.main()
