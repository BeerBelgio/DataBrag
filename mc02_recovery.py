"""One local-only Recovery transaction, three independent lane contracts.
No productive grant, new writer, public receipt archive or GPR change.
"""
from copy import deepcopy
from mc01_candidate import BASE, checked, digest, pin, require, utc
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT, overlay_prepared, preserve
from mc01_commits_activation import read_activation, local, KEY as COMMIT_CUSTODY
from mc01_i4_state import advance_archive
from recovery_operational import prepare
from recovery_intake import publish_successor
from des_snapshot import metric
from mc02_pages import PAGES
from mc02_receipts import KINDS, ident
from mc02_index_gate import admit_plan, retained

KEY='mc02'
LANES=('BUILDS','REVISIONS','TEST SESSIONS')
KIND={v:k for k,v in KINDS.items()}
def empty():return dict(schema='mc02-recovery/1',lanes={n:dict(boundary=None,archive={},chosen={}) for n in LANES})
def row_checked(r,n,bp):
    require(set(r)==set('metric scope kind group native fact decision verdict boundary authority epoch'.split()) and r['metric']==n and r['boundary']==bp
            and all(digest(r[k]) for k in ('group','native','fact','decision','boundary','authority')) and r['verdict'] in ('ELIGIBLE','EXCLUDED','REVIEW'),'row shape')
    if r['scope'].startswith('local:'):
        require(ident(r['scope'][6:]) and r['kind']==KIND[n] and digest(r['epoch']),'local lane scope')
    else:require(n=='BUILDS' and r['kind']=='run' and r['scope'] in {'pages:'+x for x in PAGES} and r['epoch'] is None,'Pages lane scope')
    return r
def credits(lane,n):
    archive=lane['archive'];bp=lane['boundary'];used={}
    if bp is None:require(not archive and not lane['chosen'],'unbound lane')
    else:require(digest(bp),'boundary pin')
    for native,r in archive.items():require(row_checked(r,n,bp)['native']==native,'native alias')
    for g,k in lane['chosen'].items():
        r=archive[k];require(r['group']==g and r['verdict']=='ELIGIBLE' and k not in used,'credit/origin binding')
        used[k]=True
    require(set(lane['chosen'])=={r['group'] for r in archive.values() if r['verdict']=='ELIGIBLE'},'uncredited eligible group')
    require(not any(r['verdict']=='REVIEW' for r in archive.values()),'unresolved archived row')
    retained(lane,n)
    return {g:dict(fact=archive[k]['fact'],decision=archive[k]['decision'],native=k) for g,k in lane['chosen'].items()}
def read(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);ext=payload.pop(KEY,empty())
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,orig,legacy,doc,p,_,custody=read_activation(inner)
    require(set(ext)=={'schema','lanes'} and ext['schema']=='mc02-recovery/1' and set(ext['lanes'])==set(LANES),'MC02 state schema')
    for n,lane in ext['lanes'].items():
        require(set(lane) in ({'boundary','archive','chosen'},{'boundary','archive','chosen','index'}) and credits(lane,n)==core['credits'][n],'MC02 credit binding')
        m=doc['metrics'][n];count=len(lane['chosen'])
        require(m['baseline']['value']==BASE[n] and m['value']==BASE[n]+count and (m['mode']=='BASELINE_DELTA' and m['delta']==count and lane['boundary'] is not None or m['mode']=='BASELINE_ONLY' and m['delta'] is None and not count and lane['boundary'] is None),'MC02 baseline binding')
    return core,doc,legacy,p,custody,ext,inner
