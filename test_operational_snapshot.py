import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit,parse_qs

from fixture import Mock,A,B,C,D,T0,T1,T2,OLD,commit,release
from adapters import Response
from transport import Rest,Wire
from memory import Blocked,digest
from snapshot_provider import encode,sha
from operational_snapshot import build,collect,decode,semantic,catalog_from_des,SYNTHETIC_POLICY
from snapshot_output import git,ref,read,prepare,publish,REF

T3='2026-11-24T13:00:00Z'

class MultiMock:
    def __init__(self):
        self.items={'demo/des':Mock(),'demo/index':Mock()}
        for name,m in self.items.items():
            m.repo['full_name']=name
        self.items['demo/des'].advance()
        self.items['demo/index'].repo['id']=102
        self.items['demo/index'].advance()
    def exchange(self,target,headers):
        u=urlsplit(target);q={k:int(v[0]) if k in ('page','per_page') else v[0] for k,v in parse_qs(u.query).items()}
        name='/'.join(u.path.split('/')[2:4])
        m=self.items[name]
        r=m.get(u.path.replace('/repos/'+name,'/repos/demo/project',1),q)
        return Wire(r.status,{'Content-Type':'application/json','Link':r.link.replace('/repos/demo/project','/repos/'+name)},encode(r.body))
    def rest(self):
        return Rest(list(self.items),budget=200,api_version='2022-11-28',exchange=self.exchange)

def reg():
    return {'synthetic':True,'policy':SYNTHETIC_POLICY,'sources':[
       {'id':'101','locator':'demo/des','role':'DES','kinds':['repository','commit','pr','release','run']},
       {'id':'102','locator':'demo/index','role':'INDEX','kinds':['repository','commit','pr','release','run']}]}

def config(mock,cutoffs):
    r=reg();rb=encode(r);facts,_=collect(mock.rest(),r,cutoffs,page_size=2)
    def event(metric,rid,kind,native,at,disposition='ELIGIBLE'):
        return {'metric':metric,'source':rid,'kind':kind,'native':native,'at':at,
                'fact_sha256':digest(facts[rid][kind][native]),'evidence_sha256':'f'*64,'disposition':disposition}
    def baseline(scope,value):
        return {'id':'demo-'+scope,'value':value,'scope':scope,'policy':SYNTHETIC_POLICY,'cutoff':T0}
    def plan(mode,basis,b=None,groups=None):
        return {'mode':mode,'basis':basis,'baseline':b,'scope_proof_sha256':'e'*64 if mode in ('FULL','BASELINE_DELTA') else None,'expected_groups':groups or []}
    events=[event('COMMITS','101','commit',A,OLD),event('COMMITS','102','commit',A,OLD),
            event('RELEASES','101','release','2',T1),
            event('MERGES','101','pr','1',T1)]
    # Identical occurrence duplicated in the authority input; counts once.
    events.append(copy.deepcopy(events[2]))
    a={'synthetic':True,'policy':SYNTHETIC_POLICY,'registry_sha256':sha(rb),
       'projects':[{'id':'demo-des','state':'ACTIVE','collaboration':None},{'id':'demo-index','state':'HOLD','collaboration':True}],
       'activities':['demo-task-1','demo-task-2'],
       'plans':{'COMMITS':plan('FULL','main-human',groups=[['101','commit',A],['102','commit',A]]),
                'RELEASES':plan('BASELINE_DELTA','releases',baseline('releases',8),[['101','release','2']]),
                'MERGES':plan('BASELINE_DELTA','des-merges',baseline('des-merges',4),[['101','pr','1']]),
                'BUILDS':plan('BASELINE_ONLY','builds',baseline('builds',9)),
                'REVISIONS':plan('BASELINE_ONLY','revisions',baseline('revisions',2)),
                'TEST SESSIONS':plan('UNKNOWN','test-sessions')},
       'decisions':events}
    return r,a

def run(mock,r,a,cutoffs):
    rb,ab=encode(r),encode(a)
    return build(mock.rest(),rb,sha(rb),ab,sha(ab),cutoffs,page_size=2)

