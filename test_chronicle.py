import unittest,json,hashlib
from unittest.mock import patch
from chronicle import project, verify
from fixture import Mock,T0,T1,T2
from adapters import Adapter
from evidence import Journal

class Chronicle(unittest.TestCase):
    def setUp(self):
        self.f=Mock();self.a=Adapter(self.f,101,'demo/project',page_size=2);self.j=Journal(':memory:')
        self.scopes=[('101',k) for k in ('repository','commit','pr','branch','release','run')]
        for _,k in self.scopes:self.j.sync(self.a,k,T0)
        self.f.advance()
        for _,k in self.scopes:self.j.sync(self.a,k,T1)
    def tearDown(self):self.j.close()
    def get(self,scopes=None,key=b'X'*32,lineage='synthetic-lineage'):
        return project(self.j.db,self.scopes if scopes is None else scopes,key=key,lineage=lineage)
    def records(self):return [json.loads(x) for x in self.get()[0].splitlines()]
    def test_readonly(self):
        old=self.j.snapshot();self.get();self.assertEqual(old,self.j.snapshot());self.assertFalse(self.j.db.in_transaction)
    def test_reproducible(self):self.assertEqual(self.get(),self.get(list(reversed(self.scopes))))
    def test_scope(self):self.assertEqual({x['kind'] for x in map(json.loads,self.get([('101','pr')])[0].splitlines())},{'pr'})
    def test_privacy(self):
        d,m=self.get();out=d+m
        for secret in [b'demo/project',b'"101"',b'refs/heads/',b'aaaaaaaaaa',b'edited old release',b'account_association',b'transport_receipts',b'synthetic-lineage',b'XXXXXXXX']:
            self.assertNotIn(secret,out)
    def test_key_separation(self):self.assertNotEqual(self.get(),self.get(key=b'Y'*32))
    def test_lineage_separation(self):self.assertNotEqual(self.get(),self.get(lineage='another'))
    def test_history(self):
        rec=self.records();self.assertEqual(len(rec),sum(len(self.j.history(*s)) for s in self.scopes));self.assertTrue(any(x['action']=='REVIEW_REQUIRED' for x in rec))
        index={x['id']:x for x in rec};self.assertEqual(len(index),len(rec))
        for x in rec:
            if x['previous']:self.assertEqual(index[x['previous']]['resource'],x['resource'])
    def test_manifest(self):
        d,m=self.get();m=json.loads(m);self.assertEqual(m['data_sha256'],hashlib.sha256(d).hexdigest());self.assertEqual(m['record_count'],len(d.splitlines()));self.assertEqual(len(m['coverage']),6);self.assertIn('NOT_LOSSLESS',m['limitations'])
        self.assertTrue(all(len(c['windows'])==2 for c in m['coverage']))
    def test_correction(self):
        seq=self.j.history('101','pr')[0]['seq'];self.j.correct(seq,'private-correction','private-approval','private-reason',T1)
        records=self.records();c=[r for r in records if r['type']=='correction'][0];self.assertIn(c['target'],{r['id'] for r in records});self.assertNotIn(b'private-reason',self.get()[0])
    def test_empty_scope(self):
        with self.assertRaises(ValueError):self.get([])
    def test_missing_scope(self):
        with self.assertRaises(ValueError):self.get([('999','pr')])
        self.assertFalse(self.j.db.in_transaction)
    def test_gap(self):
        self.j.db.execute("DELETE FROM coverage WHERE kind='pr' AND revision=1")
        with self.assertRaises(ValueError):self.get()
        self.assertFalse(self.j.db.in_transaction)
    def test_bad_timestamp(self):
        self.j.db.execute("UPDATE observations SET observed_at='private text' WHERE kind='pr'")
        with self.assertRaises(ValueError):self.get()
    def test_verified_removal(self):
        self.f.branches=[]
        b=self.a.collect(self.j,"branch",T2,full=True)
        b["removals"]=[{"id":"refs/heads/main","delivery_id":"test-1","source_at":T2,"evidence":{"ref":"synthetic-proof","verified":True}},{"id":"refs/heads/unknown","delivery_id":"test-2","source_at":T2,"evidence":{"ref":"synthetic-proof","verified":True}}]
        c=dict(self.j.coverage("101","branch")[-1],until=T2)
        self.j.apply_observed("101","branch",b,c)
        actions={x["action"] for x in self.records()}
        self.assertIn("REMOVED",actions);self.assertIn("REMOVAL_WITHOUT_PRIOR_OBSERVATION",actions)
    def test_short_key(self):
        with self.assertRaises(ValueError):self.get(key=b'x')
    def test_local_mode(self):
        data,manifest=project(self.j.db,self.scopes,mode='local')
        m=json.loads(manifest);self.assertEqual(m['mode'],'local');self.assertIsNone(m['lineage'])
        self.assertEqual({x['scope'] for x in m['coverage']},{f'repo:101:{k}' for _,k in self.scopes})
        for secret in [b'demo/project',b'refs/heads/',b'aaaaaaaaaa',b'edited old release',b'account_association',b'transport_receipts']:
            self.assertNotIn(secret,data+manifest)
        self.assertEqual((data,manifest),project(self.j.db,list(reversed(self.scopes)),mode='local'))
        records=[json.loads(x) for x in data.splitlines()];index={x['id']:x for x in records}
        for x in records:
            if x['previous']:self.assertEqual(index[x['previous']]['resource'],x['resource'])
    def test_explicit_mode(self):
        with self.assertRaises(ValueError):project(self.j.db,self.scopes)
        with self.assertRaises(ValueError):project(self.j.db,self.scopes,mode='local',key=b'X'*32)
        with self.assertRaises(ValueError):project(self.j.db,self.scopes,mode='unknown')
    def test_local_correction(self):
        seq=self.j.history('101','pr')[0]['seq'];self.j.correct(seq,'private-id','private-approval','private-reason',T1)
        d,m=project(self.j.db,self.scopes,mode='local');rec=list(map(json.loads,d.splitlines()))
        c=next(r for r in rec if r['type']=='correction');self.assertIn(c['target'],{r['id'] for r in rec})
        self.assertNotIn(b'private-',d+m)
    def test_verify_tampering(self):
        d,m=self.get();expected=hashlib.sha256(m).hexdigest()
        self.assertTrue(verify(d,m,expected_manifest_sha256=expected))
        for data,manifest,digest in [(d+b' ',m,expected),(d,m+b' ',expected),(d,m,'0'*64),(d,m,'é'*64)]:
            with self.assertRaises(ValueError):verify(data,manifest,expected_manifest_sha256=digest)
    def test_verify_recomputed_body(self):
        d,m=self.get();expected=hashlib.sha256(m).hexdigest();d+=b'{}\n';v=json.loads(m);v['data_sha256']=hashlib.sha256(d).hexdigest();v['record_count']+=1
        with self.assertRaises(ValueError):verify(d,json.dumps(v).encode(),expected_manifest_sha256=expected)
    def test_bounds(self):
        for field in ['MAX_RECORDS','MAX_BYTES']:
            with patch('chronicle.'+field,1):
                with self.assertRaises(ValueError):self.get()
            self.assertFalse(self.j.db.in_transaction)
    def test_broken_chain(self):
        seq=self.j.db.execute("SELECT seq FROM observations WHERE previous_seq IS NOT NULL LIMIT 1").fetchone()[0]
        self.j.db.execute('UPDATE observations SET previous_seq=NULL WHERE seq=?',(seq,))
        with self.assertRaises(ValueError):self.get()
        self.assertFalse(self.j.db.in_transaction)
    def test_transaction_refused(self):
        self.j.db.execute('BEGIN')
        try:
            with self.assertRaises(ValueError):self.get()
            self.assertTrue(self.j.db.in_transaction)
        finally:self.j.db.execute('ROLLBACK')
    def test_scope_invalid(self):
        for repo in ['0','01','１２３','private-token']:
            with self.assertRaises(ValueError):self.get([(repo,'pr')])
if __name__=='__main__':unittest.main()

