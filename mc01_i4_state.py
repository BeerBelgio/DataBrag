"""Local-only prospective transaction. Existing v2 reader retained as inner codec.
No production authority, secret, dispatcher or remote writer. A separate
candidate grant pins the exact boundaries and legacy authority. The additional
archive is inside the existing sealed checkpoint, not a second database.
"""
from copy import deepcopy
from pathlib import Path
from mc01_candidate import checked, digest, pin, require, utc, SCOPES
from mc01_prospective import transition_from_checkpoint, freeze_transition, append_transition
from mc01_recovery import RecoveryCodec, read_versioned, overlay_prepared, STATE, SNAPSHOT

SCHEMA='mc01-prospective-state/1'; LANES=('COMMITS','RELEASES','BUILDS')

def read_i4(files, codec=None):
    c=codec or RecoveryCodec();payload=c.unseal(files[STATE]);p=payload.pop('mc01_prospective',None)
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]};core,ext,legacy,doc=read_versioned(inner,c)
    if p is None:p=dict(schema=SCHEMA,lanes={n:dict(archive={},sealed=None) for n in LANES})
    require(set(p)=={'schema','lanes'} and p['schema']==SCHEMA and set(p['lanes'])==set(LANES),'prospective state shape')
    for name,lane in p['lanes'].items():
        require(set(lane)=={'archive','sealed'},'transition lane shape')
        rows=lane['archive'];require(append_transition({},rows.values())==rows,'transition archive integrity')
        require(all((r['repository'],r['kind']) in SCOPES[name] for r in rows.values()),'transition scope')
        sealed=lane['sealed']
        if sealed is not None:
            require(set(sealed)=={'boundary','archive','archive_sha256'} and digest(sealed['boundary']) and checked(sealed['archive'],sealed['archive_sha256'])==rows,'sealed transition drift')
    return core,ext,legacy,doc,p,inner


def grant_checked(config,config_pin,core,at):
    a=checked(config,config_pin)
    require(a['schema']=='mc01-prospective-authority-candidate/1' and a['scope']=='ISOLATED_ONLY' and utc(a['start'])<=utc(at)<utc(a['expires']),'isolated authority inactive')
    for key in ('authority','standing','cutover','merge_boundary'):
        require(a['legacy'][key]==core.get(key),'legacy authority changed')
    require(set(a['boundaries'])<= {'COMMITS','RELEASES'} and set(a['enrollments'])==set(a['boundaries']) and digest(a['authority_root']),'candidate boundary scope')
    for name,pins in a['enrollments'].items():
        require(set(pins)=={r for r,k in SCOPES[name]} and all(digest(x) for x in pins.values()) and digest(a['boundaries'][name]),'enrollment pin inventory')
    return a


def advance_archive(p,core,prepared_core,boundaries,authority,at):
    out=deepcopy(p)
    for name,lane in out['lanes'].items():
        old=lane['archive'];sealed=lane['sealed'];entry=boundaries.get(name)
        if sealed is not None:
            require(entry is None or entry[1]==sealed['boundary'],'sealed boundary changed')
            continue
        # Observe before bootstrap and again after prepare, never silently
        # replace an observation with a later one or discard retired facts.
        def relevant(c):return {k:v for k,v in transition_from_checkpoint(c).items() if (v['repository'],v['kind']) in SCOPES[name]}
        prior=append_transition(old,relevant(core).values())
        if entry:
            b,bp=entry;checked(b,bp);require(authority['boundaries'].get(name)==bp,'boundary not approved in isolated authority')
            require(all(core['scopes'][s['repository']]['commit']['head']==s['start'] for s in b['scopes']),'bootstrap not at prior frontier')
            lane['sealed']=freeze_transition(old,prior,b,bp);lane['archive']=prior
        else:lane['archive']=append_transition(prior,relevant(prepared_core).values())
    return out


def actual_cycle(storage,seed,authority,authority_pin,transport,notice,catalog,at,plans,*,candidate,candidate_pin,boundaries,standing,signatures,workflow):
    from recovery_operational import prepare
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute() and Path(storage.address).is_dir() and not Path(storage.address).is_symlink(),'isolated local storage only')
    require(standing is not None and set(standing[0]['sources'])=={'1478953693'} and set(standing[0]['sources']['1478953693'])=={'merge'},'legacy MERGES-only standing')
    tip,previous=storage.current();require(tip is not None,'missing isolated checkpoint')
    core,ext,legacy,doc,p,inner=read_i4(previous)
    denied={}
    try:a=grant_checked(candidate,candidate_pin,core,at)
    except (ValueError,TypeError,KeyError):
        denied={n:'HOLD' for n in plans};a=dict(boundaries={});plans={};boundaries={}
    prepared=prepare(legacy,seed,authority,authority_pin,transport,notice,catalog,at,standing=standing,signatures=signatures,workflow=workflow)
    c=RecoveryCodec();new_core=c.read(prepared)
    # Boundary failure in one lane cannot suppress a valid MERGES transaction.
    # For an invalid boundary keep observing its transition, and HOLD the lane.
    approved={};outcomes=denied;archive=deepcopy(p)
    for name in LANES:
        single=dict(schema=SCHEMA,lanes={name:archive['lanes'][name]})
        try:
            candidate_boundary={name:boundaries[name]} if name in boundaries else {}
            updated=advance_archive(single,core,new_core,candidate_boundary,a,at)
            archive['lanes'][name]=updated['lanes'][name]
            if name in plans:
                sealed=archive['lanes'][name]['sealed'];require(sealed and a['boundaries'].get(name)==sealed['boundary'],'lane boundary not sealed')
                def plan(cstate,cdoc,n=name,s=sealed):
                    result=plans[n](cstate,cdoc) if callable(plans[n]) else plans[n]
                    require(result['boundary_pin']==s['boundary'] and result['enrollment_pins']==a['enrollments'][n],'projection enrollment mismatch')
                    for key,origin in result['origins'].items():
                        if key not in ext['origins'][n]:
                            e=origin['enrollment'];require(e['authority']==a['authority_root'] and pin(e)==a['enrollments'][n][e['repository']],'new origin not under candidate grant')
                    return result
                approved[name]=plan
        except (ValueError,TypeError,KeyError):
            outcomes[name]='HOLD'
            # Keep archive intact; an unsealed lane can still record observations.
            if archive['lanes'][name]['sealed'] is None:
                archive['lanes'][name]=advance_archive(single,core,new_core,{},a,at)['lanes'][name]
    result,qualified=overlay_prepared(inner,prepared,approved,at,_full_observation_at=at if notice is None else None);outcomes.update(qualified)
    payload=c.unseal(result[STATE]);result[STATE]=c.seal(dict(payload,mc01_prospective=archive));read_i4(result,c)
    head=storage.save(tip,result);require(storage.head()==head and storage.read(head)==result,'CAS readback');return head,outcomes
