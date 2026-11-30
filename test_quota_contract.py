"""Synthetic DB-QUOTA-001 contract tests. No real networking."""
import json
import time
import unittest
from unittest.mock import patch
from fixture import BASE, T0, T1
from memory import Blocked
from pilot import PilotRest, run_pilot
from test_pilot import Exchange
from transport import Wire


def make(e=None, budget=100):
    e = e or Exchange()
    return PilotRest('demo/project', budget=budget, api_version='2022-11-28', exchange=e), e


class PassiveObserver(PilotRest):
    """Offline-only diagnostic adapter. Decisions remain entirely in PilotRest."""
    def __init__(self, *args, **kwargs):
        if kwargs.get('live') or kwargs.get('token') is not None:
            raise ValueError('offline observer only')
        self.observations = []
        super().__init__(*args, **kwargs)

    def _record(self, outcome):
        self.observations.append(dict(outcome=outcome, attempts=self.requests,
                                      **self.quota_diagnostics()))

    def preflight(self):
        try:
            result = super().preflight()
        except Blocked:
            self._record('BLOCKED'); raise
        self._record('PASS'); return result

    def get(self, path, q):
        try:
            result = super().get(path, q)
        except Blocked:
            self._record('BLOCKED'); raise
        self._record('PASS'); return result


