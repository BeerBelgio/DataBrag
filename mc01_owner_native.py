"""Independent read-only acquisition of original owner release job evidence.

A notice is never proof. Only native attempt 1, exact retained workflow bytes,
original log, complete stable run enumeration, release/tag readback and ancestry
can produce the proof passed to the existing shared CAS.
"""
import json
from mc01_candidate import OWNER, native_id, oid, require, utc
from mc01_milestones import REGISTRY
from mc01_owner_release import LABEL, _unique, verify_original
from recovery_workflow import reaches

def acquire(adapter, proofs, row, tag, c, start, at, historical=()):
    r=c['repository'];target=tag['target']
    require(adapter.repo==r and adapter.name==REGISTRY[r] and native_id(row['id'])
            and oid(target) and utc(start)<utc(row['published_at'])<=utc(at),'native owner scope')
    def guard():
        g=adapter.guard();p=g['payload']
        require(g['id']==r and p['full_name']==adapter.name and p['private'] is False
                and p['archived'] is False and p['default_branch']=='main','native owner repository')
        return g
    # The caller supplies only configurations from the sealed, contiguous
    # technical history. All receipt and authority pins except provider must
    # match the current configuration; do not broaden native run discovery.
    candidates={c['workflow_sha']:c}
    for old in historical:
        provider=old['workflow_sha']
        require(oid(provider) and provider not in candidates
                and dict(old,workflow_sha=c['workflow_sha'])==c,
                'incompatible historical owner provider')
        candidates[provider]=old
    before=guard();head=adapter.head()
    def readback():
        x=adapter.get(adapter.base+'/releases/'+row['id']).body
        current=dict(id=str(x['id']),tag=x['tag_name'],draft=x['draft'],
                     prerelease=x['prerelease'],published_at=x['published_at'])
        require(current==row,'native release drift')
        ref=adapter.get(adapter.base+'/git/ref/tags/'+row['tag']).body
        obj=ref['object']
        require(ref['ref']=='refs/tags/'+row['tag'] and obj['type']==tag['type'] and obj['sha']==tag['sha'],
                'native tag drift')
        seen=set()
        while obj['type']=='tag':
            sha=obj['sha'];require(oid(sha) and sha not in seen and len(seen)<8,'annotated tag chain')
            seen.add(sha);v=adapter.get(adapter.base+'/git/tags/'+sha).body
            require(v['sha']==sha,'annotated tag identity');obj=v['object']
        require(obj['type']=='commit' and obj['sha']==target and reaches(adapter,target,head),'native tag ancestry')
    readback()
    reusable=proofs.read_blob(c['receipt_ref'],c['receipt_reusable'])
    def listing():
        rows,meta=adapter.pages(adapter.base+'/actions/workflows/'+c['receipt_workflow']+'/runs',
                               envelope='workflow_runs',event='release',created=start+'..'+at)
        require(meta['total_count']==len(rows) and len(rows)<1000,'owner original run cap')
        return sorted(rows,key=lambda x:x['id'])
    rows=adapter.stable(listing);matches=[];uncertain=False
    for listed in rows:
        if listed.get('head_sha')!=target or listed.get('actor',{}).get('id')!=OWNER:continue
        path=adapter.base+'/actions/runs/'+str(listed['id']);run=adapter.get(path).body
        require(run['id']==listed['id'] and run['created_at']==listed['created_at']
                and run['head_sha']==target and run['actor']['id']==OWNER,'owner run drift')
        if run['run_attempt']!=1:run=adapter.get(path+'/attempts/1').body
        require(run['id']==listed['id'] and run['created_at']==listed['created_at']
                and run['head_sha']==target and run['run_attempt']==1
                and run['actor']['id']==OWNER,'original owner attempt drift')
        if run['status']!='completed':
            uncertain=True;continue
        if run['conclusion']!='success':continue
        jobs,_=adapter.pages(path+'/attempts/1/jobs',envelope='jobs',key='id')
        jobs=[j for j in jobs if j['name']==c['receipt_job']]
        require(len(jobs)==1,'original owner receipt job count')
        j=jobs[0]
        if j['conclusion']!='success':
            uncertain=True;continue
        raw=proofs.read_receipt(adapter,j['id'],LABEL)
        if raw is None:
            uncertain=True;continue
        d=json.loads(raw,object_pairs_hook=_unique)
        if d.get('release')!=row['id']:continue
        provider=d.get('provider')
        require(type(provider) is str and provider in candidates,'owner receipt provider not admitted')
        original=candidates[provider]
        caller=proofs.read_source_blob(adapter,run['head_sha'],original['receipt_caller'])
        matches.append(verify_original(raw,run,j,row,tag,caller,reusable,original,start,at,reachable=True))
    require(len(matches)<=1,'ambiguous original owner receipts')
    require(adapter.stable(listing)==rows and adapter.head()==head and guard()==before,'owner original scan drift')
    readback()
    return matches[0] if len(matches)==1 and not uncertain else None
