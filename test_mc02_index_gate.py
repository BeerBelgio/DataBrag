"""New mandatory gate tests; no accepted campaign collected."""
import unittest
from copy import deepcopy
from mc01_candidate import pin,group
from mc02_index_admission import SEAL,ARCHIVE,REPO,sha,material
from mc02_projects import candidate,journal_anchor
from mc02_producer import event,inventory
from mc02_receipts import qualify
from mc02_recovery import project,empty,credits
from mc02_index_gate import retained,SCOPE,METRIC
from mc02_integrated import cycle,publish,split
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
import test_mc02_integrated as fixtures
AT='2026-12-13T10:00:00Z';END='2026-12-13T10:01:00Z';NOW='2026-12-13T10:02:00Z';NEXT='2026-12-13T10:03:00Z';EXPIRES='2026-12-14T00:00:00Z'
D=lambda x:x*64
H='a'*40
def make(outcome='PASS',zero=False):
    reg=candidate();rp=pin(reg);catalog=[dict(id=x) for x in reg['projects']]
    e=dict(schema='mc02-index-epoch-approval/1',scope='ISOLATED_ONLY',owner=310602177,project='index-html',kind='test',producer='index-benchmark',seal=SEAL,archive=ARCHIVE,registry=rp,adapter=D('2'),authority=D('3'),challenge=D('4'),approved_at='2026-12-13T09:00:00Z',start='2026-12-13T09:01:00Z',expires=EXPIRES,initial_inventory=D('5'),hosts={'m5':dict(os='Darwin',arch='arm64',toolchain=D('6')),'intel':dict(os='Darwin',arch='x86_64',toolchain=D('7'))},coordinator='m5',role='OWNER',verifier=D('8'))
    ep=pin(e);c=dict(schema='mc02-producer/1',scope='ISOLATED_ONLY',project='index-html',kind='test',epoch=ep,producer='index-benchmark',registry=rp,adapter=e['adapter'],toolchain=D('6'),role='OWNER');cp=pin(c)
    b=dict(schema='mc02-boundary/1',metric=METRIC,scopes={SCOPE:ep},represented=[],review=[],transition=[],historical_proof=D('9'));bp=pin(b)
    g=dict(schema='mc02-grant/1',scope='ISOLATED_ONLY',metric=METRIC,boundary=bp,authority=e['authority'],start=e['start'],expires=EXPIRES);gp=pin(g)
    initial=dict(schema='mc02-index-initial-custody/1',epoch=ep,inventory=e['initial_inventory'],prior_native=[],prior_reports=[],proof=D('9'))
    raw=b'variant artifact fixture'
    res=dict(schema='mc02-index-session-reservation/1',epoch=ep,native='opt-014-session-1',mandate=D('9'),source=dict(repository=REPO,head=H),original=D('a'),artifact=sha(raw),plans={'m5':D('c'),'intel':D('d')},fail_fast=True,at=AT,previous=None,nonce=D('e'));sp=pin(res)
    start=dict(schema='mc02-index-native-start/1',epoch=ep,reservation=sp,authority=e['authority'],verifier=e['verifier'],at=AT,native_start_proof=D('f'),initial_inventory=e['initial_inventory'],legs={h:dict(at=AT,proof=D('a' if h=='m5' else 'b')) for h in res['plans']})
    reports={h:__import__('mc02_index_admission').encode(dict(kind='EXPERIMENTAL_LOCAL_ONLY',variant={'originalSha256':res['original'],'variantSha256':res['artifact']},planSha256=p,startedAt=AT,finishedAt=END,plan=[dict(label='A')],results=[dict(label='A',status=outcome if h=='intel' else 'PASS')],mc02=dict(schema='mc02-index-export/1',epoch=ep,reservation=sp,native=res['native'],host=h,adapter=e['adapter'],source_head=H))) for h,p in res['plans'].items()}
    v=material(e,ep,res,sp,start,pin(start),reports,NOW)
    review=dict(schema='mc02-index-independent-review/1',epoch=ep,reservation=sp,evidence=pin(v),authority=e['authority'],verifier=e['verifier'],native=res['native'],verdict='VERIFIED',outcome=v['outcome'],at=NOW,proof=D('f'))
    r=dict(schema='mc02-local-receipt/1',project='index-html',kind='test',native=res['native'],epoch=ep,mandate=res['mandate'],role=e['role'],source=res['source'],artifact=res['artifact'],evidence=pin(v),before=None,started_at=AT,completed_at=END,outcome=v['outcome'],environment=e['hosts']['m5']);rpin=pin(r)
    m=dict(schema='mc02-local-material/1',receipt=rpin,artifact=r['artifact'],evidence=r['evidence'],before=None,status='BYTES_VERIFIED_ONLY')
    decision=dict(schema='mc02-local-decision/1',receipt=rpin,boundary=bp,authority=e['authority'],epoch=ep,verifier=e['verifier'],evidence=pin(m),verdict='ELIGIBLE',relation=None,anchor=journal_anchor(reg,rp,catalog))
    q=qualify(r,rpin,decision,pin(decision),bp,e['authority'],NOW);k=q['native']
    entry=dict(event=event(c,cp,r,rpin,1,None),receipt=r)
    entries=[] if zero else [entry];rows={} if zero else {k:q}
    cl=dict(schema='mc02-producer-closure/1',scope='ISOLATED_ONLY',producer=cp,registry=rp,summary=inventory(c,cp,entries),at=NOW,proof=D('f'))
    cover=dict(schema='mc02-coverage/1',metric=METRIC,scope=SCOPE,boundary=bp,authority=e['authority'],anchor=ep,head=None,at=NOW,complete=True,inventory=sorted(pin(x) for x in rows.values()),proof=pin(cl))
    plan=dict(boundary=(b,bp),grant=(g,gp),rows=rows,coverage={SCOPE:(cover,pin(cover))},index=dict(registry=reg,epoch=e,producer=c,closure=cl,initial=initial,entries=entries,new={} if zero else {k:dict(reservation=res,start=start,reports=reports,review=review,decision=decision,artifact=raw)}))
    t=dict(schema='mc02-index-admission-context/1',scope='ISOLATED_ONLY',boundary=bp,grant=gp,registry=rp,epoch=ep,producer=cp,closure=pin(cl),coverage=pin(cover),initial=pin(initial),sessions={} if zero else {k:dict(reservation=sp,start=pin(start),review=pin(review),receipt=rpin,decision=pin(decision))})
    return plan,t,catalog
