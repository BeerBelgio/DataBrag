"""Isolated test fixtures. No GitHub/mutation or production data."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import patrimony_provider as p

POLICY=Path(__file__).resolve().parent/'policy.json'
PIN=p.sha(POLICY.read_bytes())
CLOC=os.environ.get('PATRIMONY_TEST_CLOC')

def commit(root, files):
    if not (root/'.git').is_dir():
        root.mkdir(exist_ok=True)
        p.git(root,'init','-q','-b','main')
        p.git(root,'config','user.name','Fixture')
        p.git(root,'config','user.email','fixture@example.invalid')
    for name,value in files.items():
        dest=root/name
        if value is None: dest.unlink()
        else:
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(value)
    p.git(root,'add','-A')
    p.git(root,'commit','-qm','fixture')
    return p.git(root,'rev-parse','HEAD').decode().strip()

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLOC: raise RuntimeError('PATRIMONY_TEST_CLOC required (exact pinned official release bytes)')
        cls.policy=p.read_policy(POLICY,PIN);cls.measure=staticmethod(p.cloc_engine(CLOC))
        cls.tmp=tempfile.TemporaryDirectory()
        cls.roots={};cls.heads={}
        cls.shared=b'# shared comment\n\nx=1\n'
        for i,r in enumerate(cls.policy['scope']):
            rid=r['id'];root=Path(cls.tmp.name)/rid
            files={'README.md':b'fixture document\n'}
            if i==0: files.update({'main.py':cls.shared,'other.py':b'y=2\nz=3\n','vendor/x.py':b'never=1\n','empty.py':b' \n','data.json':b'{}','binary.py':b'\0\x01','PATRIMONY-REPORT.md':b'not counted','SHA256SUMS.txt':b'not a document','runner.log.txt':b'not a document','Dockerfile':b'FROM scratch\n'})
            if i==1: files.update({'copy.py':cls.shared,'other.md':b'other doc\n'})
            if rid=='1472046653': files['REVIEW.html']=b'<p>excluded</p>'
            if rid=='1420481523': files['private.py']=b'private=1\n'
            cls.roots[rid]=root;cls.heads[rid]=commit(root,files)
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def scan(self,heads=None,measure=None):
        return p.scan(self.policy,PIN,heads or self.heads,self.roots,measure or self.measure,fixture=True)

    def test_profile_only_report_stability(self):
        rid = '1432354652'
        for other, path in [(rid,'docs/ABOUT-GARDEN.md'),(rid,'about-garden.md'),
                            ('1478953693','ABOUT-GARDEN.md')]:
            self.assertEqual(p.classify(other,path),'documentation')
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            policy = dict(self.policy, scope=[{'id':rid}])
            def update(value):
                head = commit(root, {'README.md':b'profile', 'ABOUT-GARDEN.md':value})
                return p.scan(policy,PIN,{rid:head},{rid:root},lambda rows: [],fixture=True)
            a, b = update(b'first'), update(b'LOC 98,556 and a different length')
            self.assertNotEqual(a['head_vector'],b['head_vector'])
            self.assertEqual(a['excluded'][rid]['generated_report'],1)
            self.assertEqual(a['metrics']['DOCS'],1)
            for k in ('rows','metrics','detail'):
                self.assertEqual(a[k],b[k])

    def test_exact_census_and_replay(self):
        a=self.scan();b=self.scan()
        self.assertEqual(p.canonical(a),p.canonical(b))
        self.assertEqual(a['metrics'],{'SOURCE FILES':4,'LOC':5,'DOCS':2})
        self.assertEqual(a['detail']['source']['files'],5)
        self.assertEqual(a['detail']['source']['loc_total'],6)
        self.assertEqual(a['detail']['documentation']['files'],10)
        self.assertEqual(a['status'],'FIXTURE_NO_AUTHORITY')
        self.assertEqual(a['excluded']['1366402920']['third_party'],1)
        self.assertEqual(a['excluded']['1472046653']['standalone_review_probe'],1)
        self.assertEqual(a['excluded']['1366402920']['generated_report'],1)
        self.assertEqual(a['excluded']['1366402920']['machine_evidence'],2)

    def test_true_decrease_and_increase(self):
        rid='1366402920'; root=self.roots[rid]
        # Independent checkout from immutable fixture anchor in temporary local repo.
        with tempfile.TemporaryDirectory() as tmp:
            dst=Path(tmp)/'copy'
            p.run(['git','clone','-q','--',str(root),str(dst)])
            p.git(dst,'config','user.name','Fixture');p.git(dst,'config','user.email','fixture@example.invalid')
            reduced=commit(dst,{'other.py':None})
            roots=dict(self.roots,**{rid:dst});heads=dict(self.heads,**{rid:reduced})
            a=p.scan(self.policy,PIN,heads,roots,self.measure,fixture=True)
            self.assertEqual(a['metrics'],{'SOURCE FILES':3,'LOC':3,'DOCS':2})
            increased=commit(dst,{'new.py':b'q=1\nr=2\ns=3\n','new.md':b'new docs\n'})
            heads[rid]=increased
            a=p.scan(self.policy,PIN,heads,roots,self.measure,fixture=True)
            self.assertEqual(a['metrics'],{'SOURCE FILES':4,'LOC':6,'DOCS':3})

    def test_positive_zero(self):
        rid='1366402920'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'zero';head=commit(root,{'a.json':b'{}'})
            policy=copy.deepcopy(self.policy);policy['scope']=[r for r in policy['scope'] if r['id']==rid]
            a=p.scan(policy,PIN,{rid:head},{rid:root},self.measure,fixture=True)
            self.assertEqual(a['metrics'],{'SOURCE FILES':0,'LOC':0,'DOCS':0})

    def test_incomplete_scope_holds(self):
        heads=dict(self.heads);heads.pop('1420481523')
        with self.assertRaises(p.Hold): self.scan(heads)

    def test_incomplete_cloc_holds(self):
        with self.assertRaises(p.Hold): self.scan(measure=lambda rows:[])

    def test_conflicting_duplicate_counts_hold(self):
        def fake(rows):
            out=self.measure(rows)
            out[-1]=dict(out[-1],code=out[-1]['code']+10)
            dup=[i for i,r in enumerate(rows) if r['sha256']==p.sha(self.shared)]
            out[dup[1]]=dict(out[dup[1]],code=99)
            return out
        with self.assertRaises(p.Hold): self.scan(measure=fake)

    def test_policy_pin_and_custody_exclusion(self):
        with self.assertRaises(p.Hold): p.read_policy(POLICY,'0'*64)
        self.assertNotIn('1494780982',{r['id'] for r in self.policy['scope']})
        self.assertIn('1420481523',{r['id'] for r in self.policy['scope']})
        tampered=copy.deepcopy(self.policy);tampered['scope'].append({'id':'1494780982','repo':'BeerBelgio/mc01-rb-pilot-custody','branch':'main'})
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'policy';f.write_bytes(p.canonical(tampered))
            with self.assertRaises(p.Hold): p.read_policy(f,p.sha(f.read_bytes()))

    def test_tool_pin_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'tool';path.write_text('fake')
            with self.assertRaises(p.Hold): p.cloc_engine(path)
            output=Path(tmp)/'private.json';p.write_private(output,{'private':True})
            self.assertEqual(output.stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError): p.write_private(output,{'changed':True})

    def test_reader_split_and_private_locator(self):
        names={r['repo']:r for r in self.policy['scope'] if r['repo'] is not None}
        private='BeerBelgio/fixture-private'
        calls=[]
        def fake_api(path,public=False):
            calls.append((path,public))
            if path=='repositories/1420481523':
                self.assertFalse(public)
                return {'id':1420481523,'full_name':private,'private':True,'default_branch':'main'}
            if path.startswith('repos/') and '/git/ref/heads/' in path:
                name=path.removeprefix('repos/').split('/git/ref/heads/')[0]
                self.assertEqual(public,name!=private)
                rid='1420481523' if name==private else names[name]['id']
                return {'ref':'refs/heads/main','object':{'type':'commit','sha':self.heads[rid]}}
            name=path.removeprefix('repos/')
            self.assertTrue(public)
            return {'id':int(names[name]['id']),'full_name':name,'private':False,'default_branch':'main'}
        with patch.object(p,'api',side_effect=fake_api):
            h,l=p.live_vector(self.policy,True)
        self.assertEqual(h,self.heads);self.assertEqual(l['1420481523'],private)
        self.assertEqual(len([c for c in calls if not c[1]]),2)
        self.assertEqual(len([c for c in calls if c[1]]),16)

    def test_acquisition_move_holds(self):
        with patch.object(p,'live_vector',side_effect=[(self.heads,{r['id']:r['repo'] or 'BeerBelgio/fixture-private' for r in self.policy['scope']}),(dict(self.heads,**{'1366402920':'f'*40}),{r['id']:r['repo'] or 'BeerBelgio/fixture-private' for r in self.policy['scope']})]), patch.object(p,'run') as command, patch.object(p,'git',side_effect=[x.encode() for x in self.heads.values()]), patch.object(p,'scan',return_value={'candidate':True}), patch.dict(os.environ,{'GH_TOKEN':'fixture'}):
            command.return_value=b''
            with self.assertRaises(p.Hold): p.acquire(self.policy,PIN,self.measure)

if __name__=='__main__': unittest.main()
