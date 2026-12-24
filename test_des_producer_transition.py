"""DES-only transition, independent producer bytes and future credit tests."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from mc01_candidate import DES, Graph, group, pin
from mc01_commits_dynamic import DynamicRest, production_trust, x2_trust
from des_producer_transition import transition, check_des_config, PATHS, source_bytes
from mc01_prod_a import transition_partition
from recovery_workflow import GitHubProofs, DOCUMENT_CI
from adapters import Response
import test_recovery_workflow as wf
import test_recovery_merges_boundary as mb

class Trust(unittest.TestCase):
    def test_only_des_producer_changes(self):
        old=x2_trust(); new=production_trust(); d=transition()
        self.assertEqual(new['central_ref'],old['central_ref'])
        self.assertEqual({k:v for k,v in new['sources'].items() if k!=DES},
                         {k:v for k,v in old['sources'].items() if k!=DES})
        self.assertEqual(new['sources'][DES]['workflow_id'],old['sources'][DES]['workflow_id'])
        self.assertEqual(new['sources'][DES]['verifier'],old['sources'][DES]['verifier'])
        row=dict(anchor=d['reference'],transition_proof=d['transition_proof'],caller=d['producer']['caller'])
        check_des_config(new,row)
        for k in row:
            with self.assertRaises(ValueError):check_des_config(new,dict(row,**{k:'0'*len(row[k])}))
        self.assertNotEqual(pin(old),pin(new))

    def test_successor_is_separate_owner_authorization(self):
        from des_producer_transition import successor
        old=x2_trust(); new=production_trust();d=transition()
        old_cfg=dict(owner=310602177,lane='COMMITS',status='ENABLED',generation=13,
                     candidate='a'*40,trust=pin(old),start='original',expires='unchanged',
                     authority_root='unchanged',workflow='unchanged',
                     sources=deepcopy(old['sources']))
        lane=dict(generation=13,config=pin(old_cfg),revoked=False)
        after=successor(old_cfg,lane,'b'*40,new,d)
        self.assertEqual(after['generation'],14)
        self.assertEqual(after['previous'],pin(old_cfg))
        for k in ('start','expires','authority_root','workflow'):
            self.assertEqual(after[k],old_cfg[k])
        self.assertEqual({k:v for k,v in after['sources'].items() if k!=DES},
                         {k:v for k,v in old_cfg['sources'].items() if k!=DES})
        with self.assertRaises(ValueError):successor(old_cfg,dict(lane,config='0'*64),'b'*40,new,d)

    def test_new_ref_allowlist_and_old_central_unchanged(self):
        t=production_trust();r=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=lambda *_:None)
        base='/repos/BeerBelgio/Digital-EcoSystem/contents/'
        for path in PATHS.values():r._allowed(base+path,{'ref':t['des_ref']})
        for path,ref in [('README.md',t['des_ref']), (PATHS['policy'],'0'*40),
                         ('SYSTEM/ATTRIBUTION/MC01/v1/mc01_probe.py',t['des_ref'])]:
            with self.assertRaises(ValueError):r._allowed(base+path,{'ref':ref})
        r._allowed(base+'SYSTEM/ATTRIBUTION/MC01/v1/mc01_probe.py',{'ref':t['central_ref']})
        self.assertEqual(r.requests,0)

    def test_exact_approved_source_bytes(self):
        import hashlib
        data={path:path.encode() for path in PATHS.values()}
        d=deepcopy(transition());d['producer']={k:hashlib.sha256(data[p]).hexdigest() for k,p in PATHS.items()}
        source_bytes(lambda ref,path:data[path],d)
        for p in data:
            with self.assertRaises(ValueError):
                source_bytes(lambda ref,path:b'altered' if path==p else data[path],d)

    def test_new_frontier_keeps_credited_and_rejects_late_old_branch(self):
        A,B,C,D,E,F=[x*40 for x in 'abcdef']
        old={B:[A],C:[B],D:[B,C]};p=dict(repository=DES,start=A,tip=D,known=[A],rows=old)
        g=Graph(p,pin(p));s=dict(repository=DES,start=A)
        cfg=dict(anchor=D,transition_proof=pin([DES,A,D,old]))
        credit={group(DES,'commit',B):{}}
        ex=transition_partition(g,s,cfg,{},credit)
        self.assertEqual(set(ex),{group(DES,'commit',C),group(DES,'commit',D)})
        rows=dict(old,**{E:[D],F:[D,E]});p=dict(p,tip=F,rows=rows)
        self.assertEqual(transition_partition(Graph(p,pin(p)),s,cfg,ex,credit),ex)
        rows[E]=[C]
        with self.assertRaises(ValueError):transition_partition(Graph(p,pin(p)),s,cfg,ex,credit)

class NewProducer(unittest.TestCase):
    def test_exact_pin_and_head_changes_fail_closed(self):
        args,data=wf.merge_inputs();pr,commit,receipt,run,job,ci=args
        pr['base']['sha']=wf.B
        run['repository']={'id':int(DES)};ci[0]['repository']={'id':int(DES)}
        for path in PATHS.values():
            if (wf.B,path) not in data:data[wf.B,path]=b'CI'
            data[wf.A,path]=data[wf.B,path]
            data[wf.C,path]=data[wf.B,path]
        class Adapter:
            repo=DES;base='/repos/fixture/des'
            def get(self,path,**query):
                if '/commits/' in path:return Response(200,commit)
                if '/workflows/' in path:return Response(200,dict(workflow_runs=[run]))
                if '/actions/runs' in path:return Response(200,dict(workflow_runs=ci))
                raise AssertionError(path)
            def pages(self,path,**kw):
                return ([job] if '/21/' in path else ci[0]['jobs']),{}
        a=Adapter()
        p=GitHubProofs({},wf.ACTIVATED,1,lambda ref,path:data.get((ref,path)),pin=wf.A,
                       merge_pin=wf.A,read_receipt=lambda *a:json.dumps(receipt))
        with patch('recovery_workflow.reaches',return_value=True):
            self.assertIsNotNone(p.merge(a,pr,wf.D))
            for path in PATHS.values():
                before=data[wf.C,path];data[wf.C,path]=b'changed'
                self.assertIsNone(p.merge(a,pr,wf.D),path);data[wf.C,path]=before
            self.assertIsNone(p.merge(a,dict(pr,base=dict(pr['base'],sha=wf.A)),wf.D))
            class ExactAdapter(Adapter):
                def get(self,path,**query):
                    if '/actions/' in path:raise AssertionError('unbounded run inventory')
                    return super().get(path,**query)
                def pages(self,path,**kw):
                    if '/workflows/' in path:
                        return ([run] if kw['head_sha']==wf.C else []),{}
                    if path.endswith('/actions/runs'):
                        self.assert_head=kw['head_sha']
                        return ci,{}
                    return super().pages(path,**kw)
                def stable(self,read):
                    first=read();assert first==read();return first
            p.merge_boundary_pin='1'*64
            exact=ExactAdapter()
            self.assertIsNotNone(p.merge(exact,pr,wf.D))
            self.assertEqual(exact.assert_head,wf.C)

class Disposition(unittest.TestCase):
    def setUp(self):
        self.f=mb.BoundaryProjection('test_positive_zero_increment_and_replay')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.cycle(mb.AT)
        row=self.f.add()
        from recovery_operational import fact, group, sha, encode
        n=str(row['id'])
        f=fact(DES,'pr',n,group(DES,'pr',n),mb.proof(row),'candidate')
        self.f.workflow.merge_exclusions={n:dict(number=row['number'],fact=sha(encode(f)))}
        self.f.workflow.merge_boundary_pin=sha(encode(self.f.boundary))
    def follow(self):
        f=self.f
        f.peer.des.prs.append(mb.merged(93,93,mb.D,mb.E,mb.F))
        rows=[mb.commit(mb.C,[mb.B]),mb.commit(mb.D,[mb.B,mb.C]),
              mb.commit(mb.E,[mb.D]),mb.commit(mb.F,[mb.D,mb.E])]
        f.peer.des.head=mb.F
        f.peer.des.commits=list(reversed(rows[2:]))+f.peer.des.commits
        f.peer.des.compare=(dict(status='ahead',ahead_by=4,total_commits=4,behind_by=0,
                                  base_commit={'sha':mb.B},merge_base_commit={'sha':mb.B}),rows)
    def test_past_excluded_future_qualified_and_replay(self):
        self.follow();f=self.f
        head,raw,state=f.cycle(mb.LATER)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['value'],120)
        self.assertEqual(f.calls,[93])
        self.assertEqual(set(state['credits']['MERGES']),{mb.group(DES,'pr','93')})
        self.assertIn('92',{x['native'] for x in state['scopes'][DES]['pr']['facts']})
        self.assertEqual(f.cycle(mb.LATER)[0],head)
    def test_future_missing_proof_still_holds(self):
        self.follow();f=self.f;f.proofs=False
        _,raw,state=f.cycle(mb.LATER)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['value'],119)
        self.assertFalse(state['credits']['MERGES']);self.assertEqual(f.calls,[93])
    def test_exact_fingerprint_and_boundary_required(self):
        f=self.f;ledger=f.workflow.merge_exclusions
        f.workflow.merge_exclusions={'92':dict(ledger['92'],fact='0'*64)}
        with self.assertRaises(ValueError):f.cycle(mb.LATER)
        f.workflow.merge_exclusions=ledger;f.workflow.merge_boundary_pin='0'*64
        with self.assertRaises(ValueError):f.cycle(mb.LATER)