def boundary(b,bp,n):
    b=checked(b,bp)
    require(set(b)==set('schema metric scopes represented review transition historical_proof'.split()) and b['schema']=='mc02-boundary/1' and b['metric']==n and digest(b['historical_proof']),'boundary contract')
    sets=[set(b[k]) for k in ('represented','review','transition')]
    require(all(b[k]==sorted(s) and all(digest(x) for x in s) for k,s in zip(('represented','review','transition'),sets)) and not (sets[0]&sets[1] or sets[0]&sets[2] or sets[1]&sets[2]),'historic partition')
    scopes=b['scopes'];require(type(scopes) is dict and any(s.startswith('local:') for s in scopes),'local scope mandatory')
    require({s for s in scopes if s.startswith('pages:')}==({'pages:'+r for r in PAGES} if n=='BUILDS' else set()),'complete Pages scopes')
    for scope,anchor in scopes.items():
        if scope.startswith('local:'):require(ident(scope[6:]) and digest(anchor),'local epoch')
        else:
            from mc01_candidate import oid
            require(scope.startswith('pages:') and oid(anchor),'Pages frontier')
    return b,set.union(*sets)
def project(n,previous,plan,at,heads,*,index_context=None,catalog=None):
    """All-or-HOLD lane. Coverage is an independently pinned positive assertion
    for the complete *controlled* prospective domain, not a local listing.
    Old observations/decisions and chosen proof never disappear or rebind.
    """
    b,bp=plan['boundary'];b,denied=boundary(b,bp,n)
    g,gp=plan['grant'];g=checked(g,gp)
    require(set(g)==set('schema scope metric boundary authority start expires'.split()) and g['schema']=='mc02-grant/1' and g['scope']=='ISOLATED_ONLY' and g['metric']==n and g['boundary']==bp and digest(g['authority']) and utc(g['start'])<=utc(at)<utc(g['expires']),'isolated lane grant')
    require(previous['boundary'] in (None,bp),'boundary drift')
    inventory={};cover=plan['coverage'];require(set(cover)==set(b['scopes']),'coverage scope missing')
    rows=plan['rows']
    for native,r in rows.items():
        row_checked(r,n,bp);require(native==r['native'] and r['scope'] in b['scopes'] and r['authority']==g['authority'],'row scope/authority')
        require(r['native'] not in denied and r['group'] not in denied,'historic or transition overlap')
        if r['scope'].startswith('local:'):require(r['epoch']==b['scopes'][r['scope']],'local epoch drift')
        require(r['verdict']!='REVIEW','unresolved evidence')
    for scope,(c,cp) in cover.items():
        c=checked(c,cp)
        require(set(c)==set('schema metric scope boundary authority anchor head at complete inventory proof'.split()) and c['schema']=='mc02-coverage/1' and c['metric']==n and c['scope']==scope and c['boundary']==bp and c['authority']==g['authority'] and c['anchor']==b['scopes'][scope]
                and c['head']==(heads[scope[6:]] if scope.startswith('pages:') else None) and c['at']==at and c['complete'] is True and digest(c['proof']),'positive coverage required')
        expected=sorted(pin(r) for r in rows.values() if r['scope']==scope)
        require(c['inventory']==expected,'coverage inventory gap')
    require(all(rows.get(k)==v for k,v in previous['archive'].items()),'prior origin missing/drift')
    chosen=deepcopy(previous['chosen']);archive=deepcopy(rows)
    for k,r in sorted(archive.items()):
        if r['verdict']=='ELIGIBLE':chosen.setdefault(r['group'],k)
    out=dict(boundary=bp,archive=archive,chosen=chosen)
    index=admit_plan(n,previous,plan,b,bp,g,gp,at,index_context,catalog)
    if index is not None:out['index']=index
    credits(out,n);return out
