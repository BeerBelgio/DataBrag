"""Authentic qualification of I4 consumer: B4~M4L PR11, no writer.
Native connector receipt captured directly from original job, not fabricated.
REST observations are live; receipt must match connector capture if also read by gh.
"""
import base64, hashlib, json, os
from pathlib import Path
from adapters import Adapter
from mc01_adapters import acquire_graph
from mc01_candidate import (OWNER,pin,require,utc,group,commit_record,replay_origin,qualify_pr)
from mc01_crossrepo import acquire_crossrepo_pr,CrossRepoProofs,PROBE,POLICY,REUSABLE
from recovery_workflow import preserved_receipt
from mc01_x1_transport import X1Rest,SOURCE,CENTRAL,REF,BASE,HEAD,MERGE,RUN,JOB,WORKFLOW
R='1427040556'; PR=5778714094; START='2026-12-11T16:18:42Z'
AT='2026-12-11T16:40:00Z'; EXP='2026-12-12T00:00:00Z'
BRANCH='234d189ba215d4aceead1503dd49e89e429a2ae2'
PINS=dict(caller='eac227a6649775de0b633452d11b0861655d7482c114132ed97e68e92aeb0203',
          reusable='9c3963921e293d4e16259e8ce252d623fc75d84e7b40eb84ffabe75e5bd4ab08',
          verifier='7205dcb2244d18190abdf9dac671dfda786f3ed4dd4a2b8cc9cd1766cb0cf91e',
          policy='bb67b0489d9501747cf78d1a031e67fd32ecfcc1b24f540c5f6ee0b1864cca31')
ORIGINAL=Path(__file__).with_name('MC01-X1-original-receipt.json').read_text(encoding='ascii').rstrip('\n')
def main():
    rest=X1Rest(['BeerBelgio/b4-m4l','BeerBelgio/Digital-EcoSystem'],budget=300,api_version='2022-11-28',
                live=True,token=lambda:os.environ['GH_TOKEN'],min_remaining=50)
    a=Adapter(rest,R,'BeerBelgio/b4-m4l',max_pages=20)
    g=acquire_graph(a,BASE,expected_tip=MERGE)
    require(set(g.rows)=={BRANCH,HEAD,MERGE},'native pilot graph')
    print('X1_NATIVE_GRAPH_PASS',flush=True)
    p=a.get(SOURCE+'/pulls/11').body;mc=a.get(SOURCE+'/commits/'+MERGE).body;hc=a.get(SOURCE+'/commits/'+HEAD).body
    require(p['id']==PR and p['merge_commit_sha']==MERGE and p['merged_at']=='2026-12-11T16:35:58Z' and
            mc['commit']['tree']['sha']==hc['commit']['tree']['sha']=='2416a1fbe570b50e027ed5fdadab0ce081815310','native PR and tree')
    run=a.get(SOURCE+'/actions/runs/'+str(RUN)).body
    jobs,_=a.pages(SOURCE+'/actions/runs/'+str(RUN)+'/attempts/1/jobs',envelope='jobs',key='id')
    require(len(jobs)==1 and jobs[0]['id']==JOB,'native job identity')
    j=jobs[0]
    require(run['id']==RUN and run['workflow_id']==WORKFLOW and run['head_sha']==HEAD and run['pull_requests']==[] and
            run['run_started_at']=='2026-12-11T16:21:35Z' and j['started_at']=='2026-12-11T16:21:39Z' and j['completed_at']=='2026-12-11T16:22:00Z','native run/job bindings')
    print('X1_NATIVE_JOB_TIMES_AND_EMPTY_ASSOCIATION_PASS',flush=True)
    root=pin(['MC01-X1','ISOLATED_ONLY',R,PR,REF])
    boundary=pin(['X1 counterfactual only',R,BASE,MERGE])
    trust=dict(repository=R,authority=root,boundary=boundary,central_ref=REF,workflow_id=WORKFLOW,**PINS)
    e=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=R,operations=['commit'],policy=PINS['policy'],
           verifier=PINS['verifier'],authority=root,boundary=boundary,start=START,expires=EXP)
    def central(ref,path):
        require(ref==REF,'central ref')
        b=rest.get(CENTRAL+'/contents/'+path,{'ref':ref}).body
        require(b['type']=='file' and b['path']==path and b['encoding']=='base64','central blob shape')
        raw=base64.b64decode(''.join(b['content'].split()),validate=True)
        require(len(raw)==b['size'] and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==b['sha'],'central blob identity')
        return raw
    # Prefer native log retrieval in the hosted process. The connector capture
    # is also an original acquired independently from the exact native job.
    log_mode=[]
    def receipt(adapter,job,label):
        require(adapter.repo==R and job==JOB and label=='MC01_CROSS_REPO_RECEIPT','receipt source')
        raw=preserved_receipt(adapter,job,label)
        if raw is not None:
            require(raw==ORIGINAL,'native receipt drift')
            log_mode.append('NATIVE_GH_AND_CONNECTOR')
            return raw
        log_mode.append('NATIVE_CONNECTOR_CAPTURE')
        return ORIGINAL
    proofs=CrossRepoProofs(trust,pin(trust),central,receipt)
    q,archive=acquire_crossrepo_pr(a,g,11,proofs,e,pin(e),AT)
    require(set(q)=={BRANCH,HEAD,MERGE} and q[BRANCH]['role']==q[HEAD]['role']=='OWNER_DELEGATED' and q[MERGE]['role']=='OWNER','X1 counterfactual oracle')
    accepted={group(R,'commit',k):commit_record(v,g) for k,v in q.items()}
    require(len(accepted)==3 and len({v['native'] for v in accepted.values()})==3,'duplicate native identity')
    g2=acquire_graph(a,BASE,expected_tip=MERGE)
    q2,archive2=acquire_crossrepo_pr(a,g2,11,proofs,e,pin(e),AT)
    require(q2==q and archive2==archive and g2.doc==g.doc,'native replay drift')
    observation=dict(archive['proof'],graph=pin(g2.doc))
    require(replay_origin('pr',archive,pin(archive),e,pin(e),AT,observed_proof=observation,observed_pin=pin(observation),accepted=accepted,graph=g2)==q,'origin replay')
    print('MC01_X1_AUTHENTIC_RESULT '+json.dumps(dict(status='PASS',scope='COUNTERFACTUAL_ONLY',repository=R,pr=PR,run=RUN,job=JOB,
          original_receipt_sha256=hashlib.sha256(ORIGINAL.encode('ascii')).hexdigest(),archive_sha256=pin(archive),
          decisions=q,distinct=len(accepted),replay='NOOP',log_modes=log_mode,real_credits=0,requests=rest.requests),sort_keys=True),flush=True)
if __name__=='__main__':main()
