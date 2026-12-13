"""Prospective First. Isolated candidate: no authority issuance or production writes.
An observed inventory is not a completeness certificate. Trust inputs must be
independently approved; the operator may not infer them from polling.
"""
from copy import deepcopy
from mc01_candidate import (SOURCES, SCOPES, checked, digest, group, native_id,
                            oid, pin, require, utc, replay_origin)
from mc01_adapters import guard, acquire_graph, acquire_release, reaches


def append_transition(previous, observed):
    """Append-only minimized observation archive. Never erase a retired fact.
    No interpretation as eligible or represented, and no new credit.
    """
    out=deepcopy(previous)
    for row in observed:
        require(set(row)=={'repository','kind','group','native','proof','status'},'transition shape')
        require(row['repository'] in SOURCES and row['kind'] in ('commit','release','run') and
                digest(row['group']) and digest(row['proof']) and row['status'] in ('candidate','support'),'transition scope')
        require(oid(row['native']) if row['kind']=='commit' else native_id(row['native']),'transition identity')
        key=pin(row)
        require(key not in out or out[key]==row,'transition proof conflict')
        out[key]=deepcopy(row)
    return out


def transition_from_checkpoint(core, previous=None):
    rows=[]
    for r,ks in core['scopes'].items():
        for k,cell in ks.items():
            if k not in ('commit','release','run'):continue
            for row in cell['facts']+[x['observation'] for x in cell.get('retired',[])]:
                require(row['source']==r and row['kind']==k,'checkpoint scope mismatch')
                rows.append(dict(repository=r,kind=k,group=row['group'],native=row['native'],proof=row['proof'],status=row['status']))
    return append_transition(previous or {},rows)


def commit_boundary(adapter, start, historical, transition, *, historical_pin, transition_pin):
    """Seal explicit Q2 historical groups, observed B2/Recovery identities and
    a frontier. Prove all known pre-start commit objects are ancestors, or
    explicitly deny them (including old unmerged objects). Unknown B2 rows
    are not silently asserted irrelevant. The independently approved archive
    scope certificate must establish all *represented* identities and that
    remaining B2 commit entries are pre-frontier main/support or denylisted.
    """
    h=checked(historical,historical_pin);t=checked(transition,transition_pin)
    r=adapter.repo;before=guard(adapter);require(adapter.head()==start,'bootstrap head moved')
    require(h['repository']==r and h['kind']=='commit','historic scope')
    require(set(h)=={'repository','kind','represented','review','archive_scope_proof'} and digest(h['archive_scope_proof']),'historical scope certificate')
    sets={k:set(h[k]) for k in ('represented','review')}
    require(not sets['represented']&sets['review'] and all(oid(x) for v in sets.values() for x in v),'historical partition')
    # Transition events are preserved individually even if already represented.
    trans={x['native'] for x in t.values() if x['repository']==r and x['kind']=='commit'}-sets['represented']-sets['review']
    for x in t.values():
        if x['repository']==r and x['kind']=='commit':require(x['group']==group(r,'commit',x['native']),'commit crosswalk')
    # Denylist includes non-reachable identities; graph disjunction is not used
    # to infer that a previously observed side branch was newly created.
    denied=sorted(sets['represented']|sets['review']|trans)
    require(adapter.head()==start and guard(adapter)==before,'bootstrap drift')
    scope=dict(repository=r,kind='commit',start=start,represented=sorted(group(r,'commit',x) for x in sets['represented']),
               review=sorted(group(r,'commit',x) for x in sets['review']),transition=sorted(group(r,'commit',x) for x in trans),
               proof=pin(['mc01-frontier/1',r,start,historical_pin,transition_pin,denied]))
    return scope