class Readiness(unittest.TestCase):
    def setUp(self):
        self.m=MultiMock();self.t={'101':T2,'102':T3}
        self.r,self.a=config(self.m,self.t)
        self.raw=run(self.m,self.r,self.a,self.t)
        self.doc=decode(self.raw,sha(self.raw))
    def test_multi(self):
        self.assertEqual(len(self.doc['sources']),10)
        self.assertEqual({k:v['value'] for k,v in self.doc['metrics'].items()},
             {'COMMITS':2,'RELEASES':9,'MERGES':5,'BUILDS':9,'REVISIONS':2,'TEST SESSIONS':None,'PROJECTS':2,'ACTIVITIES':2})
        self.assertEqual(self.raw,run(MultiMock(),self.r,self.a,self.t))
    def test_wrong_registry(self):
        self.r['sources'][1]['id']='101'
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_identity(self):
        self.m.items['demo/index'].repo['id']=103
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_scope_missing(self):
        self.m.items['demo/des'].releases=[release(1)]
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_omitted_decision(self):
        self.a['decisions']=[e for e in self.a['decisions'] if e['metric']!='RELEASES']
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_conflict(self):
        self.a['decisions'][-1]['evidence_sha256']='a'*64
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_overlap(self):
        self.a['plans']['RELEASES']['baseline']['cutoff']=T1
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_unqualified_boundary(self):
        self.a['plans']['RELEASES']['scope_proof_sha256']=None
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_cross_repo_merge(self):
        self.a['decisions'][3]['source']='102'
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_unknown_zero_and_maintenance(self):
        m=self.m.items['demo/des'];m.head=D;m.commits=[commit(D,[C]),*m.commits]
        t={'101':T3,'102':T3}
        updated=run(self.m,self.r,self.a,t)
        self.assertEqual(semantic(self.doc),semantic(decode(updated,sha(updated))))
        self.assertIsNone(self.doc['metrics']['TEST SESSIONS']['value'])
        bad=copy.deepcopy(self.doc);bad['metrics']['TEST SESSIONS']['value']=0
        with self.assertRaises(Blocked):decode(encode(bad),sha(encode(bad)))
    def test_wrong_pin(self):
        rb,ab=encode(self.r),encode(self.a)
        with self.assertRaises(Blocked):build(self.m.rest(),rb,sha(rb),ab,'0'*64,self.t)
    def test_http_failure(self):
        self.m.items['demo/index'].hook=lambda *a:Response(429,{})
        with self.assertRaises(Blocked):run(self.m,self.r,self.a,self.t)
    def test_catalog_adapter(self):
        # Exercise the seam with a minimal stand-in, not the actual DES parser.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'PROJECTS'/'demo-one';p.mkdir(parents=True)
            for n in ('STATUS.md','NEXT-STEPS.md','CHANGELOG.md'):(p/n).write_text('fictional')
            parser=SimpleNamespace(status_data=lambda *a:{'work_state':'PAUSED'},tasks_data=lambda *a:[{'id':'DEMO-001'}])
            projects,activities=catalog_from_des(root,parser)
            self.assertEqual(projects,[{'id':'demo-one','state':'HOLD','collaboration':None}])
            self.assertEqual(activities,['DEMO-001'])
    def test_git_last_good_and_race(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);remote=p/'remote.git';w1=p/'one';w2=p/'two'
            git(p,'init','--bare',str(remote));git(p,'init',str(w1));git(p,'init',str(w2))
            pin=sha(self.raw)
            root=prepare(w1,remote,None,None,self.raw,pin)
            self.assertEqual(publish(w1,remote,None,root),'UPDATED')
            self.assertEqual(read(w2,remote,root,pin)[0],self.raw)
            self.assertIsNone(prepare(w2,remote,root,pin,self.raw,pin))
            self.assertEqual(publish(w2,remote,root,None),'NOOP')
            t='2026-11-24T14:00:00Z'
            a=copy.deepcopy(self.a);a['activities'].append('demo-task-3')
            one=run(self.m,self.r,a,{'101':T3,'102':t})
            a['activities'].append('demo-task-4')
            two=run(self.m,self.r,a,{'101':T3,'102':t})
            c1=prepare(w1,remote,root,pin,one,sha(one))
            c2=prepare(w2,remote,root,pin,two,sha(two))
            self.assertNotEqual(c1,c2)
            self.assertEqual(publish(w1,remote,root,c1),'UPDATED')
            with self.assertRaises(Blocked):publish(w2,remote,root,c2)
            # Even without the preflight, a non-force push of the sibling fails.
            with self.assertRaises(Blocked):git(w2,'push',str(remote),c2+':'+REF)
            self.assertEqual(ref(w2,remote),c1)
            self.assertEqual(read(w2,remote,c1,sha(one))[0],one)
            with self.assertRaises(Blocked):prepare(w2,remote,c1,sha(one),self.raw,pin)
            with self.assertRaises(Blocked):prepare(w2,remote,c1,sha(one),b'bad',sha(b'bad'))
            self.assertEqual(ref(w2,remote),c1)
    def test_per_source_cutoff_regression(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);remote=p/'remote.git';w=p/'work'
            git(p,'init','--bare',str(remote));git(p,'init',str(w))
            root=prepare(w,remote,None,None,self.raw,sha(self.raw));publish(w,remote,None,root)
            a=copy.deepcopy(self.a);a['activities'].append('demo-task-3')
            newer=run(self.m,self.r,a,{'101':T1,'102':'2026-11-24T14:00:00Z'})
            with self.assertRaises(Blocked):prepare(w,remote,root,sha(self.raw),newer,sha(newer))

if __name__=='__main__':unittest.main()