def overlay(old,prepared,plans,at):
    c=RecoveryCodec();prior,old_doc,_,p,custody,ext,inner=read(old)
    # Reuse actual legacy prepare and the accepted MC01 forward reader/overlay.
    prepared_core=c.read(prepared);preserve(prior,prepared_core)
    p=advance_archive(p,prior,prepared_core,{},dict(boundaries={}),at)
    raw_inner=c.unseal(inner[STATE]);raw_inner.pop(COMMIT_CUSTODY,None);raw_inner.pop('mc01_prospective',None)
    base={STATE:c.seal(raw_inner),SNAPSHOT:inner[SNAPSHOT]}
    result,_=overlay_prepared(base,prepared,{},at,_full_observation_at=at)
    payload=c.unseal(result[STATE]);core={k:v for k,v in payload.items() if k!='mc01'}
    doc=c.validate(result[SNAPSHOT],core['snapshot']);new=deepcopy(doc);ext=deepcopy(ext);outcomes={}
    require(set(plans)<=set(LANES),'lane names')
    heads={r:v['commit']['head'] for r,v in core['scopes'].items()}
    for n in LANES:
        require(doc['metrics'][n]==old_doc['metrics'][n] and core['credits'][n]==prior['credits'][n],'legacy modified MC02 lane')
        if n not in plans:continue
        try:
            lane=project(n,ext['lanes'][n],plans[n],at,heads)
            cr=credits(lane,n);m=metric(BASE[n]+len(cr),'BASELINE_DELTA',doc['metrics'][n]['basis'],[lane['boundary'],sorted(cr)],baseline=doc['metrics'][n]['baseline'],delta=len(cr))
            require(m==old_doc['metrics'][n] or utc(at)>utc(old_doc['cutoff']),'new metric at stale cutoff')
            core['credits'][n]=cr;new['metrics'][n]=m;ext['lanes'][n]=lane;outcomes[n]='QUALIFIED_ISOLATED'
        except (ValueError,TypeError,KeyError,RecursionError):outcomes[n]='HOLD'
    if new!=doc:
        require(utc(at)>=utc(doc['cutoff']),'observation clock')
        # Actual full Recovery prepare is required by cycle; a no-op legacy
        # prepare may retain its previous snapshot timestamp.
        if utc(at)>utc(doc['cutoff']):
            for source in new['sources']:
                rid=source['source_id'];cells=core['scopes'][rid]
                require(all(utc(cell['at'])<=utc(at) and cell['head']==cells['commit']['head'] for cell in cells.values()),'mixed source anchors')
                source['cutoff']=at
                if source['kind']=='commit':source['anchor']=cells['commit']['head']
            for cells in core['scopes'].values():
                for cell in cells.values():cell['at']=at
            new['cutoff']=at
    raw=result[SNAPSHOT] if new==doc else c.encode(new)
    core['snapshot']=c.sha(raw);payload.update(core)
    require(all(new['metrics'][n]==doc['metrics'][n] for n in doc['metrics'] if n not in LANES),'unrelated metric drift')
    payload['mc01_prospective']=p;payload[COMMIT_CUSTODY]=custody;payload[KEY]=ext
    result={STATE:c.seal(payload),SNAPSHOT:raw};read(result);return result,outcomes
def cycle(storage,seed,authority,ap,transport,catalog,at,plans,*,standing,signatures,workflow):
    local(storage,'refs/heads/mc02-isolated');tip,old=storage.current();require(tip is not None,'existing checkpoint')
    _,_,legacy,_,_,_,_=read(old)
    prepared=prepare(legacy,seed,authority,ap,transport,None,catalog,at,standing=standing,signatures=signatures,workflow=workflow)
    result,outcomes=overlay(old,prepared,plans,at)
    head=storage.save(tip,result);require(storage.head()==head and storage.read(head)==result,'CAS readback');return head,outcomes
def publish(storage,output,head):
    local(storage,'refs/heads/mc02-isolated');local(output,'refs/heads/snapshot-output')
    require(storage.head()==head,'storage moved');before=storage.read(head);read(before);c=RecoveryCodec();state=c.unseal(before[STATE])
    after=publish_successor(storage,output,head,before[SNAPSHOT],state)
    files=storage.read(after);read(files);now=c.unseal(files[STATE])
    require(files[SNAPSHOT]==before[SNAPSHOT] and now==dict(state,public_head=now['public_head'],public_pin=c.sha(files[SNAPSHOT])) and output.head()==now['public_head'] and output.read(now['public_head'])[SNAPSHOT]==files[SNAPSHOT],'publication readback')
    return after