def release_boundary(repository,start,history,history_pin,inventory,inventory_pin,transition,transition_pin):
    """History includes relevant tag/native tombstones (not all B2 contents).
    Bootstrap inventory includes every current tag and release, even drafts.
    No future grant is made by this function.
    """
    h=checked(history,history_pin);i=checked(inventory,inventory_pin);t=checked(transition,transition_pin)
    require(repository in SOURCES and oid(start) and h['repository']==i['repository']==repository and i['head']==start,'release bootstrap binding')
    require(digest(h['archive_scope_proof']) and digest(i['observation_proof']),'independent completeness evidence missing')
    old=set(h['represented']);rev=set(h['review']);require(not old&rev,'historic release partition')
    groups={group(repository,'release',x) for x in i['tags']}|{group(repository,'release',x['tag']) for x in i['releases']}
    groups|={x['group'] for x in t.values() if x['repository']==repository and x['kind']=='release'}
    groups|=set(h['other_groups']);bridge=groups-old-rev
    native=set(h['native_ids'])|{x['id'] for x in i['releases']}|{x['native'] for x in t.values() if x['repository']==repository and x['kind']=='release'}
    require(all(native_id(x) for x in native) and all(digest(x) for x in old|rev|bridge),'release identities')
    scope=dict(repository=repository,kind='release',start=start,represented=sorted(old),review=sorted(rev),transition=sorted(bridge),proof=pin(['mc01-release-frontier/1',history_pin,inventory_pin,transition_pin,sorted(native)]))
    return scope, sorted(native)


def release_coverage(adapter,graph,scope,boundary_pin,bootstrap,bootstrap_pin,history_native,archive,archive_pin,qualified,at):
    """The archive is an independently authenticated original-publication
    inventory, with an approved completeness control. Current listing is
    reconciled against it; neither current listing nor empty archive suffices.
    Every original publication must have a disposition. Deleted original
    publication holds, rather than disappearing from the domain.
    """
    r=adapter.repo;b=checked(bootstrap,bootstrap_pin);a=checked(archive,archive_pin)
    require(scope['repository']==r and scope['kind']=='release' and graph.start==scope['start'] and b['repository']==r and b['head']==graph.start,'release scope')
    require(a['repository']==r and a['boundary']==boundary_pin and a['head']==graph.tip and a['at']==at and digest(a['continuity_proof']),'release continuity not established')
    require(utc(a['start'])<=utc(at),'release interval')
    before=guard(adapter);require(adapter.head()==graph.tip,'release head drift')
    rows=adapter.stable(lambda:adapter.pages(adapter.base+'/releases',key='id')[0])
    byid={str(x['id']):x for x in rows};require(len(byid)==len(rows),'release duplicate')
    old={x['id']:x for x in b['releases']};oldtags=set(b['tags']);denied=set(history_native)|set(old)
    events={x['id']:x for x in a['events']};require(len(events)==len(a['events']),'publication event duplicate')
    # Draft created after bootstrap is not a publication; stable published
    # new IDs require an original event. A pre-existing draft is excluded
    # conservatively from this lane (separate retrospective authority).
    current={k for k,x in byid.items() if k not in denied and not x['draft'] and not x['prerelease'] and x['published_at']}
    require(current==set(events),'publication inventory gap or deletion')
    require(set(qualified)==set(events),'publication dispositions missing')
    denied_groups=set(scope['represented'])|set(scope['review'])|set(scope['transition'])
    out=[]
    for native,event in sorted(events.items()):
        row=byid[native];q=qualified[native]
        require(event['tag']==row['tag_name'] and event['at']==row['published_at'] and utc(a['start'])<=utc(event['at'])<=utc(at),'publication event drift')
        require(native not in denied and event['tag'] not in oldtags and group(r,'release',event['tag']) not in denied_groups,'old release identity')
        require(oid(event['target']) and (event['target'] in graph.rows or event['target'] in graph.known or reaches(adapter,event['target'],graph.tip)),'release target not reachable')
        require(q['native']==native and q['identity']==event['tag'] and q['group']==group(r,'release',event['tag']) and q['verdict'] in ('ELIGIBLE','EXCLUDED') and q['fingerprint']==pin([r,native,event['tag'],event['target'],event['at']]),'release disposition')
        out.append(q)
    require(len({x['group'] for x in out})==len(out) and adapter.head()==graph.tip and guard(adapter)==before,'release coverage drift')
    return dict(repository=r,kind='release',boundary=boundary_pin,start=graph.start,head=graph.tip,complete=True,at=at,rows=sorted(out,key=lambda x:x['group']),inventory=pin(sorted(x['group'] for x in out)))


