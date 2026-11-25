import hashlib, json, unittest, tempfile, subprocess, sys
from pathlib import Path
from contextlib import closing
from consumer import load_snapshot
from chronicle import project, encode
from private_archive import export_private, restore_to_directory
from fixture import Mock, T0, T1, T2
from adapters import Adapter
from evidence import Journal


def sha(b): return hashlib.sha256(b).hexdigest()


class Consumer(unittest.TestCase):
    def setUp(self):
        self.j = Journal(':memory:', overlap=600); self.addCleanup(self.j.close)
        self.f = Mock(); self.a = Adapter(self.f, 101, 'demo/project', page_size=2)
        self.scopes = [('101', k) for k in ('repository','commit','pr','branch','release','run')]
        for _, k in self.scopes: self.j.sync(self.a, k, T0)
        self.f.advance()
        for _, k in self.scopes: self.j.sync(self.a, k, T1)
        seq = self.j.history('101','pr')[0]['seq']; self.j.correct(seq,'private-id','private-approval','private-reason',T1)

    def export(self, mode='local'):
        args = {} if mode == 'local' else dict(key=b'x'*32, lineage='fixture')
        return project(self.j.db, self.scopes, mode=mode, **args)

    def load(self, d, m): return load_snapshot(d, m, trusted_manifest_sha256=sha(m))

    def alter(self, edit, mode='local'):
        d, m = self.export(mode); rows = list(map(json.loads,d.splitlines())); meta = json.loads(m)
        edit(rows,meta); d = b''.join(encode(r)+b'\n' for r in rows); meta['record_count']=len(rows); meta['data_sha256']=sha(d)
        return d,encode(meta)+b'\n'

    def test_both_modes(self):
        for mode in ('local','pseudonymous'):
            d,m=self.export(mode); meta,rows=self.load(d,m)
            self.assertEqual(meta['mode'],mode); self.assertEqual(len(rows),meta['record_count']); self.assertEqual(list(rows),list(map(json.loads,d.splitlines())))
            self.assertEqual(len(meta['coverage']),6); self.assertIn('NOT_EXHAUSTIVE_HISTORY',meta['limitations'])

    def test_separate_process(self):
        d,m=self.export(); src=Path(__file__).with_name('consumer.py')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'consumer.py').write_bytes(src.read_bytes()); (p/'events').write_bytes(d); (p/'manifest').write_bytes(m)
            script="from consumer import load_snapshot; from pathlib import Path; import sys; m,r=load_snapshot(Path('events').read_bytes(),Path('manifest').read_bytes(),trusted_manifest_sha256=sys.argv[1]); print(len(r))"
            result=subprocess.check_output([sys.executable,'-B','-c',script,sha(m)],cwd=p,text=True)
            self.assertEqual(int(result),json.loads(m)['record_count'])

    def test_untrusted_digest(self):
        d,m=self.export()
        with self.assertRaises(ValueError):load_snapshot(d,m,trusted_manifest_sha256='0'*64)

    def test_body_tamper(self):
        d,m=self.export()
        with self.assertRaises(ValueError):self.load(d+b' ',m)

    def test_private_archive_refused(self):
        d,m=export_private(self.j,confirm_private=True)
        with self.assertRaises(ValueError):self.load(d,m)

    def test_extra_field(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:r[0].update(payload='private')))

    def test_unknown_version(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:m.update(schema='chronicle-projection/9.0')))

    def test_missing_coverage(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:m['coverage'][0]['windows'].pop()))

    def test_unknown_scope(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:r[0].update(scope='repo:999:pr')))

    def test_duplicate(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:r.append(r[0])))

    def test_chain(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:next(x for x in r if x.get('previous')).update(previous=None)))

    def test_correction_target(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:next(x for x in r if x['type']=='correction').update(target='observation:999999')))

    def test_scope_id_privacy(self):
        with self.assertRaises(ValueError):self.load(*self.alter(lambda r,m:r[0].update(id='private-name'),mode='pseudonymous'))

    def test_restore_and_resume(self):
        d,m=export_private(self.j,confirm_private=True)
        with tempfile.TemporaryDirectory() as tmp:
            path=restore_to_directory(d,m,trusted_manifest_sha256=sha(m),destination=Path(tmp)/'restore',source_root=Path(__file__).parent)
            with closing(Journal(path,source_root=Path(__file__).parent,overlap=600)) as restored:
                self.assertEqual(restored.snapshot(),self.j.snapshot())
                for _,k in self.scopes: restored.sync(self.a,k,T2); self.j.sync(self.a,k,T2)
                args=dict(mode='local'); self.assertEqual(project(restored.db,self.scopes,**args),self.export())
                self.load(*self.export())

if __name__=='__main__':unittest.main()
