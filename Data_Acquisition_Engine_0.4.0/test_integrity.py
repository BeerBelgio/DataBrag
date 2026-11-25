import unittest, json, tempfile, os
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch, Mock as Magic
from transport import Rest,Wire
from evidence import Journal
from details import Details
from adapters import Adapter,Response
from fixture import *
from memory import Blocked, Memory
from test_adapters import KINDS,semantic

def wire(body,status=200,**headers):
    return Wire(status,{'Content-Type':'application/json',**headers},json.dumps(body).encode())
def rest(exchange,**kwargs):return Rest(['demo/project'],budget=kwargs.pop('budget',100),api_version='2022-11-28',exchange=exchange,**kwargs)
def fixture_exchange(f):
    def exchange(target,headers):
        u=urlsplit(target);q={k:int(v[0]) if k in ('page','per_page') else v[0] for k,v in parse_qs(u.query).items()};r=f.get(u.path,q);return wire(r.body,r.status,Link=r.link)
    return exchange

class TransportTests(unittest.TestCase):
    def test_actual_get_through_offline_wire(self):
        f=Mock();t=rest(fixture_exchange(f));a=Adapter(t,101,'demo/project',2);j=Journal(':memory:');self.addCleanup(j.close)
        for k in KINDS:j.sync(a,k,T0)
        self.assertEqual(t.requests,len(f.calls));self.assertTrue(all(x['status']==200 and len(x['sha256'])==64 for x in t.receipts))
    def test_live_requires_explicit_token_provider(self):
        for kw in ({},{'live':True},{'exchange':lambda *_:None,'token':lambda:'secret'}):
            with self.assertRaises(Blocked):Rest(['demo/project'],budget=2,api_version='2022-11-28',**kw)
    def test_host_path_and_scope(self):
        t=rest(lambda *_:wire({}));
        for p in ('https://evil.test','/repos/other/project','/repos/demo/project/../x','/repos/demo/project/pulls?x=1','/repos/demo/project/issues','/repos/demo/project/%2e%2e','/repos/demo/project/commits/abcdef'):
            with self.assertRaises(Blocked):t.get(p,{})
        self.assertEqual(t.requests,0)
    def test_query_injection(self):
        t=rest(lambda *_:wire({}));
        for q in ({'token':'hidden'},{'page':True},{'per_page':101},{'sha':'main'},{'state':'open'}):
            with self.assertRaises(Blocked):t.get(BASE+'/commits',q)
        self.assertEqual(t.requests,0)
    def test_budget(self):
        t=rest(lambda *_:wire({}),budget=1);t.get(BASE,{})
        with self.assertRaises(Blocked):t.get(BASE,{})
        self.assertEqual(t.requests,1)
    def test_http_failure_no_retry_no_secret(self):
        for status in (301,302,304,401,403,404,429,500):
            t=rest(lambda *_:wire({'message':'private-body'},status,Location='https://evil.test'))
            with self.assertRaisesRegex(Blocked,'session stopped'):t.get(BASE,{})
            with self.assertRaises(Blocked):t.get(BASE,{})
            self.assertEqual(t.requests,1);self.assertNotIn('private-body',str(t.receipts))
    def test_malformed_wire(self):
        for w in (Wire(200,{'Content-Type':'text/html'},b'{}'),Wire(200,{'Content-Type':'application/json'},b'{'),Wire(200,{'Content-Type':'application/json'},b'{"a":1,"a":2}'),Wire(200,{'Content-Type':'application/json'},b'NaN'),Wire(200,{'Content-Type':'application/json','Content-Length':'9'},b'{}')):
            t=rest(lambda *_:w)
            with self.assertRaises(Blocked):t.get(BASE,{})
    def test_quota_floor_and_retry_after(self):
        for h in ({'X-RateLimit-Remaining':'999'},{'X-RateLimit-Limit':'10000','X-RateLimit-Remaining':'1999'},{'Retry-After':'30'}):
            t=rest(lambda *_:wire({},**h));
            with self.assertRaises(Blocked):t.get(BASE,{})
    def test_body_cap(self):
        t=rest(lambda *_:wire({'x':'a'*100}),max_bytes=20)
        with self.assertRaises(Blocked):t.get(BASE,{})
    def test_timeout_sanitized(self):
        def fail(*_):raise OSError('private-content')
        t=rest(fail)
        with self.assertRaises(Blocked) as c:t.get(BASE,{})
        self.assertNotIn('private-content',str(c.exception))
    def test_https_boundary_no_socket(self):
        with patch('transport.http.client.HTTPSConnection') as conn:
            r=conn.return_value.getresponse.return_value;r.status=200;r.getheaders.return_value=[('Content-Type','application/json'),('X-RateLimit-Remaining','4999'),('X-RateLimit-Limit','5000')];r.read.return_value=b'{}'
            t=Rest(['demo/project'],budget=2,api_version='2022-11-28',live=True,token=lambda:'synthetic-token');t.get(BASE,{})
            self.assertEqual(conn.call_args.args,('api.github.com',443));self.assertEqual(conn.return_value.request.call_args.args,('GET',BASE));self.assertEqual(conn.return_value.request.call_args.kwargs['headers']['Authorization'],'Bearer synthetic-token');conn.return_value.close.assert_called_once()