class QuotaContract(unittest.TestCase):
    def blocked(self, p, e, *, pre=False, reason=None):
        f = p.preflight if pre else lambda: p.get(BASE,{})
        with self.assertRaises(Blocked): f()
        self.assertTrue(p.stopped)
        if reason: self.assertEqual(p.quota_reason, reason)
        before = (p.requests, list(e.calls))
        with self.assertRaises(Blocked): p.get(BASE,{})
        self.assertEqual((p.requests,e.calls),before)

    def test_remaining_increase_never_restores_allowance(self):
        p,e=make(Exchange(4995)); p.preflight(); e.headers={'X-RateLimit-Remaining':'4998'}
        p.get(BASE,{}); self.assertEqual(p.quota['remaining'],4998); self.assertEqual(p.allowance,4994)
        e.headers={'X-RateLimit-Remaining':'4800'}; p.get(BASE,{}); self.assertEqual(p.allowance,4800)
        e.headers={'X-RateLimit-Remaining':'4999'}; p.get(BASE,{}); self.assertEqual(p.allowance,4799)
        self.assertEqual(p.quota_drift['REMAINING_INCREASED'],2)

    def test_limit_rise_then_fall_keeps_floor(self):
        p,e=make();p.preflight();e.headers={'X-RateLimit-Limit':'6000'};p.get(BASE,{})
        self.assertEqual(p.protected_floor,1200)
        e.headers={'X-RateLimit-Limit':'4000','X-RateLimit-Remaining':'3500'};p.get(BASE,{})
        self.assertEqual((p.protected_floor,p.allowance,p.quota['limit']),(1200,3500,4000))

    def test_limit_decrease_raises_no_allowance(self):
        p,e=make();p.preflight();e.headers={'X-RateLimit-Limit':'4000','X-RateLimit-Remaining':'3500'}
        p.get(BASE,{});self.assertEqual(p.allowance,3500);self.assertEqual(p.protected_floor,1000)

    def test_reset_earlier_then_later_never_extends(self):
        p,e=make();p.preflight();e.headers={'X-RateLimit-Reset':str(int(time.time())+60)};p.get(BASE,{})
        t,d=p.effective_reset,p.quota_deadline
        e.headers={'X-RateLimit-Reset':str(e.reset+3600)};p.get(BASE,{})
        self.assertEqual(p.effective_reset,t);self.assertLessEqual(p.quota_deadline,d)

    def test_preflight_mismatch(self):
        e=Exchange(4900);e.preflight_headers={'X-RateLimit-Limit':'6000','X-RateLimit-Remaining':'5000','X-RateLimit-Reset':str(e.reset+50)}
        p,_=make(e);q=p.preflight();self.assertEqual(q['remaining'],5000);self.assertEqual(p.allowance,4900)
        self.assertEqual(p.protected_floor,1200);self.assertEqual(p.effective_reset,e.reset)
        self.assertEqual(set(p.quota_drift.values()),{1})

    def test_preflight_header_lower(self):
        e=Exchange();e.preflight_headers={'X-RateLimit-Remaining':'1098'};p,_=make(e)
        self.blocked(p,e,pre=True,reason='QUOTA_RESERVE_INSUFFICIENT')

    def test_body_lower_than_header(self):
        e=Exchange(1098);e.preflight_headers={'X-RateLimit-Remaining':'5000'};p,_=make(e)
        self.blocked(p,e,pre=True,reason='QUOTA_RESERVE_INSUFFICIENT')

    def test_noncore_preflight(self):
        e=Exchange();e.preflight_headers={'X-RateLimit-Resource':'search'};p,_=make(e)
        self.blocked(p,e,pre=True,reason='QUOTA_RESOURCE')

    def test_invalid_core_shape(self):
        for body in ({}, {'resources':{}}, {'resources':{'core':None}}, {'resources':{'core':{'limit':5000}}}):
            with self.subTest(body=body):
                e=Exchange();e.rate=body;p,_=make(e);self.blocked(p,e,pre=True,reason='CORE_INVALID')

    def test_invalid_headers_and_values(self):
        for key,value,reason in [('Limit','0','QUOTA_VALUES_INVALID'),('Remaining','5001','QUOTA_VALUES_INVALID'),('Remaining','-1','QUOTA_HEADERS_INVALID'),('Limit','NaN','QUOTA_HEADERS_INVALID'),('Reset','0','QUOTA_WINDOW_EXPIRED'),('Reset','9'*21,'QUOTA_HEADERS_INVALID'),('Remaining',None,'QUOTA_HEADERS_INVALID'),('Resource','search','QUOTA_RESOURCE')]:
            for pre in (True,False):
                with self.subTest(key=key,value=value,pre=pre):
                    p,e=make()
                    if not pre:p.preflight()
                    setattr(e,'preflight_headers' if pre else 'headers',{'X-RateLimit-'+key:value})
                    self.blocked(p,e,pre=pre,reason=reason)

    def test_missing_header_each(self):
        for field in ('Limit','Remaining','Reset','Resource'):
            for pre in (True,False):
                e=Exchange()
                def wire(target, headers):
                    w=e(target,headers)
                    if (target=='/rate_limit')==pre:del w.headers['X-RateLimit-'+field]
                    return w
                p=PilotRest('demo/project',budget=100,api_version='2022-11-28',exchange=wire)
                if not pre:p.preflight()
                self.blocked(p,e,pre=pre,reason='QUOTA_HEADERS_INVALID')

    def test_duplicate_raw_exact_and_casefold(self):
        for pre in (True,False):
            for key in ('X-RateLimit-Remaining','x-ratelimit-remaining','X-RateLimit-Resource'):
                e=Exchange()
                def wire(target,headers):
                    w=e(target,headers)
                    if (target=='/rate_limit')==pre:
                        raw=tuple(w.headers.items())+((key,next(v for k,v in w.headers.items() if k.lower()==key.lower())),)
                        return Wire(w.status,dict(raw),w.body,raw)
                    return w
                p=PilotRest('demo/project',budget=100,api_version='2022-11-28',exchange=wire)
                if not pre:p.preflight()
                self.blocked(p,e,pre=pre,reason='QUOTA_HEADERS_DUPLICATE')

    def test_live_boundary_preserves_raw_duplicate(self):
        e=Exchange();raw=list(e('/rate_limit',{}).headers.items());raw.append(('X-RateLimit-Remaining','5000'))
        with patch('transport.http.client.HTTPSConnection') as conn:
            r=conn.return_value.getresponse.return_value;r.status=200;r.getheaders.return_value=raw;r.read.return_value=b'{}'
            p=PilotRest('demo/project',budget=2,api_version='2022-11-28',live=True,approved=True,token=lambda:'fictional-token')
            with self.assertRaises(Blocked):p.preflight()
            self.assertEqual(p.quota_reason,'QUOTA_HEADERS_DUPLICATE');self.assertEqual(p.requests,1)
            self.assertTrue(p.stopped);conn.return_value.close.assert_called_once()

    def test_reserve_entire_budget(self):
        p,e=make();p.preflight();e.headers={'X-RateLimit-Remaining':'1097'}
        self.blocked(p,e,reason='QUOTA_RESERVE_INSUFFICIENT')

    def test_floor_rise_can_block(self):
        p,e=make(Exchange(1200));p.preflight();e.headers={'X-RateLimit-Limit':'6000'}
        self.blocked(p,e,reason='QUOTA_RESERVE_INSUFFICIENT')

    def test_exact_reserve_and_101st(self):
        p,e=make(Exchange(1099));p.preflight()
        for i in range(99):p.get(BASE,{})
        self.assertEqual((p.requests,p.allowance,p.protected_floor),(100,1000,1000))
        self.blocked(p,e);self.assertEqual(len(e.calls),100)

    def test_old_window_expiry_between_requests(self):
        p,e=make();p.preflight();p.effective_reset=int(time.time())-1
        self.blocked(p,e,reason='QUOTA_WINDOW_EXPIRED');self.assertEqual(p.requests,1)

    def test_rollover_during_request(self):
        with patch('pilot.time.time',return_value=1000),patch('pilot.time.monotonic',return_value=10) as mono:
            e=Exchange();e.reset=1005
            def wire(target,headers):
                w=e(target,headers)
                if target!='/rate_limit':
                    mono.return_value=16;w.headers['X-RateLimit-Reset']='9000'
                return w
            p=PilotRest('demo/project',budget=3,api_version='2022-11-28',exchange=wire);p.preflight()
            self.blocked(p,e,reason='QUOTA_WINDOW_EXPIRED');self.assertEqual(p.requests,2)

    def test_wall_backwards_does_not_extend(self):
        with patch('pilot.time.time',return_value=1000) as wall,patch('pilot.time.monotonic',return_value=10) as mono:
            e=Exchange();e.reset=1010;p,_=make(e);p.preflight();d=p.quota_deadline
            wall.return_value=900;mono.return_value=11;p.get(BASE,{});self.assertEqual(p.quota_deadline,d)
            mono.return_value=21;self.blocked(p,e,reason='QUOTA_WINDOW_EXPIRED')

    def test_clock_monotone_regression(self):
        with patch('pilot.time.monotonic',return_value=10) as mono:
            p,e=make();p.preflight();mono.return_value=9;self.blocked(p,e,reason='CLOCK_INVALID')

    def test_http_and_retry_after(self):
        for status in (301,401,403,429,500):
            p,e=make();p.preflight();e.status=status;self.blocked(p,e);self.assertEqual(p.requests,2)
        p,e=make();p.preflight();e.headers={'Retry-After':'60'};self.blocked(p,e);self.assertEqual(p.requests,2)

    def test_timeout_no_retry(self):
        e=Exchange()
        def wire(target,headers):
            if target!='/rate_limit':e.calls.append(target);raise TimeoutError('private fictional content')
            return e(target,headers)
        p=PilotRest('demo/project',budget=100,api_version='2022-11-28',exchange=wire);p.preflight();self.blocked(p,e)
        self.assertEqual(p.requests,2)

    def test_observer_equivalence_and_sanitized(self):
        for fail in (False,True):
            es=[Exchange(),Exchange()]; es[1].reset=es[0].reset; out=[]; pilots=[]
            for cls,e in zip((PilotRest,PassiveObserver),es):
                e.headers={'X-RateLimit-Remaining':'1097' if fail else '5000'}
                p=cls('demo/project',budget=100,api_version='2022-11-28',exchange=e);pilots.append(p)
                times=iter([T0,T1]);r=run_pilot(p,'101',clock=lambda:next(times));out.append(r)
            for k in ('status','phase','comparison','attempts','initial_quota','last_quota','quota_policy','quota_diagnostics'):
                self.assertEqual(out[0][k],out[1][k])
            self.assertEqual(es[0].calls,es[1].calls)
            self.assertEqual(pilots[0].quota_diagnostics(),pilots[1].quota_diagnostics())
            self.assertEqual(out[0]['status'],'BLOCKED' if fail else 'OBSERVED_EQUIVALENCE')
            report=json.dumps(pilots[1].observations)
            for secret in ('demo/project','Authorization','X-RateLimit','payload','fictional-token'):
                self.assertNotIn(secret,report)

if __name__=='__main__':unittest.main()
