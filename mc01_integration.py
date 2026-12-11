"""MC01-I3 acquisition plan; independent enrollment/boundary/proof inputs.
No live grants or remote writer. Unknown facts hold the lane.
"""
from mc01_candidate import (DES, SCOPES, checked, enrolled, pin, replay_origin, require)
from mc01_adapters import (LOCATORS, acquire_graph, acquire_des_pr, acquire_personal, commit_coverage)

def commit_plan(transport, core, ext, boundary, boundary_pin, enrollments, proof_providers, at, *, personal=None, crossrepo=None):
    """Complete REST graph and PR inventory; re-observe original grants."""
    from adapters import Adapter
    b=checked(boundary,boundary_pin)
    require(b['metric']=='COMMITS' and b['schema']=='mc01-boundary-candidate/1','commit boundary')
    scopes={(x['repository'],x['kind']):x for x in b['scopes']}
    require(set(scopes)==SCOPES['COMMITS'] and len(scopes)==len(b['scopes']),'scope inventory')
    old=ext['origins']['COMMITS'];by_pr={}
    for key,origin in old.items():
        checked(origin,key)
        if origin['kind']=='pr':
            p=origin['proof'];k=(p['repository'],p['pr'])
            require(k not in by_pr,'duplicate original PR')
            by_pr[k]=(key,origin)
    origins={};coverage={}
    for (r,kind),scope in sorted(scopes.items()):
        e,ep=enrollments[r];enrolled(e,ep,r,'commit',at)
        require(e['boundary']==boundary_pin,'enrollment boundary')
        a=Adapter(transport,r,LOCATORS[r],max_pages=20)
        graph=acquire_graph(a,scope['start'],expected_tip=core['scopes'][r]['commit']['head'])
        q={};merges={sha for sha in graph.first if len(graph.rows[sha])==2}
        if merges:
            rows=a.stable(lambda:a.pages(a.base+'/pulls',state='all',sort='updated',direction='desc')[0])
            actual=[p for p in rows if p.get('merged_at') and p.get('base',{}).get('ref')=='main' and p.get('merge_commit_sha') in merges]
            require(len(actual)==len(merges) and {p['merge_commit_sha'] for p in actual}==merges,'PR coverage')
            for p in sorted(actual,key=lambda p:p['number']):
                previous=by_pr.get((r,str(p['id'])))
                enroll,stamp=(previous[1]['enrollment'],previous[1]['at']) if previous else (e,at)
                route=acquire_des_pr if r==DES else (crossrepo or {}).get(r)
                require(route is not None and r in proof_providers,'source verifier not enrolled')
                found,origin=route(a,graph,p['number'],proof_providers[r],enroll,pin(enroll),stamp)
                if previous:
                    key,archive=previous
                    require(origin==archive,'original proof changed')
                    observed=dict(origin['proof'],graph=pin(graph.doc))
                    replay_origin('pr',archive,key,e,ep,at,observed_proof=observed,
                                  observed_pin=pin(observed),accepted=core['credits']['COMMITS'],graph=graph)
                require(not set(q)&set(found),'overlapping PR inventory')
                q.update(found);origins[pin(origin)]=origin
        for sha in sorted(set(graph.rows)-set(q)):
            require(sha in graph.first and len(graph.rows[sha])==1 and r in (personal or {}),'unresolved commit')
            require(not any(o['kind']=='personal' and o['proof']['repository']==r and o['proof']['sha']==sha for o in old.values()),'original personal standing required')
            standing,sp,lookup=personal[r]
            found,origin=acquire_personal(a,graph,sha,e,ep,standing,sp,lookup,at)
            q[sha]=found;origins[pin(origin)]=origin
        require(a.head()==graph.tip,'source moved after qualification')
        coverage[(r,kind)]=commit_coverage(graph,scope,boundary_pin,q,{},at)
    require(all(origins.get(k)==v for k,v in old.items()),'prior origin missing')
    return dict(boundary=b,boundary_pin=boundary_pin,coverage=coverage,
                coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins)
