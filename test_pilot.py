import json
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from fixture import Mock, T0, T1, BASE
from memory import Blocked
from transport import Wire
from pilot import PilotRest, run_pilot


class Exchange:
    def __init__(self, remaining=5000):
        self.f = Mock(); self.calls = []; self.remaining = remaining; self.reset = int(time.time()) + 3600
        self.status = 200; self.headers = {}; self.rate = None; self.preflight_headers = {}; self.raw_headers = None
    def __call__(self, target, headers):
        self.calls.append(target)
        if target == '/rate_limit':
            body = self.rate if self.rate is not None else {'resources': {'core': {'limit': 5000, 'remaining': self.remaining, 'reset': self.reset}}}
            h = {'Content-Type':'application/json','X-RateLimit-Resource':'core','X-RateLimit-Limit':'5000','X-RateLimit-Remaining':str(self.remaining),'X-RateLimit-Reset':str(self.reset)}
            h.update(self.preflight_headers)
            return Wire(200, h, json.dumps(body).encode())
        self.remaining -= 1
        u = urlsplit(target); q = {k:int(v[0]) if k in ('page','per_page') else v[0] for k,v in parse_qs(u.query).items()}
        r = self.f.get(u.path, q)
        h = {'Content-Type':'application/json','Link':r.link,'X-RateLimit-Resource':'core','X-RateLimit-Limit':'5000','X-RateLimit-Remaining':str(self.remaining),'X-RateLimit-Reset':str(self.reset)}
        h.update(self.headers)
        return Wire(self.status if self.status != 200 else r.status, h, json.dumps(r.body).encode(), self.raw_headers)


class PilotTests(unittest.TestCase):
    def make(self, e=None, budget=100, **kw):
        e = e or Exchange(); return PilotRest('demo/project', budget=budget, api_version='2022-11-28', exchange=e, **kw), e
    def test_preflight_required(self):
        p,e = self.make()
        with self.assertRaises(Blocked): p.get(BASE,{})
        self.assertEqual(e.calls,[]); self.assertTrue(p.stopped)
    def test_budget_includes_preflight(self):
        p,e = self.make(budget=2); p.preflight(); p.get(BASE,{})
        with self.assertRaises(Blocked): p.get(BASE,{})
        self.assertEqual(e.calls,['/rate_limit',BASE]); self.assertEqual(p.requests,2)
    def test_low_reserve(self):
        p,e = self.make(Exchange(1098))
        with self.assertRaises(Blocked): p.preflight()
        self.assertEqual(e.calls,['/rate_limit']); self.assertTrue(p.stopped)
    def test_malformed_quota(self):
        e=Exchange(); e.rate={'resources':{'core':{'limit':5000,'remaining':True,'reset':e.reset}}};p,_=self.make(e)
        with self.assertRaises(Blocked):p.preflight()
        self.assertEqual(p.requests,1)
    def test_repeated_preflight(self):
        p,e=self.make();p.preflight()
        with self.assertRaises(Blocked):p.preflight()
        self.assertEqual(len(e.calls),1)
    def test_wrong_scope(self):
        p,e=self.make();p.preflight()
        with self.assertRaises(Blocked):p.get('/repos/other/project',{})
        self.assertEqual(len(e.calls),1)
    def test_header_drift(self):
        for h in ({'X-RateLimit-Resource':'search'},{'X-RateLimit-Reset':'0'},{'X-RateLimit-Remaining':'999'},{'X-RateLimit-Remaining':'NaN'}):
            p,e=self.make();p.preflight();e.headers=h
            with self.assertRaises(Blocked):p.get(BASE,{})
            self.assertTrue(p.stopped);self.assertEqual(p.requests,2)
    def test_http_no_retry(self):
        for status in (403,404,429,500):
            p,e=self.make();p.preflight();e.status=status
            with self.assertRaises(Blocked):p.get(BASE,{})
            with self.assertRaises(Blocked):p.get(BASE,{})
            self.assertEqual(p.requests,2)
    def test_deadline(self):
        p,e=self.make();p.preflight();p.deadline=0
        with self.assertRaises(Blocked):p.get(BASE,{})
        self.assertEqual(len(e.calls),1)
    def test_live_no_approval(self):
        with self.assertRaises(Blocked):PilotRest('demo/project',budget=10,api_version='2022-11-28',live=True,token=lambda:'fixture-token')
    def test_live_fixed_token_mock_boundary(self):
        e=Exchange(); calls=[]
        def token():
            calls.append(True); return 'fixture-token'
        def wire(target, headers):
            self.assertEqual(headers['Authorization'],'Bearer fixture-token')
            w=e(target,headers)
            if target=='/rate_limit':w.headers.update({'X-RateLimit-Limit':'5000','X-RateLimit-Remaining':'5000'})
            return w
        with patch('transport.Rest._https',side_effect=wire):
            p=PilotRest('demo/project',budget=2,api_version='2022-11-28',live=True,approved=True,token=token)
            p.preflight();p.get(BASE,{})
        self.assertEqual(len(calls),1);self.assertNotIn('fixture-token',str(p.receipts))
    def test_no_change(self):
        p,e=self.make();times=iter([T0,T1]);r=run_pilot(p,'101',clock=lambda:next(times))
        self.assertEqual(r['status'],'OBSERVED_EQUIVALENCE');self.assertTrue(all(not v['observed_change'] for v in r['comparison'].values()))
        self.assertEqual(r['attempts'],len(e.calls));self.assertTrue(p.stopped)
        self.assertNotIn('demo/project',json.dumps(r));self.assertLess(r['passes']['DELTA']['attempts'],r['passes']['FULL']['attempts'])
    def test_changed(self):
        p,e=self.make();times=iter([T0,T1])
        def clock():
            t=next(times)
            if t==T1:e.f.advance()
            return t
        r=run_pilot(p,'101',clock=clock)
        self.assertEqual(r['status'],'OBSERVED_EQUIVALENCE');self.assertTrue(r['comparison']['commit']['observed_change']);self.assertTrue(r['comparison']['pr']['observed_change'])
    def test_budget_blocked(self):
        p,e=self.make(budget=3);r=run_pilot(p,'101',clock=lambda:T0)
        self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['comparison'],{});self.assertEqual(len(e.calls),3)
    def test_same_head_identity_mismatch(self):
        p,e=self.make();times=iter([T0,T1])
        def clock():
            t=next(times)
            if t==T1:e.f.commits[0]['author']=dict(id=99,login='another',type='User')
            return t
        r=run_pilot(p,'101',clock=clock)
        self.assertEqual(r['status'],'INCONCLUSIVE_MISMATCH');self.assertFalse(r['comparison']['commit']['equal'])

if __name__=='__main__':unittest.main()
