"""Simulated wire only. Compare against an independent counter and the unobserved API."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from fc08_admission import acquire_once, ReadOnlyPilot
from memory import Blocked
from snapshot_provider import encode, sha
import test_fc08_binding
from transport import Wire


class SyntheticRun:
    def __init__(self):
        fixture = test_fc08_binding.BindingTest('test_seed_and_pin')
        fixture.setUp()
        self.fixture = fixture
        self.head = subprocess.check_output(['git','-C',str(Path(__file__).parent),'rev-parse','HEAD'],text=True).strip()
        self.go = encode(dict(operation='FC08-ONE-READ-ONLY',code_head=self.head,binding_sha256=fixture.pin,
                              cutoffs=fixture.t,expires_at='2099-01-01T00:00:00Z',delta_sha256=None))
        self.attempts = []
        self.replies = 0
        self.fault = ''
        self.preflights = 0

    def exchange(self, target, headers):
        self.attempts.append(target)
        if target == '/rate_limit':
            self.preflights += 1
        if self.fault=='timeout' and self.preflights==2:
            raise TimeoutError()
        q=dict(limit=5000,remaining=5000-len(self.attempts),reset=int(time.time())+3600)
        r=Wire(200,{},encode({'resources':{'core':q}})) if target=='/rate_limit' else self.fixture.mock.exchange(target,headers)
        r.headers.update({'Content-Type':'application/json','x-ratelimit-resource':'core',
                          **{'x-ratelimit-'+k:str(v) for k,v in q.items()}})
        if target!='/rate_limit':
            if self.fault=='malformed':del r.headers['x-ratelimit-reset']
            if self.fault=='reserve':r.headers['x-ratelimit-remaining']='900'
            if self.fault=='drift':
                r.headers.update({'x-ratelimit-remaining':'5000','x-ratelimit-reset':str(q['reset']-5)})
        self.replies+=1
        return r

    def acquire(self,folder,observer=None,token=lambda:'fictional'):
        with patch.object(socket.socket,'connect',side_effect=AssertionError('network forbidden')), \
             patch.object(ReadOnlyPilot,'_https',staticmethod(self.exchange)):
            return acquire_once(self.fixture.raw,self.fixture.pin,self.go,sha(self.go),
                                code_head=self.head,token=token,custody=folder,observer=observer)


class AuditTest(unittest.TestCase):
    def test_exact_bytes_and_counts(self):
        a,b=SyntheticRun(),SyntheticRun()
        events=[]
        with tempfile.TemporaryDirectory() as ta,tempfile.TemporaryDirectory() as tb:
            old=a.acquire(Path(ta).resolve())
            new=b.acquire(Path(tb).resolve(),lambda phase,**kw:events.append((phase,kw)))
        self.assertIs(type(new),bytes)
        self.assertEqual(old,new)
        self.assertEqual(a.attempts,b.attempts)
        self.assertEqual(b.preflights,4)
        self.assertEqual(len([1 for p,_ in events if p=='request_pending']),len(b.attempts))
        last={v['source_id']:v for p,v in events if p=='request_finished'}
        self.assertEqual(sum(r['attempts'] for r in last.values()),len(b.attempts))
        self.assertEqual(sum(r['responses'] for r in last.values()),b.replies)
        self.assertTrue(all(type(x) in (str,int,type(None)) for _,v in events for x in v.values()))
        self.assertEqual(events[-1][0],'acquisition_complete')

    def test_faults(self):
        for fault in ('timeout','malformed','reserve','drift'):
            with self.subTest(fault=fault),tempfile.TemporaryDirectory() as td:
                r=SyntheticRun();r.fault=fault;events=[]
                def observe(p,**v):events.append((p,v))
                if fault=='drift':
                    r.acquire(Path(td).resolve(),observe)
                    vals=[v for p,v in events if p=='request_finished' and v['RESET_CHANGED']]
                    self.assertTrue(any(v['allowance']<v['last_remaining'] for v in vals))
                    self.assertTrue(all(v['effective_reset']<=v['initial_reset'] for v in vals))
                else:
                    with self.assertRaises(Blocked):r.acquire(Path(td).resolve(),observe)
                    p,last=events[-1];self.assertEqual(p,'request_failed')
                    if fault=='timeout':
                        self.assertEqual((last['attempts'],last['responses'],last['last_remaining']),(1,0,None))
                    else:self.assertEqual((last['attempts'],last['responses']),(2,2))
                    self.assertEqual(r.preflights,2 if fault=='timeout' else 1)

    def test_observer_failure_stops(self):
        for phase,n in [('claimed',0),('source_started',0),('request_pending',0),('request_finished',1)]:
            with self.subTest(phase=phase),tempfile.TemporaryDirectory() as td:
                r=SyntheticRun()
                def fail(p,**kw):
                    if p==phase:raise OSError()
                with self.assertRaises(OSError):r.acquire(Path(td).resolve(),fail)
                self.assertEqual(n,len(r.attempts))
                self.assertEqual(len(list(Path(td).glob('*.used'))),1)
