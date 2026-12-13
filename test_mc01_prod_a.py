"""Targeted PROD-A regression only. Synthetic upstream peer and control documents.
No accepted test suite collected; fixture setup is reused.
"""
import json,unittest,os
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from fixture import A,B,C,D
from mc01_candidate import DES,SOURCES,pin,group,Graph,checked
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_prod_a import (read,pack,initial_control,legacy_pins,kernel_enrollments,enrollment,transition_partition,native_commits,cycle,publish,journal_step,writer_step)
from mc01_i4_state import read_i4,advance_archive
from mc01_commits_dynamic import DynamicRest,Receipts,x2_trust
from mc01_commits_activation import read_activation
from mc01_rb_state import controlled_plan,read_rb
from mc01_rb_intents import dispatch,resolve
from mc01_release_custody import empty as empty_r
from mc01_rb_intents import empty as empty_j
from test_mc01_commits_activation import Original
import test_mc01_rb as rb
from test_recovery_operational import bare,AT,LATER
from test_mc01_i3_prepare import AFTER,RECON,POL,VER
from recovery_git import GitFiles
from snapshot_output import git
from transport import Wire
from adapters import Response
CAND='a'*40;WF='b'*64;ISO=pin('synthetic isolated root');ROOT=pin('synthetic productive preparation root')
EXP='2027-01-09T16:47:24Z'
D0='c'*64

def ctl(core,n,bp,trust,*,generation=1,previous=None,status='ENABLED',start=AT,expires=EXP,root=ROOT):
    rows={}
    for r in SOURCES:
        t=trust['sources'][r];anchor=B
        rows[r]=dict(repository=r,producer='OWNER_PR' if n=='COMMITS' else 'CONTROLLED_RELEASE',operation='commit' if n=='COMMITS' else 'release',anchor=anchor,policy=t['policy'],verifier=t['verifier'],workflow_id=t['workflow_id'],caller=D0 if r==DES else t['caller'],reusable=None if r==DES and n=='COMMITS' else t.get('reusable',D0),transition_proof=pin([r,B,B,{}]),recovery=pin(['synthetic recovery',r,n]),producer_config=None if n=='COMMITS' else D0)
    return dict(schema='mc01-productive-enrollment/1',scope='PRODUCTIVE',owner=310602177,lane=n,generation=generation,previous=previous,status=status,authority_root=root,boundary=bp,legacy=legacy_pins(core),candidate=CAND,workflow=WF,trust=pin(trust),start=start,expires=expires,recovery_until=EXP,sources=rows)

class Guard(unittest.TestCase):
    def test_graph_prefix_and_late_side_branch(self):
        rows={C:[B],D:[B,C]};g=Graph(x:=dict(repository=DES,start=B,tip=D,known=[B],rows=rows),pin(x))
        s=dict(repository=DES,start=B);v=dict(anchor=D,transition_proof=pin([DES,B,D,rows]))
        excluded=transition_partition(g,s,v,{},{});self.assertEqual(set(excluded),{group(DES,'commit',C),group(DES,'commit',D)})
        kept=transition_partition(g,s,v,{}, {group(DES,'commit',C):{}});self.assertEqual(set(kept),{group(DES,'commit',D)})
        with self.assertRaises(ValueError):transition_partition(g,s,dict(v,transition_proof=D0),{}, {})
        E='e'*40;F='f'*40;rs=dict(rows,**{E:[B],F:[D,E]});g2=Graph(x:=dict(repository=DES,start=B,tip=F,known=[B],rows=rs),pin(x))
        with self.assertRaises(ValueError):transition_partition(g2,s,v,excluded,{})
        drift=dict(excluded);drift[group(DES,'commit',C)]=dict(drift[group(DES,'commit',C)],parents=[A])
        with self.assertRaises(ValueError):transition_partition(g,s,v,drift,{})

class Original2(Original):
    def merge(self,a,p,tip):
        v=super().merge(a,p,tip);x=json.loads(v['receipt']);x['workflow_sha256']=D0;v['receipt']=json.dumps(x,sort_keys=True)
        # original fixture already captured pre-extension; new exact line only
        self.capture.rows.clear();self.capture.remember(DES,2000+p['number'],'AG03_PREMERGE_RECEIPT',v['receipt']);return v