class EvidenceTests(unittest.TestCase):
    def setUp(self):self.j=Journal(':memory:');self.addCleanup(self.j.close);self.f=Mock();self.a=Adapter(self.f,101,'demo/project',2)
    def sync(self,k,t=T0,**kw):return self.j.sync(self.a,k,t,**kw)
    def test_coverage_not_exhaustive(self):
        self.sync('pr');self.sync('pr',T1);c=self.j.coverage('101','pr')[-1];self.assertEqual(c['scope'],'UPDATED_WINDOW');self.assertIn('LATE_OUTSIDE_WINDOW',c['gaps']);self.assertEqual(c['quality'],'OBSERVED_NOT_EXHAUSTIVE_HISTORY')
    def test_late_reconciliation(self):
        self.sync('pr');self.sync('pr',T1);self.f.prs.append(pr(3,'2026-11-24T10:01:00Z'));self.sync('pr',T2);self.assertNotIn('3',self.j.view('101','pr')['present_ids']);self.sync('pr',T2,full=True);self.assertIn('3',self.j.view('101','pr')['present_ids']);self.assertIn('BETWEEN_POLLS',self.j.coverage('101','pr')[-1]['gaps'])
    def test_atomic_coverage_failure(self):
        self.sync('commit');before=self.j.snapshot();cov=self.j.coverage('101','commit');self.f.advance()
        with self.assertRaises(Blocked):self.sync('commit',T1,fault=True)
        self.assertEqual(self.j.snapshot(),before);self.assertEqual(self.j.coverage('101','commit'),cov);self.assertEqual(self.j.evidence('101','commit',C,'account_association'),[])
    def test_identity_refresh_and_dedup(self):
        self.sync('commit');old=self.j.history('101','commit');c=deepcopy(self.f.commits[0]);c['author']=dict(USER,id=99,login='other');self.f.hook=lambda f,p,q:Response(200,c) if p==BASE+'/commits/'+B else None
        self.j.refresh_commit(self.a,B,T1);self.j.refresh_commit(self.a,B,T2);es=self.j.evidence('101','commit',B,'account_association');self.assertEqual(len(es),2);self.assertEqual(json.loads(es[1]['record'])['author']['id'],99);self.assertEqual(self.j.history('101','commit'),old)
    def test_identity_null_not_delete(self):
        self.sync('commit');c=deepcopy(self.f.commits[0]);c['author']=None;self.f.hook=lambda f,p,q:Response(200,c) if p==BASE+'/commits/'+B else None;self.j.refresh_commit(self.a,B,T1);self.assertIsNone(json.loads(self.j.evidence('101','commit',B,'account_association')[-1]['record'])['author']);self.assertIn(B,self.j.view('101','commit')['present_ids'])
    def test_identity_immutable_drift(self):
        self.sync('commit');c=deepcopy(self.f.commits[0]);c['commit']['message']='changed';self.f.hook=lambda f,p,q:Response(200,c) if p==BASE+'/commits/'+B else None
        with self.assertRaises(Blocked):self.j.refresh_commit(self.a,B,T1)
        self.assertEqual(len(self.j.evidence('101','commit',B,'account_association')),1)
    def test_same_time_conflict(self):
        self.sync('commit');c=deepcopy(self.f.commits[0]);c['author']=None;self.f.hook=lambda f,p,q:Response(200,c) if p==BASE+'/commits/'+B else None
        with self.assertRaises(Blocked):self.j.refresh_commit(self.a,B,T0)
    def test_all_six_full_delta_with_journal(self):
        other=Journal(':memory:');self.addCleanup(other.close);f2=Mock();b=Adapter(f2,101,'demo/project',2)
        for k in KINDS:self.sync(k);other.sync(b,k,T0,full=True)
        self.f.advance();f2.advance()
        for k in KINDS:self.sync(k,T1);other.sync(b,k,T1,full=True);self.assertEqual(semantic(self.j,k),semantic(other,k),k)
    def test_private_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)/'source';r.mkdir();p=Path(tmp)/'state';p.mkdir(mode=0o700)
            with self.assertRaises(Blocked):Journal(r/'state.db',source_root=r)
            j=Journal(p/'state.db',source_root=r);j.close();self.assertEqual(os.stat(p/'state.db').st_mode&0o777,0o600)
            (p/'link.db').symlink_to(p/'state.db')
            with self.assertRaises(Blocked):Journal(p/'link.db',source_root=r)
    def test_no_implicit_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)/'source';r.mkdir();p=Path(tmp)/'state';p.mkdir(mode=0o700);db=p/'old.db';m=Memory(db);m.close();db.chmod(0o600)
            with self.assertRaisesRegex(Blocked,'explicit migration'):Journal(db,source_root=r)
    def test_transport_receipts_atomic(self):
        a=Adapter(rest(fixture_exchange(self.f)),101,'demo/project',2);self.j.sync(a,'commit',T0);c=self.j.coverage('101','commit')[-1];self.assertEqual(len(c['transport_receipts']),a.transport.requests);self.assertTrue(all('sha256' in x and 'request_sha256' in x for x in c['transport_receipts']))
        self.f.advance();before=self.j.snapshot()
        with self.assertRaises(Blocked):self.j.sync(a,'commit',T1,fault=True)
        self.assertEqual(self.j.snapshot(),before)
    def test_private_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)/'source';r.mkdir();p=Path(tmp)/'state';p.mkdir(mode=0o700);j=Journal(p/'state.db',source_root=r);j.sync(self.a,'commit',T0);expected=j.evidence('101','commit',B,'account_association');j.close();j=Journal(p/'state.db',source_root=r);self.assertEqual(j.evidence('101','commit',B,'account_association'),expected);j.close()
    def test_commit_details(self):
        self.sync('commit');c=deepcopy(self.f.commits[0]);c['commit']['verification']={'verified':True,'reason':'valid'};c['files']=[{'filename':'test.py','status':'modified'}];self.f.hook=lambda f,p,q:Response(200,c) if p==BASE+'/commits/'+B else None
        d=Details(self.j,self.a).commit(B,T1);self.assertEqual(d['files'][0]['filename'],'test.py');self.assertIn('NOT_AUTHENTICATED',d['quality'])
        c['files']*=300
        with self.assertRaises(Blocked):Details(self.j,self.a).commit(B,T2)
    def test_pr_details_and_truncation(self):
        self.sync('pr');p=deepcopy(self.f.prs[0]);p.update(commits=1,changed_files=1,merged_by=None,merged=False);p['base']['sha']=A
        data={BASE+'/pulls/1':p,BASE+'/pulls/1/commits':[{'sha':B}],BASE+'/pulls/1/files':[{'filename':'test.py','status':'modified'}]};self.f.hook=lambda f,path,q:Response(200,data[path]) if path in data else None
        d=Details(self.j,self.a).pull('1',T1);self.assertEqual(d['commits'],[B]);p['changed_files']=2
        with self.assertRaises(Blocked):Details(self.j,self.a).pull('1',T2)
    def test_tag_peel_not_publication(self):
        self.sync('release');tag='f'*40;data={BASE+'/releases/1':self.f.releases[0],BASE+'/git/ref/tags/v1':{'ref':'refs/tags/v1','object':{'sha':tag,'type':'tag'}},BASE+'/git/tags/'+tag:{'sha':tag,'object':{'sha':B,'type':'commit'}}};self.f.hook=lambda f,p,q:Response(200,data[p]) if p in data else None
        d=Details(self.j,self.a).release_tag('1',T1);self.assertEqual(d['peeled_commit'],B);self.assertIn('NOT_ORIGINAL_PUBLICATION',d['quality']);data[BASE+'/git/tags/'+tag]['object']['sha']=C;d2=Details(self.j,self.a).release_tag('1',T2);self.assertEqual(d2['peeled_commit'],C);self.assertEqual(len(self.j.evidence('101','release','1','release_tag')),2)
    def test_404_never_removal(self):
        self.sync('repository');old=self.j.snapshot();self.f.hook=lambda *_:Response(404,{})
        with self.assertRaises(Blocked):self.sync('repository',T1)
        self.assertEqual(old,self.j.snapshot())
if __name__=='__main__':unittest.main()
