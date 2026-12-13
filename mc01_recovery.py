"""Versioned Recovery storage seam, isolated only (no live entrypoint).

The existing checkpoint/snapshot file inventory and CAS writer are reused.
The versioned reader strips the extension only in memory to invoke the old
reader/prepare; the durable extension is never discarded for rollback.
The old unmodified reader cannot read a versioned checkpoint directly.
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
from mc01_candidate import (Blocked, BASE, SCOPES, checked, credit_record, enrolled, group,
                            oid, origin_digest, pin, project, require, utc)

STATE='checkpoint.json'; SNAPSHOT='snapshots/current.json'
SCHEMA='mc01-recovery-candidate/2'; LANES=('COMMITS','RELEASES')

class RecoveryCodec:
    """Use actual Recovery contracts; imported lazily for standalone tests."""
    def __init__(self):
        from recovery_git import sealed, unseal
        from recovery_operational import read_state, validate_snapshot
        from snapshot_provider import encode, sha
        self.seal=sealed;self.unseal=unseal;self.read=read_state
        self.validate=validate_snapshot;self.encode=encode;self.sha=sha


def origin_records(archive):
    """Re-derive immutable credited records from retained public proof envelope.

    This is storage integrity validation, not authentication of the archive.
    Authentication and boundary qualification remain required before adoption.
    """
    k=archive['kind']; p=archive['proof']; e=archive['enrollment']; at=archive['at']; r=e['repository']
    op={'pr':'commit','personal':'commit','release':'release'}[k]
    enrolled(e,pin(e),r,op,at)
    require(p['repository']==r and p['authority']==e['authority'] and p['boundary']==e['boundary'], 'origin binding')
    def record(identity,native,fingerprint,decision):
        return group(r,op,identity),dict(fact=fingerprint,decision=decision,native=group(r,op,native))
    if k=='pr':
        require('graph' not in p and utc(p['merged_at'])<=utc(at) and p['inventory']==pin(sorted(p['commits'])), 'PR archive shape')
        root=origin_digest('pr',p); out={}
        for sha,c in p['commits'].items():
            require(oid(sha) and len(c['parents'])==1 and oid(c['parents'][0]),'PR archive parent')
            key,val=record(sha,sha,pin([sha,c['parents']]),pin([root,sha]));out[key]=val
        sha=p['merge']; require(oid(sha) and sha not in p['commits'] and p['head'] in p['commits'],'wrapper archive')
        key,val=record(sha,sha,pin([sha,[p['base'],p['head']]]),pin([root,sha,sorted(p['commits'])]));out[key]=val
        return 'COMMITS',out
    if k=='personal':
        sha=p['sha'];parent=archive['parent'];require(oid(sha) and oid(parent),'personal archive parent')
        return 'COMMITS',dict([record(sha,sha,pin([sha,[parent]]),origin_digest('personal',p))])
    require(k=='release' and utc(p['at'])<=utc(at),'release archive')
    return 'RELEASES',dict([record(p['tag'],p['release'],pin([r,p['release'],p['tag'],p['target'],p['at']]),origin_digest('release',p))])


def validate_origins(origins, credits, name):
    derived={}
    for key,a in origins.items():
        checked(a,key);metric,records=origin_records(a)
        require(metric==name and not set(derived)&set(records),'origin overlap')
        derived.update(records)
    require(derived==credits,'archive/credits binding')


def read_versioned(files, codec=None):
    c=codec or RecoveryCodec()
    require(set(files)=={STATE,SNAPSHOT},'state file inventory')
    payload=c.unseal(files[STATE]); ext=payload.get('mc01');core={k:v for k,v in payload.items() if k!='mc01'}
    legacy={STATE:c.seal(core),SNAPSHOT:files[SNAPSHOT]};state=c.read(legacy)
    require(state==core,'legacy reader mismatch')
    if ext is None:
        require(all(not core['credits'][n] for n in LANES),'unbound non-MERGES legacy credit')
        ext=dict(schema=SCHEMA,mode='ISOLATED_CANDIDATE',origins={n:{} for n in LANES})
    require(set(ext)=={'schema','mode','origins'} and ext['schema']==SCHEMA and ext['mode']=='ISOLATED_CANDIDATE' and set(ext['origins'])==set(LANES),'versioned state contract')
    for n in LANES:validate_origins(ext['origins'][n],core['credits'][n],n)
    doc=c.validate(files[SNAPSHOT],core['snapshot'])
    for n in LANES:
        require(all(utc(a['at'])<=utc(doc['cutoff']) for a in ext['origins'][n].values()),'origin after snapshot')
        m=doc['metrics'][n];require(m['value']==BASE[n]+len(core['credits'][n]) and
              (m['mode']=='BASELINE_DELTA' and m['delta']==len(core['credits'][n]) or
               m['mode']=='BASELINE_ONLY' and not core['credits'][n] and m['delta'] is None),'snapshot credit binding')
    return core,ext,legacy,doc


def preserve(old,new):
    for k in ('authority','standing','cutover','merge_boundary'):
        require(old.get(k)==new.get(k),'legacy authority/boundary changed; separate migration gate')
    for name,credits in old['credits'].items():
        require(all(new['credits'][name].get(k)==v for k,v in credits.items()),'prior credit drift')
        if name!='MERGES':require(new['credits'][name]==credits,'unexpected legacy adoption')


def overlay_prepared(previous,prepared,plans,at,codec=None,*,_full_observation_at=None):
    """Overlay authenticated plans on an existing Recovery prepare result.

    No writes here. A lane HOLD keeps the prior metric and its archive; the
    separately prepared legacy MERGES transaction still proceeds. The caller
    supplies independently qualified boundary/coverage/archives, not a notice.
    """
    c=codec or RecoveryCodec();old,ext,_,old_doc=read_versioned(previous,c)
    core=c.read(prepared);doc=c.validate(prepared[SNAPSHOT],core['snapshot']);preserve(old,core)
    require(utc(doc['cutoff'])>=utc(old_doc['cutoff']),'legacy cutoff regressed')
    for n in LANES:require(doc['metrics'][n]==old_doc['metrics'][n],'legacy changed MC01 metric')
    new=deepcopy(core);newdoc=deepcopy(doc);ext=deepcopy(ext);outcomes={}
    for n in LANES:
        if n not in plans:continue
        try:
            p=plans[n](deepcopy(core),deepcopy(doc)) if callable(plans[n]) else plans[n]
            require(utc(at)==utc(doc['cutoff']) or (_full_observation_at==at and utc(at)>utc(doc['cutoff'])), 'candidate observation cutoff')
            require(set(p['coverage'])==SCOPES[n],'coverage scope')
            for (r,kind),cover in p['coverage'].items():
                require(cover['head']==core['scopes'][r]['commit']['head'],'coverage/legacy anchor mismatch')
            result=project(n,p['boundary'],p['boundary_pin'],p['coverage'],p['coverage_pins'],core['credits'][n],doc['metrics'][n],at)
            require(result['status']=='QUALIFIED','lane evidence held')
            origins=p['origins'];require(all(origins.get(k)==v for k,v in ext['origins'][n].items()),'prior origin drift')
            require(all(utc(a['at'])<=utc(at) for a in origins.values()),'origin after observation')
            validate_origins(origins,result['credits'],n)
            # Never produce a changed semantic snapshot at the same or earlier
            # cutoff than the preceding accepted versioned snapshot.
            require(result['metric']==old_doc['metrics'][n] or utc(at)>utc(old_doc['cutoff']),'conflicting snapshot cutoff')
            new['credits'][n]=deepcopy(result['credits']);newdoc['metrics'][n]=deepcopy(result['metric']);ext['origins'][n]=deepcopy(origins)
            outcomes[n]='QUALIFIED_ISOLATED'
        except (ValueError, KeyError, TypeError, RecursionError):
            outcomes[n]='HOLD'
    # Actual full prepare can discard an observation-only clock advance.
    # Promote the clock only with a changed, independently qualified metric.
    if newdoc!=doc and utc(at)>utc(doc['cutoff']):
        require(_full_observation_at==at,'no fresh complete observation')
        for source in newdoc['sources']:
            rid=source['source_id'];cells=new['scopes'][rid]
            require(cells and all(utc(cell['at'])<=utc(at) and cell['head']==cells['commit']['head'] for cell in cells.values()),'mixed source observation')
            source['cutoff']=at
            if source['kind']=='commit':source['anchor']=cells['commit']['head']
        for cells in new['scopes'].values():
            for cell in cells.values():cell['at']=at
        newdoc['cutoff']=at
    raw=prepared[SNAPSHOT] if newdoc==doc else c.encode(newdoc)
    new['snapshot']=c.sha(raw)
    require(new['credits']['MERGES']==core['credits']['MERGES'] and newdoc['metrics']['MERGES']==doc['metrics']['MERGES'],'MERGES changed by overlay')
    # BUILDS remains frozen until the complete local domain is qualified.
    for n in ('BUILDS','REVISIONS','TEST SESSIONS','PROJECTS','ACTIVITIES'):
        require(newdoc['metrics'][n]==doc['metrics'][n],'unrelated metric changed')
    migrated='mc01' in c.unseal(previous[STATE]) or 'QUALIFIED_ISOLATED' in outcomes.values()
    result={STATE:c.seal(dict(new,mc01=ext) if migrated else new),SNAPSHOT:raw}
    read_versioned(result,c)
    return result,outcomes


def isolated_cycle(storage, legacy_prepare, plans, at, codec=None):
    """Reuse actual GitFiles CAS only on an isolated local filesystem ref.

    legacy_prepare is the existing Recovery prepare with its prior authority;
    it receives the validated in-memory legacy view. No hosted/remote writer.
    """
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute() and
            Path(storage.address).is_dir() and not Path(storage.address).is_symlink(), 'isolated local storage only')
    tip,previous=storage.current();require(tip is not None,'missing isolated checkpoint')
    _,_,legacy,_=read_versioned(previous,codec)
    prepared=legacy_prepare(legacy)
    result,outcomes=overlay_prepared(previous,prepared,plans,at,codec)
    head=storage.save(tip,result)
    require(storage.read(head)==result and storage.head()==head,'isolated CAS readback')
    return head,outcomes


def prepare_isolated_cycle(storage, seed, authority, authority_pin, transport, notice, catalog, at,
                           plans, *, standing=None, signatures=None, workflow=None):
    """Actual legacy prepare, then isolated MC01 overlay and existing CAS.

    No production ref or network writer is reachable via this entrypoint.
    The transport is supplied by the isolated qualification harness. No new
    metric scope may enter the legacy prepare; candidate proof plans remain
    independently supplied and qualified.
    """
    from recovery_operational import prepare
    require(standing is not None and set(standing[0]['sources'])=={'1478953693'} and
            set(standing[0]['sources']['1478953693'])=={'merge'},'legacy MERGES-only standing required')
    # Only actual successful prepare witnesses full observation, not a notice.
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute() and
            Path(storage.address).is_dir() and not Path(storage.address).is_symlink(), 'isolated local storage only')
    tip,previous=storage.current();require(tip is not None,'missing isolated checkpoint')
    _,_,legacy,_=read_versioned(previous)
    prepared=prepare(legacy,seed,authority,authority_pin,transport,notice,catalog,at,
                     standing=standing,signatures=signatures,workflow=workflow)
    result,outcomes=overlay_prepared(previous,prepared,plans,at,
                  _full_observation_at=at if notice is None else None)
    head=storage.save(tip,result)
    require(storage.read(head)==result and storage.head()==head,'isolated CAS readback')
    return head,outcomes
