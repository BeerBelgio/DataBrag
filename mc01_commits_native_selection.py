"""Targeted native qualification of new selection endpoints, not repeat X2."""
import json, os, hashlib
from pathlib import Path
from mc01_candidate import DES,pin,require
from mc01_adapters import acquire_graph
from mc01_commits_dynamic import DynamicRest,BoundAdapter,x2_trust
from mc01_probe import CALLER
from recovery_workflow import PROBE
def main():
    c=json.loads(Path(__file__).with_name('MC01-X2-source-pins.json').read_text())
    t=x2_trust();rest=DynamicRest(t,pin(t),api_version='2022-11-28',live=True,token=lambda:os.environ['GH_TOKEN'])
    for r,s in sorted(c['sources'].items()):
        a=BoundAdapter(rest,r);g=acquire_graph(a,s['base'],expected_tip=s['merge'])
        p=a.lookup(g,s['merge']);require(p['number']==s['pr'],'native selection PR')
        with rest.binding(r,p['number'],s['base'],s['head'],s['merge']):
            path=a.base+'/actions/workflows/'+str(s['workflow'])+'/runs'
            rows=a.stable(lambda:a.runs_for(path,None if r==DES else 'pull_request_target'))
            matches=[x for x in rows if x['id']==s['run'] and x['head_sha']==s['head'] and x['run_attempt']==1 and x['conclusion']=='success']
            require(len(matches)==1,'exact native run selection')
            receipt=json.loads(c['receipts'][r])
            raw=rest.bytes_at(s['name'],s['head'],f"SYSTEM/ATTRIBUTION/mandates/pr-{p['number']}.json" if r==DES else f".des/attribution/mandates/pr-{p['number']}.json")
            require(hashlib.sha256(raw).hexdigest()==receipt['manifest_sha256'],'dynamic manifest bytes')
            if r!=DES:require(hashlib.sha256(rest.bytes_at(s['name'],s['base'],CALLER)).hexdigest()==receipt['caller_sha256'],'dynamic caller bytes')
        print('MC01_DYNAMIC_NATIVE_SELECTION '+r+' PASS',flush=True)
    print('MC01_DYNAMIC_SELECTION_RESULT '+json.dumps(dict(status='PASS',scope='NEW_SELECTION_ONLY_NO_CREDIT',sources=4,requests=rest.requests,original_log_reads=0,production_credits=0),sort_keys=True),flush=True)
if __name__=='__main__':main()
