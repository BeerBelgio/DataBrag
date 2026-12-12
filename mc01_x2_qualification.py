"""X2 authentic read-only integration of accepted I4 and X1 consumers.
All authority and boundary objects below are counterfactual, NEVER enrolment.
No storage, publisher, relay or renderer mutations. Historical disjunction is
NOT asserted: the observed pilot ranges precede the future authorised seal.
"""
import hashlib
import json
import os
from pathlib import Path
from copy import deepcopy
from adapters import Adapter
from mc01_candidate import DES, group, pin, require, project, shadow_overlay
from mc01_adapters import LOCATORS, acquire_graph
from mc01_crossrepo import CrossRepoProofs
from mc01_i4_integration import commits
from mc01_x2_transport import X2Rest, REGISTRY
from recovery_workflow import GitHubProofs, registry, preserved_receipt
from recovery_operational import validate_snapshot
from snapshot_provider import sha

AT = '2026-12-12T18:00:00Z'
START = '2026-12-11T00:00:00Z'
EXP = '2026-12-13T00:00:00Z'

def main():
    c = json.loads(Path(__file__).with_name('MC01-X2-source-pins.json').read_text())
    require(c['scope']=='COUNTERFACTUAL_ONLY_NO_CREDIT' and c['schema']=='mc01-x2-readonly-qualification/1','X2 scope')
    bindings = c['sources']
    rest = X2Rest(bindings,c['central'],budget=650,api_version='2022-11-28',
                  live=True,token=lambda:os.environ['GH_TOKEN'],min_remaining=100,
                  max_bytes=8*1024*1024)
    logs = []
    def receipt(adapter,job,label='AG03_PREMERGE_RECEIPT'):
        s = bindings[adapter.repo]
        expected_label = 'AG03_PREMERGE_RECEIPT' if adapter.repo==DES else 'MC01_CROSS_REPO_RECEIPT'
        require(job==s['job'] and label==expected_label and len(logs)<8,'X2 original job/budget')
        raw = preserved_receipt(adapter,job,label)
        require(isinstance(raw,str) and raw==c['receipts'][adapter.repo],'X2 original log unavailable or changed')
        logs.append((adapter.repo,job))
        return raw
    def des_blob(ref,path):
        return rest.bytes_at(LOCATORS[DES],ref,path)
    sources,activation,probe = registry(des_blob(c['central'],REGISTRY))
    require(probe==bindings[DES]['workflow'] and set(sources)==set(bindings),'X2 legacy registry')
    for rid,s in bindings.items():
        require(sources[rid]['locator']==s['name'],'X2 source pin')
    des = GitHubProofs(sources,activation,probe,des_blob,pin=c['central'],read_receipt=receipt)
    raw = Path(os.environ['X2_SNAPSHOT']).read_bytes()
    require(hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==c['snapshot_blob'],'X2 public seed blob')
    snapshot = validate_snapshot(raw,sha(raw))
    prior = snapshot['metrics']['COMMITS']
    require(prior['value']==1370 and prior['mode']=='BASELINE_ONLY' and
            snapshot['metrics']['MERGES']['value']==129 and snapshot['metrics']['MERGES']['mode']=='BASELINE_DELTA',
            'X2 seed checkpoint')
    core = dict(scopes={r:{'commit':{'head':s['merge']}} for r,s in bindings.items()},credits={'COMMITS':{}})
    # Independently verify immutable native graph and tree before using the plan.
    # These are observed past pilot ranges, not a new structural frontier.
    for r,s in sorted(bindings.items()):
        a=Adapter(rest,r,s['name'],max_pages=20)
        g=acquire_graph(a,s['base'],expected_tip=s['merge'])
        require(g.rows=={s['first']:[s['base']],s['head']:[s['first']],s['merge']:[s['base'],s['head']]},'X2 native graph')
        m=a.get(a.base+'/commits/'+s['merge']).body
        h=a.get(a.base+'/commits/'+s['head']).body
        require(m['commit']['tree']['sha']==h['commit']['tree']['sha'],'X2 native tree mismatch')
    print('X2_NATIVE_GRAPH_AND_TREE 4/4 PASS',flush=True)

    def inputs(zero):
        b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',
               scopes=[dict(repository=r,kind='commit',start=s['merge'] if zero else s['base'],
                            represented=[],review=[],
                            transition=sorted(group(r,'commit',x) for x in (s['first'],s['head'],s['merge'])) if zero else [],
                            proof=pin(['X2_TEST_ONLY_NOT_HISTORY_CERTIFICATE',r,zero,s['merge']]))
                       for r,s in sorted(bindings.items())])
        bp=pin(b)
        root=pin(['X2_COUNTERFACTUAL_NO_AUTHORITY',bp])
        grants={}; providers={}
        for r,s in bindings.items():
            original=json.loads(c['receipts'][r])
            e=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],
                   policy=original['policy_sha256'],verifier=original['verifier_sha256'],
                   authority=root,boundary=bp,start=START,expires=EXP)
            grants[r]=(e,pin(e))
            if r==DES: providers[r]=des
            else:
                t=dict(repository=r,authority=root,boundary=bp,central_ref=c['central'],
                       workflow_id=s['workflow'],policy=e['policy'],verifier=e['verifier'],
                       caller=original['caller_sha256'],reusable=original['reusable_sha256'])
                providers[r]=CrossRepoProofs(t,pin(t),des_blob,receipt)
        return b,bp,grants,providers

    def plan_projection(plan,previous,metric):
        return project('COMMITS',plan['boundary'],plan['boundary_pin'],plan['coverage'],
                       plan['coverage_pins'],previous,metric,AT)

    b,bp,grants,providers=inputs(False)
    plan=commits(rest,core,{'origins':{'COMMITS':{}}},b,bp,grants,providers,AT)
    p=plan_projection(plan,{},prior)
    require(p['status']=='QUALIFIED' and p['metric']['delta']==12 and p['metric']['value']==1382
            and len(plan['origins'])==4 and len(p['credits'])==12,'X2 integrated counterfactual')
    require(set(p['credits'])=={group(r,'commit',x) for r,s in bindings.items() for x in (s['first'],s['head'],s['merge'])},
            'X2 distinct native identities')
    print('X2_INTEGRATED_CONSUMER 4/4 PASS; 12 counterfactual identities',flush=True)
    replay_core=dict(core,credits={'COMMITS':p['credits']})
    original_providers={grants[r][1]:providers[r] for r in providers}
    replay=commits(rest,replay_core,{'origins':{'COMMITS':plan['origins']}},b,bp,grants,providers,AT,
                   original_providers=original_providers)
    p2=plan_projection(replay,p['credits'],p['metric'])
    require(replay==plan and p2==p,'X2 integrated replay drift')
    print('X2_INTEGRATED_REPLAY PASS',flush=True)

    z,zp,zg,zv=inputs(True)
    zero_plan=commits(rest,core,{'origins':{'COMMITS':{}}},z,zp,zg,zv,AT)
    zero=plan_projection(zero_plan,{},prior)
    require(zero['status']=='QUALIFIED' and zero['metric']['value']==1370 and zero['metric']['delta']==0
            and not zero['credits'] and not zero_plan['origins'],'X2 native no-new-graph projection')
    out,credit=shadow_overlay(snapshot,{'COMMITS':{},'RELEASES':{},'BUILDS':{}},{'COMMITS':lambda:zero})
    expected=deepcopy(snapshot);expected['metrics']['COMMITS']=zero['metric']
    require(out==expected and not any(credit.values()),'X2 other metric preservation')
    require(len(logs)==8 and all(logs.count((r,s['job']))==2 for r,s in bindings.items()),'X2 log coverage')
    print('MC01_X2_RESULT '+json.dumps(dict(status='PASS',scope='COUNTERFACTUAL_ONLY_NO_CREDIT',
          sources=4,identities=12,origins=4,replay='NOOP',zero_arithmetic=1370,
          hypothetical_increment=1382,unchanged_metrics=7,merges=129,rest_requests=rest.requests,
          original_log_reads=len(logs),production_credits=0,frontier='NOT_AUTHORIZED',
          historical_disjunction='NOT_PROVEN',writer='NOT_RUN'),sort_keys=True),flush=True)

if __name__=='__main__':main()
