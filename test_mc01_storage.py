import copy
import json
from pathlib import Path
import unittest
from mc01_candidate import *
from mc01_adapters import acquire_graph,acquire_des_pr,commit_coverage
from mc01_recovery import *
from test_mc01_adapters import START,B1,B2,M1,M2,Peer,ReplayProofs,E,OBS1,OBS2

class FixtureCodec:
    """Minimal deterministic peer; actual Recovery reader tested separately."""
    encode=staticmethod(encode)
    sha=staticmethod(lambda raw:hashlib.sha256(raw).hexdigest())
    def seal(self,p):return encode(dict(payload=p,sha256=pin(p)))
    def unseal(self,raw):
        x=json.loads(raw);return checked(x['payload'],x['sha256'])
    def read(self,files):
        s=self.unseal(files[STATE]);require('mc01' not in s,'legacy strict shape');self.validate(files[SNAPSHOT],s['snapshot']);return s
    def validate(self,raw,p):
        require(self.sha(raw)==p,'snapshot pin');return json.loads(raw)


def frozen(name):return dict(value=BASE[name],mode='BASELINE_ONLY',quality='FROZEN',baseline=dict(value=BASE[name]),delta=None)

def checkpoint(at,merges,head,codec):
    credits={k:{} for k in BASE}|{'MERGES':{str(i):dict(fact=pin(i),decision=pin([i]),native=pin(str(i))) for i in range(merges-119)}}
    metrics={k:frozen(k) for k in BASE}|{'MERGES':dict(value=merges,mode='BASELINE_DELTA'), 'PROJECTS':dict(value=10),'ACTIVITIES':dict(value=8)}
    d=dict(metrics=metrics,cutoff=at);raw=codec.encode(d)
    core=dict(authority=pin('legacy-authority'),standing=pin('standing03'),cutover=pin('cutover'),merge_boundary=pin('legacy-boundary'),
              credits=credits,scopes={r:{'commit':{'head':head if r==DES else START}} for r in SOURCES},snapshot=codec.sha(raw))
    return {STATE:codec.seal(core),SNAPSHOT:raw}


def plan(peer,at,prior_origins=()):
    graph=acquire_graph(peer,START);proofs=ReplayProofs();q1,a1=acquire_des_pr(peer,graph,21,proofs,E,pin(E),OBS1)
    q=q1;origins={pin(a1):a1}
    if peer.tip==M2:
        q2,a2=acquire_des_pr(peer,graph,22,proofs,E,pin(E),OBS2);q=q|q2;origins[pin(a2)]=a2
    b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',scopes=[dict(repository=r,kind='commit',represented=[],review=[],transition=[],proof=pin(['synthetic',r]),start=START) for r in SOURCES])
    cov={}
    for s in b['scopes']:
        r=s['repository'];g=graph
        if r!=DES:
            d=dict(repository=r,start=START,tip=START,known=[START],rows={});g=Graph(d,pin(d))
        cov[(r,'commit')]=commit_coverage(g,s,pin(b),q if r==DES else {},{},at)
    return dict(boundary=b,boundary_pin=pin(b),coverage=cov,coverage_pins={k:pin(v) for k,v in cov.items()},origins=origins)

class Storage(unittest.TestCase):
    def test_two_successors_with_legacy_progress_and_noop(self):
        c=FixtureCodec();before=checkpoint('2026-12-10T18:39:42Z',125,START,c)
        prep1=checkpoint(OBS1,126,M1,c);a=Peer(M1)
        one,out=overlay_prepared(before,prep1,{'COMMITS':plan(a,OBS1)},OBS1,c)
        self.assertEqual(out['COMMITS'],'QUALIFIED_ISOLATED');s1,e1,_,d1=read_versioned(one,c)
        self.assertEqual(d1['metrics']['COMMITS']['value'],1375);self.assertEqual(d1['metrics']['MERGES']['value'],126)
        # Simulate the legacy prepare result preserving new-lane last-good.
        prep2=checkpoint(OBS2,127,M2,c);core=c.read(prep2);doc=json.loads(prep2[SNAPSHOT]);core['credits']['COMMITS']=s1['credits']['COMMITS'];doc['metrics']['COMMITS']=d1['metrics']['COMMITS'];prep2[SNAPSHOT]=encode(doc);core['snapshot']=c.sha(prep2[SNAPSHOT]);prep2[STATE]=c.seal(core)
        a.tip=M2;two,out=overlay_prepared(one,prep2,{'COMMITS':plan(a,OBS2)},OBS2,c)
        s2,e2,legacy,d2=read_versioned(two,c)
        self.assertEqual(d2['metrics']['COMMITS']['value'],1379);self.assertEqual(d2['metrics']['MERGES']['value'],127)
        self.assertEqual({k:s2['credits']['COMMITS'][k] for k in s1['credits']['COMMITS']},s1['credits']['COMMITS'])
        self.assertEqual({k:e2['origins']['COMMITS'][k] for k in e1['origins']['COMMITS']},e1['origins']['COMMITS'])
        replay,_=overlay_prepared(two,legacy,{'COMMITS':plan(a,OBS2)},OBS2,c);self.assertEqual(replay,two)
        fallback,_=overlay_prepared(two,legacy,{},OBS2,c);self.assertEqual(fallback,two)
        with self.assertRaises(Blocked):c.read(two)
    def test_fault_isolated_from_merges(self):
        c=FixtureCodec();before=checkpoint('2026-12-10T18:39:42Z',125,START,c);after=checkpoint(OBS1,126,M1,c)
        p=plan(Peer(M1),OBS1);p['origins']={}
        out,result=overlay_prepared(before,after,{'COMMITS':p},OBS1,c)
        self.assertEqual(result['COMMITS'],'HOLD');s,e,_,d=read_versioned(out,c)
        self.assertEqual(d['metrics']['MERGES']['value'],126);self.assertEqual(d['metrics']['COMMITS']['value'],1370)
        self.assertFalse(e['origins']['COMMITS'])
    def test_archive_corruption_and_legacy_authority_drift(self):
        c=FixtureCodec();before=checkpoint('2026-12-10T18:39:42Z',125,START,c);after=checkpoint(OBS1,126,M1,c)
        out,_=overlay_prepared(before,after,{'COMMITS':plan(Peer(M1),OBS1)},OBS1,c)
        state=c.unseal(out[STATE]);state['mc01']['origins']['COMMITS'].clear()
        with self.assertRaises(Blocked):read_versioned(dict(out,**{STATE:c.seal(state)}),c)
        q=c.read(after);q['authority']=pin('not-authorized')
        with self.assertRaises(Blocked):overlay_prepared(before,dict(after,**{STATE:c.seal(q)}),{},OBS1,c)

if __name__=='__main__':unittest.main()