class Matrix(unittest.TestCase):
    def setUp(self):
        f=rb.RB('test_zero_lost_response_increment_replay_and_retention');f.setUp();self.addCleanup(f.doCleanups);self.f=f;self.x=f.x
        x=f.x;root=x.f.root;c=RecoveryCodec()
        _,raw=x.f.store.current();core=c.read(raw)
        # Actual ordinary legacy prepare fixture at B. No preexisting isolated
        # projected credits; bind empty candidate state on the same legacy seed.
        self.s=GitFiles(bare(root,'prod-a-work'),str(bare(root,'prod-a-store')),git,'refs/heads/mc01-prod-a-isolated',(STATE,SNAPSHOT))
        self.o=GitFiles(bare(root,'prod-a-out-work'),str(bare(root,'prod-a-out')),git,'refs/heads/snapshot-output',(SNAPSHOT,))
        ph=self.o.save(None,{SNAPSHOT:raw[SNAPSHOT]});core.update(public_head=ph,public_pin=c.sha(raw[SNAPSHOT]));raw={STATE:c.seal(core),SNAPSHOT:raw[SNAPSHOT]}
        p=read_i4(raw)[4];p=advance_archive(p,core,core,{'COMMITS':f.cb},dict(boundaries={'COMMITS':f.cb[1]}),AT)
        i4={STATE:c.seal(dict(core,mc01_prospective=p)),SNAPSHOT:raw[SNAPSHOT]}
        self.s.save(None,pack(i4,dict(schema='mc01-commits-native-custody/1',receipts={}),empty_r(),empty_j(),initial_control(pin('synthetic migration'),core)))
        self.t=x2_trust()
        for r,v in self.t['sources'].items():v.update(policy=POL,verifier=VER)
        self.runtime=dict(candidate_head=CAND,workflow_pin=WF,trust_pin=pin(self.t),isolated_root=ISO)
        self.cc=ctl(core,'COMMITS',f.cb[1],self.t);self.rc=ctl(core,'RELEASES',f.boundary[1],self.t,root=f.en[DES][0]['authority'])
        # Future RELEASES seam: same accepted B2 isolated fixture config;
        # outer productive authority is synthetic; no production port exists.
        for r,(cfg,cp) in f.configs.items():
            v=self.rc['sources'][r];v.update(policy=f.en[r][0]['policy'],verifier=cfg['verifier'],workflow_id=int(cfg['receipt_workflow']),caller=cfg['dispatch_workflow_sha256'],reusable=cfg['receipt_verifier'],producer_config=cp)
        self.controls={};self.calls=0
        oldhook=x.f.peer.des.hook
        def hook(m,path,q):
            if path.endswith('/pulls') and '/commits/' in path:
                sha=path.split('/')[-2];return Response(200,[p for p in m.prs if p.get('merge_commit_sha')==sha])
            return oldhook(m,path,q) if oldhook else None
        x.f.peer.des.hook=hook
    def state(self):return read(self.s.current()[1])
    def vals(self):return {n:m['value'] for n,m in self.state()[3]['metrics'].items()}
    def readctl(self,n):return self.controls.get(n,(None,None))[1]
    def run_cycle(self,at,commits=True,releases=False,drift=False,missing=False,force_read=None):
        f=self.f;x=self.x;capture=Receipts();t=self.t
        def exchange(target,headers):
            w=x.f.peer.exchange(target,headers)
            if '/pulls/' in target and not target.split('?')[0].endswith('/commits') and w.status==200:
                d=json.loads(w.body)
                if isinstance(d,dict):d['merged']=bool(d.get('merged_at'));d.setdefault('draft',False);w=Wire(w.status,w.headers,json.dumps(d).encode(),w.raw_headers)
            return w
        rest=DynamicRest(t,pin(t),api_version='2022-11-28',exchange=exchange)
        def cb(core,ext,cu,a,ex,r,j):
            self.calls+=1
            if drift:raise ValueError('synthetic producer drift')
            # Native graph, actual qualification and receipt custody; the
            # original-verifier provider is the accepted synthetic fixture.
            with patch('mc01_prod_a.providers',return_value={DES:Original2(x.f.peer.des.prs,capture)}):
                return native_commits(rest,core,ext,cu,*f.cb,a,at,ex,capture)
        def rbuilder(core,ext,cu,a,ex,r,j):
            return controlled_plan(f.rest(),core,ext,j,*f.boundary,kernel_enrollments(a),f.boots,f.configs,f.port,at),ex
        bs={}
        if commits:bs['COMMITS']=cb
        if releases:bs['RELEASES']=rbuilder
        rr,jj=self.state()[7:9]
        h,o=cycle(self.s,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),x.f.catalog,at,standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow,controls=self.controls,control_read=force_read or self.readctl,runtime=self.runtime,builders=bs,receipt_capture=capture,release_update=(rr,jj))
        return h,o,capture
    def enable(self,n,a):self.controls[n]=(a,pin(a))
    def test_progressive_commits_then_release_and_recovery(self):
        self.enable('COMMITS',self.cc)
        h,o,cap=self.run_cycle(rb.ZERO);self.assertEqual(o,{'COMMITS':'QUALIFIED_ISOLATED'});self.assertEqual(self.state()[3]['metrics']['COMMITS']['delta'],0);self.assertEqual(self.state()[3]['metrics']['RELEASES']['mode'],'BASELINE_ONLY')
        h=publish(self.s,self.o,h);self.assertEqual(self.run_cycle(rb.ZERO)[0],h)
        # Release enrollment zero while the source frontier is still B.
        self.enable('RELEASES',self.rc);h,o,cap=self.run_cycle('2026-12-10T00:05:30Z',commits=True,releases=True);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED');self.assertEqual(self.vals()['RELEASES'],19)
        h=publish(self.s,self.o,h)
        # Actual accepted B2 fixture generates intent, attempt, original native
        # resolution. Rehearse each separately on the single integrated ref.
        f=self.f;_,key=f.start();_,_,j1=f.state();self.assertEqual(journal_step(self.s,j1,pin(j1),*self.controls['RELEASES'],rb.AUTH_AT,control_read=self.readctl,runtime=self.runtime)[1],'INTENT')
        dispatch(f.x.store,key,f.port,rb.ATTEMPT);_,_,j2=f.state();j2=deepcopy(j2);j2['intents'][key]['attempt']['readback_head']=self.s.head()
        self.assertEqual(journal_step(self.s,j2,pin(j2),*self.controls['RELEASES'],rb.ATTEMPT,control_read=self.readctl,runtime=self.runtime)[1],'ATTEMPT')
        # Revocation must not prevent read-only resolution of prior attempt.
        revoked=dict(self.rc,generation=2,previous=pin(self.rc),status='REVOKED');self.enable('RELEASES',revoked)
        n=f.port.original(j2['intents'][key],LATER);j3=resolve(j2,key,n,pin(n),LATER)
        self.assertEqual(journal_step(self.s,j3,pin(j3),*self.controls['RELEASES'],LATER,control_read=self.readctl,runtime=self.runtime)[1],'RESOLUTION');self.assertEqual(journal_step(self.s,j3,pin(j3),*self.controls['RELEASES'],LATER,control_read=self.readctl,runtime=self.runtime)[1],'NOOP')
        self.assertEqual(f.port.calls,1);self.assertEqual(self.vals()['RELEASES'],19)
        # Revoked control must never admit a fresh intent or attempt; a
        # resolved item cannot be replayed as a new publisher request.
        changed=deepcopy(j3);changed['intents'][key]['attempt']['at']=rb.AUTH_AT
        with self.assertRaises(ValueError):journal_step(self.s,changed,pin(changed),*self.controls['RELEASES'],LATER,control_read=self.readctl,runtime=self.runtime)
        # Real synthetic ordinary MERGES and COMMITS increment while RELEASES revoked.
        self.x.add_first();h,o,cap=self.run_cycle(LATER,True,True);self.assertEqual(o['COMMITS'],'QUALIFIED_ISOLATED');self.assertEqual(o['RELEASES'],'HOLD_REVOKED_OR_EXPIRED');self.assertEqual(self.vals()['MERGES'],120);self.assertEqual(self.vals()['COMMITS'],1372);self.assertEqual(self.vals()['RELEASES'],19)
        self.assertEqual(self.state()[8],j3);h=publish(self.s,self.o,h);old=self.state()
        # Fresh explicit control (same approved origin config, new generation).
        resumed=dict(self.rc,generation=3,previous=pin(revoked));self.enable('RELEASES',resumed)
        h,o,cap=self.run_cycle(AFTER,True,True);self.assertEqual(o['RELEASES'],'QUALIFIED_ISOLATED');self.assertEqual(self.vals()['RELEASES'],20);self.assertEqual(self.state()[0]['credits']['COMMITS'],old[0]['credits']['COMMITS']);self.assertEqual(self.state()[8],j3)
        h=publish(self.s,self.o,h);self.assertEqual(self.run_cycle(AFTER,True,True)[0],h)
        self.assertEqual(self.state()[3]['metrics']['BUILDS']['value'],201);self.assertEqual(self.state()[3]['metrics']['TEST SESSIONS']['value'],33);self.assertEqual(self.state()[3]['metrics']['REVISIONS']['value'],27)
        # Disabled reader/forward rollback, ordinary MERGES continues.
        before=self.state();self.controls={};self.x.add_second();h,o,cap=self.run_cycle(RECON,False,False);after=self.state();self.assertEqual(o,{});self.assertEqual(self.vals()['MERGES'],121);self.assertEqual(self.vals()['COMMITS'],1372);self.assertEqual(self.vals()['RELEASES'],20);self.assertEqual(after[1],before[1]);self.assertEqual(after[6:9],before[6:9]);self.assertEqual(after[9],before[9]);publish(self.s,self.o,h)
    def test_revocation_stale_control_and_drift_do_not_block_merges(self):
        self.enable('COMMITS',self.cc);h,o,_=self.run_cycle(rb.ZERO);self.assertEqual(o['COMMITS'],'QUALIFIED_ISOLATED');h=publish(self.s,self.o,h)
        self.x.add_first();h,o,_=self.run_cycle(LATER,drift=True);self.assertEqual(o['COMMITS'],'HOLD');self.assertEqual(self.vals()['MERGES'],120);self.assertEqual(self.vals()['COMMITS'],1370)
        # Revocation recorded without touching the native adapter.
        rev=dict(self.cc,generation=2,previous=pin(self.cc),status='REVOKED');self.enable('COMMITS',rev);calls=self.calls;h,o,_=self.run_cycle(AFTER);self.assertEqual(o['COMMITS'],'HOLD_REVOKED_OR_EXPIRED');self.assertEqual(self.calls,calls)
        self.enable('COMMITS',self.cc);h,o,_=self.run_cycle(AFTER);self.assertEqual(o['COMMITS'],'HOLD');self.assertEqual(self.calls,calls)
        self.x.add_second();n=dict(self.cc,generation=3,previous=pin(rev));self.enable('COMMITS',n);h,o,_=self.run_cycle(RECON,force_read=lambda n:'f'*64);self.assertEqual(o['COMMITS'],'HOLD');self.assertEqual(self.vals()['MERGES'],121);self.assertEqual(self.vals()['COMMITS'],1370)
    def test_expiry_and_mid_prepare_control_drift(self):
        expired=dict(self.cc,expires=rb.ZERO);self.enable('COMMITS',expired)
        h,o,_=self.run_cycle(rb.ZERO);self.assertEqual(o['COMMITS'],'HOLD_REVOKED_OR_EXPIRED');self.assertEqual(self.calls,0);self.assertEqual(self.vals()['COMMITS'],1370)
        # New generation may be approved but cannot be installed when the
        # authenticated control changes before commit. No stale generation.
        nextc=dict(self.cc,generation=2,previous=pin(expired));self.enable('COMMITS',nextc);count=[0]
        def moving(n):
            count[0]+=1
            return pin(nextc) if count[0]==1 else 'f'*64
        h,o,_=self.run_cycle('2026-12-10T00:05:30Z',force_read=moving)
        self.assertEqual(o['COMMITS'],'HOLD_CONTROL_DRIFT');self.assertEqual(self.state()[9]['lanes']['COMMITS']['generation'],1);self.assertEqual(self.vals()['COMMITS'],1370)
    def test_authority_guards_and_output_recovery(self):
        self.enable('COMMITS',self.cc);h,o,_=self.run_cycle(rb.ZERO);self.assertEqual(o['COMMITS'],'QUALIFIED_ISOLATED')
        raw=self.s.read(h);p=read(raw)[0];prior=read(raw)[9]['lanes']['COMMITS']
        for bad in (dict(self.cc,scope='ISOLATED_ONLY'),dict(self.cc,authority_root=ISO),dict(self.cc,candidate='b'*40),dict(self.cc,sources={DES:self.cc['sources'][DES]})):
            with self.assertRaises(ValueError):enrollment(bad,pin(bad),p,'COMMITS',rb.ZERO,prior,**self.runtime)
        # Lose response after output CAS, before checkpoint receipt: existing
        # publish_successor must recognize exact direct child and finish once.
        public=self.o.head();nextout=self.o.save(public,{SNAPSHOT:raw[SNAPSHOT]});self.assertNotEqual(nextout,public)
        final,stat=writer_step(self.s,self.o,h,nextout,lambda:self.fail('unexpected new acquisition before output recovery'));self.assertEqual(stat,{'publication':'RECOVERED_ONLY'});self.assertEqual(self.o.head(),nextout);self.assertEqual(publish(self.s,self.o,final),final)
        with self.assertRaises(ValueError):writer_step(self.s,self.o,h,nextout,lambda:self.fail('stale writer acquired'))
        with self.assertRaises(ValueError):publish(self.s,self.o,h)
        # Stale/legacy rollback cannot read extended state and must never reset.
        with self.assertRaises(ValueError):RecoveryCodec().read(self.s.read(final))
        self.assertEqual(self.vals()['MERGES'],119);self.assertEqual(self.vals()['COMMITS'],1370)
if __name__=='__main__':unittest.main()