def require_marker_descendants(graph):
    """All prospective credited objects must descend from the unique bootstrap
    marker, not merely appear in main's compare. A pre-marker side branch
    merged later cannot gain automatic credit. The marker itself is excluded.
    Caller must independently authenticate the marker's creation AFTER the
    archive seal, not derive that fact from a Git author timestamp.
    """
    memo={graph.start:True}
    def desc(x,visiting=frozenset()):
        if x in memo:return memo[x]
        if x in graph.known:return False
        require(x in graph.rows and x not in visiting,'marker lineage incomplete')
        memo[x]=any(desc(p,visiting|{x}) for p in graph.rows[x]);return memo[x]
    require(all(desc(x) for x in graph.rows),'pre-marker side branch; review')
    return True


def freeze_transition(previous, current, boundary, boundary_pin):
    """Freeze a per-metric archive when the independent boundary is authorized.
    Preserve earlier observations and hashes, including retired facts. This
    has no metric effect; future retrospective processing is not implemented.
    """
    b=checked(boundary,boundary_pin);name=b['metric'];require(name in SCOPES,'metric scope')
    scopes={(x['repository'],x['kind']):x for x in b['scopes']}
    require(set(scopes)==SCOPES[name],'boundary scope inventory')
    relevant={k:v for k,v in current.items() if (v['repository'],v['kind']) in scopes}
    require(all(relevant.get(k)==v for k,v in previous.items()),'transition archive lost')
    for r in relevant.values():
        s=scopes[(r['repository'],r['kind'])]
        require(r['group'] in set(s['represented'])|set(s['review'])|set(s['transition']),'unpartitioned transition identity')
    return dict(boundary=boundary_pin,archive=deepcopy(relevant),archive_sha256=pin(relevant))


def collect_release_bootstrap(adapter,start):
    """Current observed inventory only; does not prove absence of old deleted
    releases/tags. Independent approval still required to seal the scope.
    """
    from urllib.parse import quote
    before=guard(adapter);require(adapter.head()==start,'bootstrap head drift')
    def collect():
        tags,_=adapter.pages(adapter.base+'/tags',key='name')
        releases,_=adapter.pages(adapter.base+'/releases',key='id')
        targets={}
        for t in tags:
            name=t['name'];require(type(name) is str and name and oid(t['commit']['sha']),'tag shape')
            ref=adapter.get(adapter.base+'/git/ref/tags/'+quote(name,safe='')).body
            require(ref['ref']=='refs/tags/'+name,'tag ref binding')
            obj=ref['object'];seen=set()
            while obj['type']=='tag':
                sha=obj['sha'];require(oid(sha) and sha not in seen and len(seen)<8,'annotated tag chain');seen.add(sha)
                raw=adapter.get(adapter.base+'/git/tags/'+sha).body;require(raw['sha']==sha,'tag object binding');obj=raw['object']
            require(obj['type']=='commit' and obj['sha']==t['commit']['sha'],'tag target drift');targets[name]=obj['sha']
        out=[]
        for x in releases:
            native=str(x['id']);require(native_id(native),'release ID')
            out.append(dict(id=native,tag=x['tag_name'],target=targets.get(x['tag_name']),draft=x['draft'],prerelease=x['prerelease'],published_at=x['published_at']))
        return dict(repository=adapter.repo,head=start,tags=sorted(targets),tag_targets=targets,releases=sorted(out,key=lambda x:int(x['id'])))
    observed=adapter.stable(collect);require(adapter.head()==start and guard(adapter)==before,'bootstrap drift')
    return observed