def run(p,t,catalog,previous=None,at=NOW):
    return project(METRIC,previous or empty()['lanes'][METRIC],p,at,{},index_context=(t,pin(t)),catalog=catalog)
class Gate(unittest.TestCase):
    def test_positive_pass_fail_zero(self):
        for outcome in ('PASS','FAIL'):
            p,t,c=make(outcome);l=run(p,t,c);self.assertEqual(len(credits(l,METRIC)),1);self.assertEqual(l['index']['admissions'][0]['entry']['receipt']['outcome'],outcome)
        p,t,c=make(zero=True);self.assertEqual(credits(run(p,t,c),METRIC),{})
    def test_bypass_and_self_pin_rejected(self):
        for zero in (False,True):
            p,t,c=make(zero=zero);self.assertRaises(ValueError,project,METRIC,empty()['lanes'][METRIC],p,NOW,{})
            self.assertRaises(ValueError,project,METRIC,empty()['lanes'][METRIC],p,NOW,{},index_context=(t,D('a')),catalog=c)
        p,t,c=make();p.pop('index');self.assertRaises((ValueError,KeyError),run,p,t,c)
    def test_material_legacy_or_forged_row_hold(self):
        p,t,c=make();x=next(iter(p['index']['new'].values()));x['artifact']=b'wrong'
        self.assertRaises(ValueError,run,p,t,c)
        p,t,c=make();x=next(iter(p['index']['new'].values()));x['reports']['m5']=x['reports']['m5'].replace(b'"mc02":',b'"legacy":');self.assertRaises((ValueError,KeyError),run,p,t,c)
        p,t,c=make();next(iter(p['rows'].values()))['fact']=D('e')
        # Even coherently repinned coverage cannot bypass the actual derivation.
        cv,_=p['coverage'][SCOPE];cv['inventory']=sorted(pin(q) for q in p['rows'].values());p['coverage'][SCOPE]=(cv,pin(cv));t['coverage']=pin(cv)
        self.assertRaises(ValueError,run,p,t,c)
    def test_replay_and_retained_prefix(self):
        p,t,c=make();l=run(p,t,c)
        p['index']['new']={};t['sessions']={}
        replay=run(p,t,c,l);self.assertEqual(replay['index']['admissions'],l['index']['admissions']);self.assertEqual(credits(replay,METRIC),credits(l,METRIC))
        z,zt,zc=make(zero=True);self.assertRaises(ValueError,run,z,zt,zc,l)
        bad=deepcopy(l);bad.pop('index');self.assertRaises(ValueError,credits,bad,METRIC)
    def test_prior_identity_and_report_deny(self):
        for key in ('prior_native','prior_reports'):
            p,t,c=make();i=p['index']['initial'];x=next(iter(p['index']['new'].values()))
            i[key]=[x['reservation']['native'] if key=='prior_native' else sha(x['reports']['m5'])];t['initial']=pin(i)
            self.assertRaises(ValueError,run,p,t,c)
