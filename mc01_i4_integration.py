"""I4 plan builders for the existing I3 actual prepare/overlay seam.
No production entrypoint. All configuration/pins are external trust inputs.
"""
from mc01_candidate import (DES, SCOPES, checked, enrolled, pin, require, replay_origin)
from mc01_adapters import (LOCATORS, acquire_graph, acquire_des_pr, acquire_personal, acquire_release, commit_coverage)
from mc01_crossrepo import acquire_crossrepo_pr
from mc01_prospective import require_marker_descendants, release_coverage


def commits(transport,core,ext,boundary,boundary_pin,enrollments,providers,at,*,original_providers=None,personal=None,original_personal=None):
    from adapters import Adapter
    b=checked(boundary,boundary_pin);require(b['metric']=='COMMITS','metric')
    scopes={(s['repository'],s['kind']):s for s in b['scopes']};require(set(scopes)==SCOPES['COMMITS'],'scope inventory')
    old=ext['origins']['COMMITS'];origins={};coverage={}
    by_pr={};by_personal={}
    for key,a in old.items():
        checked(a,key);p=a['proof'];r=p['repository']
        table,identity=(by_pr,p['pr']) if a['kind']=='pr' else (by_personal,p['sha'])
        require((r,identity) not in table,'old origin alias');table[(r,identity)]=(key,a)
    for (r,kind),s in sorted(scopes.items()):
        e,ep=enrollments[r];enrolled(e,ep,r,'commit',at);require(e['boundary']==boundary_pin,'boundary enrollment')
        a=Adapter(transport,r,LOCATORS[r],max_pages=20);g=acquire_graph(a,s['start'],expected_tip=core['scopes'][r]['commit']['head']);require_marker_descendants(g)
        q={};merges={sha for sha in g.first if len(g.rows[sha])==2}
        if merges:
            prs=a.stable(lambda:a.pages(a.base+'/pulls',state='all',sort='updated',direction='desc')[0])
            selected=[p for p in prs if p.get('merged_at') and p.get('base',{}).get('ref')=='main' and p.get('merge_commit_sha') in merges]
            require(len(selected)==len(merges) and {p['merge_commit_sha'] for p in selected}==merges,'PR coverage')
            for p in sorted(selected,key=lambda p:p['number']):
                prior=by_pr.get((r,str(p['id'])));grant,stamp=(prior[1]['enrollment'],prior[1]['at']) if prior else (e,at)
                provider=(original_providers or {}).get(pin(grant)) if prior else providers.get(r)
                require(provider is not None,'original verifier enrollment unavailable')
                route=acquire_des_pr if r==DES else acquire_crossrepo_pr
                found,origin=route(a,g,p['number'],provider,grant,pin(grant),stamp)
                if prior:
                    require(origin==prior[1],'PR original drift');observed=dict(origin['proof'],graph=pin(g.doc))
                    replay_origin('pr',origin,prior[0],e,ep,at,observed_proof=observed,observed_pin=pin(observed),accepted=core['credits']['COMMITS'],graph=g)
                require(not set(q)&set(found),'PR overlap');q.update(found);origins[pin(origin)]=origin
        for sha in sorted(set(g.rows)-set(q)):
            require(sha in g.first and len(g.rows[sha])==1,'unresolved commit')
            prior=by_personal.get((r,sha));grant,stamp=(prior[1]['enrollment'],prior[1]['at']) if prior else (e,at)
            item=(original_personal or {}).get(prior[0]) if prior else (personal or {}).get(r)
            require(item is not None,'personal standing unavailable');standing,sp,lookup=item
            found,origin=acquire_personal(a,g,sha,grant,pin(grant),standing,sp,lookup,stamp)
            if prior:
                require(origin==prior[1],'personal original drift');observed=origin['proof']
                replay_origin('personal',origin,prior[0],e,ep,at,observed_proof=observed,observed_pin=pin(observed),accepted=core['credits']['COMMITS'],graph=g)
            q[sha]=found;origins[pin(origin)]=origin
        require(a.head()==g.tip,'source moved');coverage[(r,kind)]=commit_coverage(g,s,boundary_pin,q,{},at)
    require(all(origins.get(k)==v for k,v in old.items()),'old origins lost')
    return dict(boundary=b,boundary_pin=boundary_pin,coverage=coverage,coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins,enrollment_pins={r:ep for r,(_,ep) in enrollments.items()})


def releases(transport,core,ext,boundary,boundary_pin,enrollments,providers,bootstraps,archives,at,*,original_providers=None):
    from adapters import Adapter
    b=checked(boundary,boundary_pin);require(b['metric']=='RELEASES','metric')
    scopes={(s['repository'],s['kind']):s for s in b['scopes']};require(set(scopes)==SCOPES['RELEASES'],'scope inventory')
    old=ext['origins']['RELEASES'];origins={};coverage={};by_id={}
    for key,o in old.items():
        checked(o,key);p=o['proof'];k=(p['repository'],p['release']);require(k not in by_id,'release origin alias');by_id[k]=(key,o)
    for (r,kind),s in sorted(scopes.items()):
        e,ep=enrollments[r];enrolled(e,ep,r,'release',at);require(e['boundary']==boundary_pin,'boundary enrollment')
        a=Adapter(transport,r,LOCATORS[r],max_pages=20);g=acquire_graph(a,s['start'],expected_tip=core['scopes'][r]['commit']['head'])
        bootstrap,bp,denied=bootstraps[r];archive,ap=archives[r];checked(archive,ap)
        q={}
        for event in archive['events']:
            native=event['id'];prior=by_id.get((r,native));grant,stamp=(prior[1]['enrollment'],prior[1]['at']) if prior else (e,at)
            provider=(original_providers or {}).get(pin(grant)) if prior else providers.get(r)
            require(provider is not None,'original publication verifier unavailable')
            found,origin=acquire_release(a,g,native,provider,grant,pin(grant),stamp)
            p=origin['proof'];require(p['target']==event['target'] and p['tag']==event['tag'] and p['at']==event['at'],'original publication inventory mismatch')
            if prior:
                require(origin==prior[1],'release original drift')
                observed=dict(repository=r,id=native,tag=p['tag'],target=p['target'],draft=False,prerelease=False,reachable=True,published_at=p['at'])
                replay_origin('release',origin,prior[0],e,ep,at,observed_proof=p,observed_pin=pin(p),accepted=core['credits']['RELEASES'],row=observed)
            q[native]=dict(found,verdict='ELIGIBLE');origins[pin(origin)]=origin
        coverage[(r,kind)]=release_coverage(a,g,s,boundary_pin,bootstrap,bp,denied,archive,ap,q,at)
    require(all(origins.get(k)==v for k,v in old.items()),'old release origins lost')
    return dict(boundary=b,boundary_pin=boundary_pin,coverage=coverage,coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins,enrollment_pins={r:ep for r,(_,ep) in enrollments.items()})
