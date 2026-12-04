import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fc08_admission import (POLICY, CATALOG, KINDS, HISTORICAL, DES_REGISTRY_CANDIDATE,
                            ReadOnlyPilot, inputs, admission, acquire_once)
from fc08_github_writer import trial, REF
from operational_snapshot import _collect_sources
from test_operational_snapshot import MultiMock
from fixture import Mock,T2
from memory import Blocked,digest
from snapshot_provider import encode,sha
from transport import Wire


class BindingTest(unittest.TestCase):
    def setUp(self):
        self.mock=MultiMock()
        self.mock.items={}
        sources={}
        for rid,(loc,role) in DES_REGISTRY_CANDIDATE.items():
            sources[rid]=dict(id=rid,locator=loc,role=role,kinds=KINDS)
            mock=Mock()
            mock.repo.update(id=int(rid),full_name=loc,private=False)
            self.mock.items[loc]=mock
        self.t={r:T2 for r in sources}
        self.bind=dict(policy=POLICY,sources=sources,catalog=CATALOG,projects=[dict(id='demo',state='HOLD',collaboration=None)],
                       activities=['DEMO-001'],values=dict.fromkeys((*HISTORICAL,'PROJECTS','ACTIVITIES'),1),
                       baseline_id='ag04-pr8-b2',observed_at=T2,source_cutoffs=self.t,
                       authority=dict.fromkeys('b1 b2 checkpoint registry rules policy contract decision metrics continuity'.split(),'a'*64))
        self.raw=encode(self.bind)
        self.pin=sha(self.raw)
        self.f,self.c=_collect_sources(sources,self.t,lambda _:self.mock.rest(),100)

    def test_seed_and_pin(self):
        d=json.loads(admission(self.raw,self.pin,self.f,self.c))
        self.assertIs(d['synthetic'],False)
        self.assertEqual(d['metrics']['COMMITS']['mode'],'BASELINE_ONLY')
        self.assertIsNone(d['projects'][0]['collaboration'])
        with self.assertRaises(Blocked):
            inputs(self.raw,'0'*64)
        self.bind['sources'].pop(next(iter(self.t)))
        with self.assertRaises(Blocked):
            raw=encode(self.bind);inputs(raw,sha(raw))
        with self.assertRaises(Blocked):
            admission(self.raw,self.pin,self.f,self.c[:-1])

    def plan(self,name):
        kind={'RELEASES':'release','COMMITS':'commit'}[name]
        rows=[];groups=[]
        for rid,f in self.f.items():
            for n,p in f[kind].items():
                at=p['published_at'] if kind=='release' else p['git_committer']['date']
                ev=dict(metric=name,source=rid,kind=kind,native=n,at=at,fact_sha256=digest(p),
                        evidence_sha256='1'*64,disposition='ELIGIBLE')
                rows.append(dict(event=ev,relation='VERIFIED_DISJOINT',qualification_sha256='2'*64,
                                 release_object=dict(tag=p['tag_name'],object_sha='a'*40) if kind=='release' else None))
                groups.append([rid,kind,n])
        prior=[dict(source='legacy',native='historical',tag='v0' if kind=='release' else None)]
        return dict(baseline_inventory=prior,baseline_inventory_sha256=digest(prior),disjoint_scope_sha256='3'*64,
                    decisions=rows,expected_groups=sorted(groups))

    def dynamic(self,p):
        d=encode(dict(policy=POLICY,binding_sha256=self.pin,coverage_sha256=digest(self.c),plans=p))
        return json.loads(admission(self.raw,self.pin,self.f,self.c,delta_raw=d,delta_pin=sha(d)))

    def test_dynamic_and_replay(self):
        p={k:self.plan(k) for k in ('COMMITS','RELEASES')}
        d=self.dynamic(p)
        for k,v in p.items():
            self.assertEqual(d['metrics'][k]['delta'],len(v['expected_groups']))
            v['decisions'].append(copy.deepcopy(v['decisions'][0]))
        self.assertEqual(self.dynamic(p),d)

    def test_dynamic_rejects_bad_evidence(self):
        for fault in ['missing','baseline','tag','unresolved','conflict','substitute']:
            with self.subTest(fault=fault),self.assertRaises(Blocked):
                p=self.plan('RELEASES');r=p['decisions'][0]
                if fault=='missing':p['decisions'].pop()
                if fault=='baseline':r['relation']='BASELINE_MEMBER'
                if fault=='tag':r['release_object']['tag']='wrong'
                if fault=='unresolved':r['event']['disposition']='REVIEW'
                if fault=='conflict':
                    p['decisions'].append(copy.deepcopy(r));r['qualification_sha256']='f'*64
                if fault=='substitute':r['event']['fact_sha256']='0'*64
                self.dynamic({'RELEASES':p})

    def test_one_run_quota_transport(self):
        import subprocess
        head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
        decision=encode(dict(operation='FC08-ONE-READ-ONLY',code_head=head,binding_sha256=self.pin,
                             cutoffs=self.t,expires_at='2099-01-01T00:00:00Z',delta_sha256=None))
        calls=[]
        reset=int(time.time())+3600
        def fake(target,headers):
            calls.append(target)
            quota=dict(limit=5000,remaining=5000-len(calls),reset=reset)
            r=Wire(200,{},encode({'resources':{'core':quota}})) if target=='/rate_limit' else self.mock.exchange(target,headers)
            r.headers.update({'Content-Type':'application/json','x-ratelimit-resource':'core',
                              **{'x-ratelimit-'+k:str(v) for k,v in quota.items()}})
            return r
        with tempfile.TemporaryDirectory() as td, patch.object(ReadOnlyPilot,'_https',staticmethod(fake)):
            args=dict(code_head=head,token=lambda:'fictional',custody=Path(td).resolve())
            data=acquire_once(self.raw,self.pin,decision,sha(decision),**args)
            self.assertEqual(json.loads(data)['metrics']['PROJECTS']['value'],1)
            self.assertEqual(calls.count('/rate_limit'),4)
            self.assertLessEqual(len(calls),200)
            with self.assertRaises(FileExistsError):
                acquire_once(self.raw,self.pin,decision,sha(decision),**args)

    def test_endpoint_budget_and_writer_gate(self):
        name=next(iter(DES_REGISTRY_CANDIDATE.values()))[0]
        p=ReadOnlyPilot(name,budget=50,api_version='2022-11-28',exchange=lambda *_:None)
        base='/repos/'+name
        for path in ('/git/ref/tags/v1','/actions/runs','/pulls'):
            with self.assertRaises(Blocked):p._allowed(base+path,{})
        q={'page':1,'per_page':100}
        for _ in range(30):p._allowed(base+'/releases',q)
        with self.assertRaises(Blocked):p._allowed(base+'/releases',q)
        go=encode(dict(operation='FC08-SYNTHETIC-WRITER-TRIAL',ref=REF,workflow_sha='a'*40,run_id='1',transitions=[]))
        with patch.dict(os.environ,{},clear=True),self.assertRaises(Blocked):
            trial(go,sha(go),b'','b'*64,None,None,token_provider=lambda:self.fail('credential access'))

    def test_github_binding_with_isolated_transport(self):
        import subprocess
        import fc08_github_writer as gh
        from test_operational_snapshot import reg,config,run,T3
        from snapshot_output import git
        m=MultiMock();cuts={'101':T2,'102':T3}
        r,a=config(m,cuts);seed=run(m,r,a,cuts)
        path=Path(__file__).resolve().parent
        env={'GITHUB_WORKFLOW_REF':gh.WORKFLOW,'GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REF':'refs/heads/main',
             'GITHUB_WORKFLOW_SHA':'a'*40,'GITHUB_SHA':'a'*40,'GITHUB_REPOSITORY':'BeerBelgio/DataBrag',
             'GITHUB_RUN_ID':'1','GITHUB_RUN_ATTEMPT':'1'}
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,env,clear=True):
            remote=Path(td)/'sink.git'
            git(path,'init','--bare',str(remote))
            native=subprocess.run
            calls=[]
            def wire(cmd,**kw):
                if gh.URL in cmd:
                    calls.append(cmd)
                    self.assertIn('http.followRedirects=false',cmd)
                    self.assertNotIn('fictional',' '.join(cmd))
                    self.assertEqual(kw['env']['GIT_ALLOW_PROTOCOL'],'https')
                    kw['env']=dict(kw['env'],GIT_ALLOW_PROTOCOL='file',GIT_CONFIG_COUNT='0')
                    cmd=[str(remote) if x==gh.URL else x for x in cmd]
                return native(cmd,**kw)
            def attempt(raw,parent=None,previous=None):
                pin=sha(raw)
                go=encode(dict(operation='FC08-SYNTHETIC-WRITER-TRIAL',ref=gh.REF,workflow_sha='a'*40,
                               run_id='1',transitions=[[parent,previous,pin]]))
                with patch('subprocess.run',side_effect=wire):
                    return gh.trial(go,sha(go),raw,pin,parent,previous,token_provider=lambda:'fictional')
            self.assertEqual(attempt(seed),'UPDATED')
            oid=git(remote,'rev-parse',gh.REF).decode().strip()
            self.assertEqual(attempt(seed,oid,sha(seed)),'NOOP')
            with self.assertRaises(Blocked):attempt(seed)
            with self.assertRaises(Blocked):attempt(b'{}',oid,sha(seed))
            self.assertEqual(git(remote,'show',oid+':snapshots/current.json'),seed)
            self.assertEqual(git(remote,'rev-parse',gh.REF).decode().strip(),oid)
            self.assertFalse(any('refs/heads/snapshot-output' in ' '.join(cmd) for cmd in calls))
            self.assertEqual(len([cmd for cmd in calls if 'push' in cmd]),1)