class Integrated(unittest.TestCase):
    def test_real_integrated_writer_gate_hold_and_readback(self):
        from unittest.mock import patch
        f=fixtures.Integrated('test_pilot_seal_not_admitted')
        # Extend ONLY synthetic fixture standing before creating its initial
        # checkpoint, so the exact same plan is otherwise valid in both paths.
        with patch('test_recovery_merges_boundary.EXP','2027-01-09T16:47:24Z'):f.setUp()
        self.addCleanup(f.doCleanups);x=f.f.x;rb=f.f;catalog=x.f.catalog
        p,t,expected=make('FAIL');self.assertEqual(sorted(v['id'] for v in catalog[0]),sorted(v['id'] for v in expected))
        kw=dict(candidate=rb.grant,candidate_pin=pin(rb.grant),boundaries={},standing=x.f.rules,signatures=lambda *_:None,workflow=x.f.workflow)
        def run_cycle(at,plans,**extra):return cycle(f.s,x.f.seed,x.f.a,x.f.pin,x.f.peer.rest(),catalog,at,{},plans,**kw,**extra)
        # Same valid plan must HOLD without external context, not because of
        # a stale time or invalid fixture. Then permit the independently bound
        # plan in the actual writer, including a conclusive FAIL.
        h,o=run_cycle(NOW,{METRIC:p});self.assertEqual(o[METRIC],'HOLD');self.assertEqual(split(f.s.read(h))[1]['metrics'][METRIC]['value'],33)
        cl=p['index']['closure'];cl['at']=NEXT;t['closure']=pin(cl);cv,_=p['coverage'][SCOPE];cv.update(at=NEXT,proof=t['closure']);p['coverage'][SCOPE]=(cv,pin(cv));t['coverage']=pin(cv)
        h,o=run_cycle(NEXT,{METRIC:p},index_context=(t,pin(t)));self.assertEqual(o[METRIC],'QUALIFIED_ISOLATED')
        readback=split(f.s.read(h));self.assertEqual(readback[1]['metrics'][METRIC]['value'],34)
        lane=readback[5]['lanes'][METRIC];self.assertEqual(lane['index']['admissions'][0]['entry']['receipt']['outcome'],'FAIL')
        public=publish(f.s,f.o,h);self.assertEqual(split(f.s.read(public))[5]['lanes'][METRIC],lane)
        p['index']['new']={};t['sessions']={}
        replay,_=run_cycle(NEXT,{METRIC:p},index_context=(t,pin(t)));self.assertEqual(replay,public)
        fallback,_=run_cycle('2026-12-13T10:04:00Z',{});self.assertEqual(split(f.s.read(fallback))[5]['lanes'][METRIC],lane)
        c=RecoveryCodec();payload=c.unseal(f.s.read(fallback)[STATE]);payload['mc02']['lanes'][METRIC].pop('index')
        self.assertRaises(ValueError,split,{STATE:c.seal(payload),SNAPSHOT:f.s.read(fallback)[SNAPSHOT]})
    def test_exact_replay_is_noop(self):
        p,t,c=make();l=run(p,t,c);p['index']['new']={};t['sessions']={}
        self.assertEqual(run(p,t,c,l),l)
        bad=deepcopy(l);bad['index']['boundary']=D('e');self.assertRaises(ValueError,credits,bad,METRIC)
class ScopeIsolation(unittest.TestCase):
    def test_generic_and_alias_scope_cannot_bypass(self):
        # Entirely coherent generic plan (including its self-pinned coverage)
        # cannot project under a renamed/unregistered or other project scope.
        import test_mc02 as m2
        for scope in ('local:index_html','local:bridge'):
            b=dict(schema='mc02-boundary/1',metric=METRIC,scopes={scope:D('a')},represented=[],review=[],transition=[],historical_proof=D('b'));bp=pin(b)
            g=dict(schema='mc02-grant/1',scope='ISOLATED_ONLY',metric=METRIC,boundary=bp,authority=D('c'),start=AT,expires=EXPIRES);gp=pin(g)
            k=group(scope[6:],'test','alias-1')
            row=dict(metric=METRIC,scope=scope,kind='test',group=k,native=k,fact=D('d'),decision=D('e'),verdict='ELIGIBLE',boundary=bp,authority=g['authority'],epoch=D('a'))
            cv=dict(schema='mc02-coverage/1',metric=METRIC,scope=scope,boundary=bp,authority=g['authority'],anchor=D('a'),head=None,at=NOW,complete=True,inventory=[pin(row)],proof=D('f'))
            plan=dict(boundary=(b,bp),grant=(g,gp),rows={k:row},coverage={scope:(cv,pin(cv))})
            self.assertRaisesRegex(ValueError,'unenrolled TEST SESSIONS producer scope',project,METRIC,empty()['lanes'][METRIC],plan,NOW,{})
        p,t,c=make(zero=True);self.assertEqual(credits(run(p,t,c),METRIC),{})
if __name__=='__main__':unittest.main()
