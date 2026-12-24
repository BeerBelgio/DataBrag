"""MC01-PROD-A: forward-only enrollment preparation, NO LIVE entrypoint.

New productive authority contract; local rehearsal consumes explicitly synthetic
approvals. Existing isolated guards, archive codecs and qualification kernels
are unchanged. Trust inputs are pinned independently by the control plane;
never derive them from source notices or a plan. The only writer here is local.
"""
from copy import deepcopy
from pathlib import Path
from mc01_candidate import (OWNER,SOURCES,SCOPES,Graph,checked,digest,group,oid,pin,require,utc,replay_origin)
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT,overlay_prepared,origin_records
from mc01_commits_activation import read_activation,KEY as CK,local
from mc01_commits_dynamic import receipt_matches,Receipts,DynamicRest,BoundAdapter,providers,GRAPH_CAP
from mc01_adapters import acquire_graph,acquire_des_pr,commit_coverage
from mc01_crossrepo import acquire_crossrepo_pr
from mc01_prospective import require_marker_descendants
from mc01_i4_state import read_i4,advance_archive
from mc01_rb_state import read_rb,controlled_plan,KEY as RK,R_KEY
from mc01_rb_intents import preserve as preserve_rb
from mc01_release_custody import preserve as preserve_r
from recovery_intake import publish_successor
from recovery_operational import prepare

KEY='mc01_prod_a'; LANES=('COMMITS','RELEASES'); LEGACY=('authority','standing','cutover','merge_boundary')
CONTRACT='mc01-productive-enrollment/1'; STATE_SCHEMA='mc01-prod-a-preparation/1'

def legacy_pins(core):return {k:core[k] for k in LEGACY}
def heads(core):return {r:v['commit']['head'] for r,v in core['scopes'].items()}
def no_credit_rows(core,old):
    """Check monotonic inventory without silently losing a retired observation."""
    require(set(core['scopes'])==set(old['scopes']),'scope inventory drift')
    for r,inventory in old['scopes'].items():
        require(set(inventory)==set(core['scopes'][r]),'scope kind drift')
        for k,cell in inventory.items():
            v=core['scopes'][r][k];require(utc(cell['at'])<=utc(v['at']),'scope clock drift')
            from mc01_candidate import pin
            before={pin(x) for x in cell['facts']}|{pin(x['observation']) for x in cell.get('retired',[])}
            after={pin(x) for x in v['facts']}|{pin(x['observation']) for x in v.get('retired',[])}
            require(before<=after and {pin(x) for x in cell.get('retired',[])}<={pin(x) for x in v.get('retired',[])},'lost factual custody')

def read(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);p=payload.pop(KEY,None)
    rdata={k:payload.pop(k) for k in (RK,R_KEY) if k in payload}
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,ext,legacy,doc,arc,i4,cu=read_activation(inner)
    plain=c.unseal(i4[STATE]);_,r,j=read_rb({STATE:c.seal(dict(plain,**rdata)),SNAPSHOT:files[SNAPSHOT]})
    require('pilot_seal' not in j,'sandbox NO_CREDIT never admissible')
    if p is None:
        require(not core['credits']['COMMITS'] and not core['credits']['RELEASES'],'unmigrated origin')
        return core,ext,legacy,doc,arc,i4,cu,r,j,None
    require(set(p)=={'schema','scope','migration','legacy','lanes','adopted'} and p['schema']==STATE_SCHEMA and p['scope']=='PREPARATION_ONLY' and digest(p['migration']) and p['legacy']==legacy_pins(core) and set(p['lanes'])==set(LANES),'PROD-A state binding')
    for n,l in p['lanes'].items():
        require(set(l)=={'generation','config','revoked','exclusions','history'} and type(l['generation']) is int and l['generation']>=0 and (l['config'] is None or digest(l['config'])) and type(l['revoked']) is bool,'lane control shape')
        require((l['generation']==0)==(l['config'] is None) and len(l['history'])==l['generation'],'lane generation')
        previous=None
        for i,h in enumerate(l['history'],1):
            require(set(h)=={'generation','config','previous','status','root','enrollments','producer_configs'} and h['generation']==i and h['previous']==previous and digest(h['config']) and digest(h['root']) and h['status'] in ('ENABLED','REVOKED') and set(h['enrollments'])==set(SOURCES) and all(digest(x) for x in h['enrollments'].values()) and set(h['producer_configs'])==set(SOURCES) and all((v is None if n=='COMMITS' else digest(v)) for v in h['producer_configs'].values()),'control history chain')
            previous=h['config']
        require(previous==l['config'] and (not l['history'] and not l['revoked'] or bool(l['history']) and l['revoked']==(l['history'][-1]['status']=='REVOKED')),'control history tip')
        for k,o in ext['origins'][n].items():
            if n=='COMMITS' and k in p['adopted']:continue
            e=o['enrollment'];require(any(h['status']=='ENABLED' and h['root']==e['authority'] and h['enrollments'][e['repository']]==pin(e) for h in l['history']),'origin without retained productive authority')
        for key,x in l['exclusions'].items():
            require(set(x)=={'repository','sha','parents','proof','reason'} and x['repository'] in SOURCES and oid(x['sha']) and len(x['parents']) in (1,2) and all(oid(a) for a in x['parents']) and digest(x['proof']) and x['reason']=='PRE_ENROLLMENT_TRANSITION' and key==group(x['repository'],'commit',x['sha']) and key not in core['credits'][n],'transition identity')
        require(n=='COMMITS' or not l['exclusions'],'release transition uses B2 custody')
    for i in j['intents'].values():
        o=i['origin'];rkey=o['authorization']['repository'];cfg=o['config']
        require(any(h['status']=='ENABLED' and h['root']==cfg['authority'] and h['producer_configs'][rkey]==o['config_pin'] for h in p['lanes']['RELEASES']['history']),'journal origin without retained productive authority')
    require(isinstance(p['adopted'],dict) and set(p['adopted'])<=set(ext['origins']['COMMITS']),'adopted origin inventory')
    for key,groups in p['adopted'].items():
        name,records=origin_records(ext['origins']['COMMITS'][key]);require(name=='COMMITS' and groups==sorted(records) and all(core['credits']['COMMITS'].get(k)==v for k,v in records.items()),'adopted immutable credits')
    return core,ext,legacy,doc,arc,i4,cu,r,j,p

def pack(i4,cu,r,j,p):
    c=RecoveryCodec();q=c.unseal(i4[STATE]);require(not set(q)&{CK,RK,R_KEY,KEY},'nested custody')
    out={STATE:c.seal(dict(q,**{CK:cu,R_KEY:r,RK:j,KEY:p})),SNAPSHOT:i4[SNAPSHOT]};read(out);return out

def initial_control(migration,core,adopted=None):
    return dict(schema=STATE_SCHEMA,scope='PREPARATION_ONLY',migration=migration,legacy=legacy_pins(core),adopted=deepcopy(adopted or {}),lanes={n:dict(generation=0,config=None,revoked=False,exclusions={},history=[]) for n in LANES})

def advance_control(l,a,cp):
    if a['generation']>l['generation']:
        l['history'].append(dict(generation=a['generation'],config=cp,previous=a['previous'],status=a['status'],root=a['authority_root'],enrollments={r:ep for r,(_,ep) in kernel_enrollments(a).items()},producer_configs={r:x['producer_config'] for r,x in a['sources'].items()}))
    l.update(generation=a['generation'],config=cp,revoked=a['status']=='REVOKED')

def matches_control(reader,n,cp):
    try:return reader(n)==cp
    except (ValueError,TypeError,KeyError,OSError,TimeoutError):return False

def migration_contract(a,ap,live,accepted,receipt,rp,b,bp):
    """The caller's independent approval is required; this function issues none.
    Rehearsal has no access to a productive writer even with a valid document.
    """
    c=RecoveryCodec();l=c.read(live);s,ext,_,d,arc,_,cu=read_activation(accepted);checked(receipt,rp);checked(b,bp);checked(a,ap)
    require(set(a)=={'schema','scope','owner','live_storage','live_output','live_checkpoint','live_snapshot','accepted_receipt','accepted_checkpoint','accepted_snapshot','boundary','legacy','heads','adopt','approved_at'} and a['schema']=='mc01-prod-a-migration-approval/1' and a['scope']=='PRODUCTIVE' and a['owner']==OWNER,'distinct owner migration authority')
    require(oid(a['live_storage']) and a['live_output']==l['public_head'] and a['live_checkpoint']==c.sha(live[STATE]) and a['live_snapshot']==c.sha(live[SNAPSHOT])==l['public_pin'],'exact LIVE input')
    require(a['accepted_receipt']==rp and a['accepted_checkpoint']==receipt['checkpoint_sha256']==c.sha(accepted[STATE]) and a['accepted_snapshot']==receipt['snapshot_sha256']==c.sha(accepted[SNAPSHOT]) and receipt['scope']=='ISOLATED_ONLY' and receipt['production_credits']==0,'accepted custody binding')
    require(a['boundary']==bp==arc['lanes']['COMMITS']['sealed']['boundary'] and a['legacy']==legacy_pins(l)==legacy_pins(s) and a['heads']==heads(s),'boundary/legacy/source binding')
    require(not l['credits']['COMMITS'] and not l['credits']['RELEASES'] and not s['credits']['RELEASES'] and a['adopt']==sorted(s['credits']['COMMITS']) and len(a['adopt'])==3,'exact three approved origins only')
    require(all(s['credits'][n]==l['credits'][n] for n in l['credits'] if n!='COMMITS') and all(s[k]==l[k] for k in ('local','assessments','workflow_evidence')),'LIVE credit or authority drift')
    require(utc(a['approved_at'])>=utc(d['cutoff']),'migration approval chronology')
    require(set(cu['receipts'])=={o['proof']['receipt'] for o in ext['origins']['COMMITS'].values()},'native custody');return l,s,ext,arc,cu

def migrate(live,accepted,receipt,rp,b,bp,approval,ap,reconciled,*,observation_pin):
    """Field-limited adoption of independently reconciled legacy observation.
    Reconciled is *not* installed as a checkpoint; all unchanged fields originate
    in LIVE. The real cutover needs fresh prepare and fresh independent pins.
    The offline rehearsal can use the accepted observation at the exact heads.
    """
    c=RecoveryCodec();l,s,ext,arc,cu=migration_contract(approval,ap,live,accepted,receipt,rp,b,bp)
    require(digest(observation_pin) and observation_pin==pin([c.sha(reconciled[STATE]),c.sha(reconciled[SNAPSHOT]),approval['heads']]),'reconciliation trust pin')
    q=c.read(reconciled);ld=c.validate(live[SNAPSHOT],l['snapshot']);qd=c.validate(reconciled[SNAPSHOT],q['snapshot']);sd=c.validate(accepted[SNAPSHOT],s['snapshot'])
    require(heads(q)==approval['heads'] and legacy_pins(q)==legacy_pins(l) and q['credits']==l['credits'] and q['public_head']==l['public_head'] and q['public_pin']==l['public_pin'],'reconciled from exact LIVE anchor')
    require(q['local']==l['local'] and q['assessments']==l['assessments'] and q['workflow_evidence']==l['workflow_evidence'],'no unrelated custody replacement')
    no_credit_rows(q,l)
    require({k:v for k,v in qd.items() if k not in ('cutoff','sources','metrics')}=={k:v for k,v in ld.items() if k not in ('cutoff','sources','metrics')},'snapshot non-metric metadata drift')
    expected_sources=[]
    for old in ld['sources']:
        v=dict(old);cells=q['scopes'][old['source_id']];v['cutoff']=max(cell['at'] for cell in cells.values())
        if v['kind']=='commit':v['anchor']=cells['commit']['head']
        expected_sources.append(v)
    require(qd['sources']==expected_sources and qd['cutoff']==max(x['cutoff'] for x in expected_sources),'reconciled source projection')
    require(qd['metrics']==ld['metrics'] and qd['projects']==ld['projects'] and utc(qd['cutoff'])>utc(ld['cutoff']) and utc(qd['cutoff'])>=utc(sd['cutoff']) and utc(qd['cutoff'])>=utc(approval['approved_at']),'new reconciled clock and unchanged legacy metrics')
    # whitelist only freshly reconciled inventory/review fields; public head,
    # authority, merge evidence and other credits remain from the LIVE bytes.
    out=deepcopy(l);out.update(scopes=deepcopy(q['scopes']),review=deepcopy(q['review']))
    out['credits']['COMMITS']=deepcopy(s['credits']['COMMITS']);doc=deepcopy(qd);doc['metrics']['COMMITS']=deepcopy(sd['metrics']['COMMITS'])
    raw=c.encode(doc);out['snapshot']=c.sha(raw)
    i4={STATE:c.seal(dict(out,mc01=ext,mc01_prospective=arc)),SNAPSHOT:raw}
    from mc01_release_custody import empty as re
    from mc01_rb_intents import empty as je
    return pack(i4,cu,re(),je(),initial_control(ap,l,{k:sorted(origin_records(o)[1]) for k,o in ext['origins']['COMMITS'].items()}))

def enrollment(config,cp,core,n,at,prior,*,candidate_head,workflow_pin,trust_pin,isolated_root):
    """Productive approval is distinct from the isolated grant. Never used to
    relax that grant. Revocation/expiry HOLD only this lane. Version monotonic.
    External authenticated control plane must supply cp and candidate pins.
    """
    a=checked(config,cp)
    require(set(a)=={'schema','scope','owner','lane','generation','previous','status','authority_root','boundary','legacy','candidate','workflow','trust','start','expires','recovery_until','sources'} and a['schema']==CONTRACT and a['scope']=='PRODUCTIVE' and a['owner']==OWNER and a['lane']==n,'productive enrollment required')
    require(a['legacy']==legacy_pins(core) and a['candidate']==candidate_head and oid(candidate_head) and a['workflow']==workflow_pin and digest(workflow_pin) and a['trust']==trust_pin and digest(trust_pin),'runtime/authority binding')
    require(digest(a['authority_root']) and a['authority_root']!=isolated_root and a['authority_root'] not in a['legacy'].values() and digest(a['boundary']),'separate authority root')
    require(type(a['generation']) is int and a['generation']>0 and a['status'] in ('ENABLED','REVOKED') and utc(a['start'])<utc(a['expires'])<=utc(a['recovery_until']),'window/control generation')
    require((a['generation']==prior['generation'] and cp==prior['config']) or (a['generation']==prior['generation']+1 and a['previous']==prior['config']),'stale or forked control document')
    require(not prior['revoked'] or a['generation']>prior['generation'] or a['status']=='REVOKED','revocation rollback')
    require(set(a['sources'])==set(SOURCES),'lane-wide source closure')
    for r,x in a['sources'].items():
        require(set(x)=={'repository','producer','operation','anchor','policy','verifier','workflow_id','caller','reusable','transition_proof','recovery','producer_config'} and (x['producer_config'] is None if n=='COMMITS' else digest(x['producer_config'])) and x['repository']==r and x['operation']==('commit' if n=='COMMITS' else 'release') and oid(x['anchor']) and all(digest(x[k]) for k in ('policy','verifier','caller','transition_proof','recovery')) and (x['reusable'] is None if r=='1478953693' and n=='COMMITS' else digest(x['reusable'])) and type(x['workflow_id']) is int and x['workflow_id']>0 and x['producer'] in ('OWNER_PR','CONTROLLED_RELEASE') and x['producer']==('OWNER_PR' if n=='COMMITS' else 'CONTROLLED_RELEASE'),'source producer binding')
    return a

def kernel_enrollments(a):
    """Pure kernel arguments; NOT an isolated grant and NOT a capability."""
    return {r:(e:=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=[x['operation']],policy=x['policy'],verifier=x['verifier'],authority=a['authority_root'],boundary=a['boundary'],start=a['start'],expires=a['expires']),pin(e)) for r,x in a['sources'].items()}

def transition_partition(g,s,control,prior,credited):
    """Complete anchored prefix is NO_CREDIT except immutable adopted groups.
    Explicit exclusions remain durable across disable/revoke/re-enroll. No
    timestamp-only or message-based infrastructure exclusion. An old side
    branch outside the enrollment anchor cannot become eligible automatically.
    """
    r=s['repository'];anchor=control['anchor'];require(g.start==s['start'] and (anchor==g.start or anchor in g.first),'enrollment frontier ancestry')
    prefix=g.ancestors(anchor);require(control['transition_proof']==pin([r,g.start,anchor,{k:g.rows[k] for k in sorted(prefix)}]),'independently approved complete transition prefix')
    out=deepcopy(prior)
    for sha in prefix:
        k=group(r,'commit',sha)
        if k not in credited:
            x=dict(repository=r,sha=sha,parents=g.rows[sha],proof=pin(['MC01_ENROLLMENT_TRANSITION/1',r,anchor,control['transition_proof'],sha,g.rows[sha]]),reason='PRE_ENROLLMENT_TRANSITION')
            if k in out:require(out[k]['parents']==x['parents'],'transition drift')
            else:out[k]=x
    # Verify post-anchor descendants; no late integration of pre-enrollment side branch.
    memo={anchor:True}
    def desc(x):
        if x in memo:return memo[x]
        if x in prefix or x in g.known:return False
        require(x in g.rows,'missing lineage');memo[x]=any(desc(p) for p in g.rows[x]);return memo[x]
    require(all(desc(sha) for sha in set(g.rows)-prefix),'pre-enrollment lineage; review')
    for k,x in out.items():
        if x['repository']==r:require(x['sha'] in g.rows and g.rows[x['sha']]==x['parents'] and k not in credited,'lost transition')
    return out

def native_commits(rest,core,ext,custody,b,bp,a,at,exclusions,capture):
    """Actual accepted native acquisition with explicit transition disposition.
    Complete graph, new exact PR proof or retained original; direct personal
    commits HOLD until independently approved producer contract exists.
    """
    checked(b,bp);require(a['boundary']==bp and isinstance(rest,DynamicRest),'native COMMITS trust')
    trust=rest.trust;require(rest.trust_pin==a['trust'],'producer trust drift')
    en=kernel_enrollments(a);old=ext['origins']['COMMITS'];by_merge={}
    for k,o in old.items():
        require(o['kind']=='pr','personal producer not enrolled');p=o['proof'];by_merge[p['repository'],p['merge']]=(k,o)
    proof=providers(rest,en,capture);origins={};coverage={};ex=deepcopy(exclusions)
    for s in b['scopes']:
        r=s['repository'];v=a['sources'][r];t=trust['sources'][r]
        if r=='1478953693':
            from des_producer_transition import check_des_config
            check_des_config(trust,v)
        require(all(v[k]==t[k] for k in ('policy','verifier','workflow_id')) and (r=='1478953693' or v['caller']==t['caller'] and v['reusable']==t['reusable']),'source workflow drift')
        ad=BoundAdapter(rest,r);g=acquire_graph(ad,s['start'],expected_tip=heads(core)[r]);require(len(g.rows)<=GRAPH_CAP,'graph bound');require_marker_descendants(g)
        ex=transition_partition(g,s,v,ex,core['credits']['COMMITS']);denied={x['sha']:x['proof'] for x in ex.values() if x['repository']==r};q={};e,ep=en[r]
        for merge in sorted(sha for sha in g.first if len(g.rows[sha])==2 and sha not in denied):
            prior=by_merge.get((r,merge))
            if prior:
                key,o=prior;receipt_matches(o,custody['receipts']);p=dict(o['proof'],graph=pin(g.doc));found=replay_origin('pr',o,key,e,ep,at,observed_proof=p,observed_pin=pin(p),accepted=core['credits']['COMMITS'],graph=g)
            else:
                p=ad.lookup(g,merge);base,head=g.rows[merge]
                with rest.binding(r,p['number'],base,head,merge):
                    route=acquire_des_pr if r=='1478953693' else acquire_crossrepo_pr
                    found,o=route(ad,g,p['number'],proof[r],e,ep,at)
                rk=receipt_matches(o,capture.rows);key=pin(o)
                import json
                original=json.loads(capture.rows[rk]['raw'])
                require((original['workflow_sha256']==v['caller'] if r=='1478953693' else original['caller_sha256']==v['caller'] and original['reusable_sha256']==v['reusable']),'current producer bytes')
                require(utc(a['start'])<=utc(o['proof']['receipt_at'])<utc(o['proof']['merged_at'])<=utc(at),'post-enrollment producer window')
            require(not set(q)&set(found) and not set(denied)&set(found),'origin/transition overlap');q.update(found);origins[key]=o
        require(ad.head()==g.tip,'source drift');coverage[(r,'commit')]=commit_coverage(g,s,bp,q,denied,at)
    require(all(origins.get(k)==v for k,v in old.items()),'origin lost')
    return dict(boundary=b,boundary_pin=bp,coverage=coverage,coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins,enrollment_pins={r:ep for r,(_,ep) in en.items()}),ex

def validate_plan(n,p,a,core,ext,exclusions,old_exclusions,at):
    en=kernel_enrollments(a);require(p['boundary_pin']==a['boundary'] and p['enrollment_pins']=={r:ep for r,(_,ep) in en.items()},'plan authority')
    require(all(exclusions.get(k)==v for k,v in old_exclusions.items()),'transition loss')
    for k,o in p['origins'].items():
        if k in ext['origins'][n]:require(o==ext['origins'][n][k],'prior origin changed');continue
        r=o['proof']['repository'];require(o['enrollment']==en[r][0] and utc(a['start'])<=utc(o['at'])<=utc(at),'new origin authority')
        if n=='COMMITS':require(o['kind']=='pr' and utc(a['start'])<=utc(o['proof']['receipt_at'])<utc(o['proof']['merged_at'])<=utc(at),'post-enrollment original proof')
    if n=='COMMITS':
        rows={x['group']:x for cv in p['coverage'].values() for x in cv['rows'] if x['verdict']=='EXCLUDED'}
        require(set(rows)==set(exclusions) and all(rows[k]['proof']==x['proof'] and rows[k]['fingerprint']==pin([x['sha'],x['parents']]) for k,x in exclusions.items()),'transition proof/coverage binding')
    return p

def cycle(storage,seed,authority,ap,transport,catalog,at,*,standing,signatures,workflow,controls,control_read,runtime,builders,receipt_capture=None,release_update=None):
    """One actual prepare, one local CAS, independent lane gates. No remote
    route. builders are a qualification seam: use native_commits for authentic
    acquisition, controlled_plan only with isolated synthetic B2 port until
    a productive B2 adapter has been separately qualified. No raw plan input.
    """
    local(storage,'refs/heads/mc01-prod-a-isolated');tip,files=storage.current();c=RecoveryCodec();core,ext,legacy,doc,arc,i4,cu,r,j,p=read(files);require(p is not None,'migration required')
    require(standing is not None and standing[1]==core['standing'] and standing[0]['sources']=={'1478953693':['merge']},'preserve Standing MERGES only')
    prepared=prepare(legacy,seed,authority,ap,transport,None,catalog,at,standing=standing,signatures=signatures,workflow=workflow);nc=c.read(prepared)
    staged=deepcopy(p);plans={};outcomes={};pending={};rn,jn=r,j
    for n in LANES:
        if n not in controls:continue
        try:
            a,cp=controls[n];a=enrollment(a,cp,core,n,at,p['lanes'][n],**runtime)
            require(matches_control(control_read,n,cp),'control readback drift')
            l=staged['lanes'][n];advance_control(l,a,cp)
            if a['status']=='REVOKED' or not utc(a['start'])<=utc(at)<utc(a['expires']):outcomes[n]='HOLD_REVOKED_OR_EXPIRED';continue
            if n not in builders:outcomes[n]='HOLD_ADAPTER_UNAVAILABLE';continue
            if n=='RELEASES':
                require(release_update is not None,'release custody unavailable')
                rr,jj=release_update;require(rr==r and jj==j,'release update must be durable before projection');require('pilot_seal' not in jj and not jj['conflicts'],'pilot/conflict HOLD')
            else:rr,jj=r,j
            plan,ex=builders[n](nc,ext,cu,a,deepcopy(l['exclusions']),rr,jj)
            validate_plan(n,plan,a,core,ext,ex,l['exclusions'],at)
            if n=='COMMITS':
                records=dict(cu['receipts']);records.update(receipt_capture.rows if receipt_capture is not None else {})
                for o in plan['origins'].values():receipt_matches(o,records)
            if n=='RELEASES':
                from mc01_rb_state import rb_proof
                for o in plan['origins'].values():
                    matches=[i for i in jj['intents'].values() if i['origin_pin']==o['proof'].get('intent')]
                    require(len(matches)==1 and rb_proof(matches[0],o['enrollment'])==o['proof'],'release origin lacks durable native resolution')
                if arc['lanes'][n]['sealed'] is None:
                    advance_archive(dict(schema=arc['schema'],lanes={n:arc['lanes'][n]}),core,nc,{n:(plan['boundary'],plan['boundary_pin'])},dict(boundaries={n:a['boundary']}),at)
                else:require(arc['lanes'][n]['sealed']['boundary']==a['boundary'],'release boundary drift')
            else:require(arc['lanes'][n]['sealed']['boundary']==a['boundary'],'COMMITS boundary drift')
            require(matches_control(control_read,n,cp),'control changed before projection');plans[n]=plan;pending[n]=(ex,rr,jj)
        except (ValueError,TypeError,KeyError,OSError,TimeoutError):outcomes[n]='HOLD'
    # Recheck just before final transaction; a moving control cancels only lane.
    for n in controls:
        if staged['lanes'][n]!=p['lanes'][n] or n in plans:
            if not matches_control(control_read,n,controls[n][1]):
                staged['lanes'][n]=deepcopy(p['lanes'][n]);plans.pop(n,None);pending.pop(n,None);outcomes[n]='HOLD_CONTROL_DRIFT'
    base=read_i4(i4,c)[5];result,qualified=overlay_prepared(base,prepared,plans,at,_full_observation_at=at);outcomes.update(qualified)
    # Only successfully qualified lanes may retain changed custody. Prepare
    # continues observing unsealed historical lanes while disabled.
    na=advance_archive(arc,core,nc,{},dict(boundaries={}),at)
    for n,status in qualified.items():
        if status=='QUALIFIED_ISOLATED':
            ex,rr,jj=pending[n];staged['lanes'][n]['exclusions']=ex
            if n=='RELEASES':
                rn,jn=rr,jj
                if arc['lanes'][n]['sealed'] is None:
                    a,cp=controls[n];bp=plans[n]['boundary_pin'];b=plans[n]['boundary']
                    # No late seal of unknown transition: bootstrap must be at the prior frontier.
                    na['lanes'][n]=advance_archive(dict(schema=arc['schema'],lanes={n:arc['lanes'][n]}),core,nc,{n:(b,bp)},dict(boundaries={n:bp}),at)['lanes'][n]
    payload=c.unseal(result[STATE]);result[STATE]=c.seal(dict(payload,mc01_prospective=na));rc,rx,_,rd,_,_=read_i4(result,c)
    records=deepcopy(cu['receipts'])
    for o in rx['origins']['COMMITS'].values():
        if o['kind']=='pr':
            k=o['proof']['receipt']
            if k not in records:require(receipt_capture is not None and k in receipt_capture.rows,'new original missing');records[k]=receipt_capture.rows[k]
            receipt_matches(o,records)
    out=pack(result,dict(cu,receipts=records),rn,jn,staged)
    # no late control drift can be committed as a successful lane. Abort the
    # whole CAS if the final guard changes after the qualified result exists.
    require(all(matches_control(control_read,n,controls[n][1]) for n in controls if staged['lanes'][n]!=p['lanes'][n] or qualified.get(n)=='QUALIFIED_ISOLATED'),'control drift at CAS; retry reconciliation')
    h=storage.save(tip,out);require(storage.head()==h and storage.read(h)==out,'local CAS readback');return h,outcomes

def publish(storage,output,h):
    local(storage,'refs/heads/mc01-prod-a-isolated');local(output,'refs/heads/snapshot-output');require(storage.head()==h,'stale storage')
    c=RecoveryCodec();files=storage.read(h);read(files);payload=c.unseal(files[STATE]);new=publish_successor(storage,output,h,files[SNAPSHOT],payload)
    actual=storage.read(new);core,*_=read(actual);require(c.unseal(actual[STATE])==dict(payload,public_head=core['public_head'],public_pin=c.sha(files[SNAPSHOT])) and output.current()==(core['public_head'],{SNAPSHOT:files[SNAPSHOT]}),'full publication readback');return new


def journal_step(storage,new_j,new_pin,config,cp,at,*,control_read,runtime):
    """One *local* intent/attempt/recovery CAS. No publisher call. This seam
    is tested with the accepted synthetic B2 port; productive B2 authorization
    adapter still required. Existing RB validation is never relaxed.
    Recovery of an existing attempt is allowed under a separate recovery
    window even when publication is revoked. No new mutation may be retried.
    """
    from mc01_rb_intents import native_checked
    local(storage,'refs/heads/mc01-prod-a-isolated');tip,files=storage.current()
    core,ext,legacy,doc,arc,i4,cu,r,j,p=read(files);require(p is not None,'migration required')
    a=enrollment(config,cp,core,'RELEASES',at,p['lanes']['RELEASES'],**runtime)
    require(arc['lanes']['RELEASES']['sealed'] is not None and arc['lanes']['RELEASES']['sealed']['boundary']==a['boundary'],'release boundary must be sealed before journal')
    require(matches_control(control_read,'RELEASES',cp),'release control drift');checked(new_j,new_pin);preserve_rb(j,new_j)
    require('pilot_seal' not in new_j and new_j['alternatives']==j['alternatives'] and new_j['conflicts']==j['conflicts'],'journal unrelated mutation')
    changed=[k for k,v in new_j['intents'].items() if j['intents'].get(k)!=v]
    if not changed:require(new_j==j,'journal drift');return tip,'NOOP'
    require(len(changed)==1,'one journal phase per CAS');key=changed[0];item=new_j['intents'][key];old=j['intents'].get(key);o=item['origin'];cfg=o['config'];rkey=o['authorization']['repository'];v=a['sources'][rkey]
    if old is None or old['attempt'] is None and item['attempt'] is not None:
        require(a['status']=='ENABLED' and utc(a['start'])<=utc(at)<utc(a['expires']),'publisher not armed')
        require(o['config_pin']==v['producer_config'] and cfg['boundary']==a['boundary'] and cfg['authority']==a['authority_root'] and cfg['verifier']==v['verifier'] and int(cfg['receipt_workflow'])==v['workflow_id'] and cfg['dispatch_workflow_sha256']==v['caller'] and cfg['receipt_verifier']==v['reusable'],'controlled config pin')
        require(item['resolution'] is None,'publication cannot skip durable phases')
        if old is None:require(item['attempt'] is None and o['recorded_at']==at,'intent only');phase='INTENT'
        else:require(item['attempt']==dict(at=at,readback_head=tip),'attempt CAS exact parent');phase='ATTEMPT'
    else:
        require(old is not None and old['resolution'] is None and item['resolution'] is not None and item['attempt']==old['attempt'] and utc(a['start'])<=utc(at)<utc(a['recovery_until']),'recovery only')
        # Original config stays frozen even after a revocation. Resolution uses
        # the accepted native evidence validator, not a second publisher call.
        z=item['resolution'];require(z['at']==at,'resolution clock')
        if z['status']=='PUBLISHED':native_checked(item,z['native'],z['native_pin'],at)
        phase='RESOLUTION'
    control=deepcopy(p);advance_control(control['lanes']['RELEASES'],a,cp)
    result=pack(i4,cu,r,new_j,control);require(matches_control(control_read,'RELEASES',cp),'release control changed before CAS')
    h=storage.save(tip,result);require(storage.head()==h and storage.read(h)==result,'journal CAS readback');return h,phase


def commits_only_cycle(storage,seed,authority,ap,transport,catalog,at,*,standing,signatures,workflow,controls,control_read,runtime,boundary,boundary_pin,commits_rest):
    """Concrete COMMITS path for the future intake adapter; current execution
    remains local. No raw plan or RELEASES publisher can enter this path.
    Caller must authenticate all independent control pins and ref guards.
    """
    require(set(controls)<={'COMMITS'},'RELEASES productive adapter not available')
    checked(boundary,boundary_pin);capture=Receipts()
    require(commits_rest is None or (commits_rest is not transport and isinstance(commits_rest,DynamicRest)),'separate native budget')
    def build(core,ext,cu,a,ex,r,j):
        return native_commits(commits_rest,core,ext,cu,boundary,boundary_pin,a,at,ex,capture)
    return cycle(storage,seed,authority,ap,transport,catalog,at,standing=standing,signatures=signatures,workflow=workflow,controls=controls,control_read=control_read,runtime=runtime,builders={'COMMITS':build} if commits_rest is not None else {},receipt_capture=capture)


def writer_step(storage,output,expected_storage,expected_output,acquire):
    """One serialized local intake step. Recover an outstanding output receipt
    before acquiring another observation. The production context/transport
    adapter must independently bind these exact refs; this is not a LIVE port.
    """
    local(storage,'refs/heads/mc01-prod-a-isolated');local(output,'refs/heads/snapshot-output')
    tip,files=storage.current();oh,of=output.current();require(tip==expected_storage and oh==expected_output,'expected refs moved')
    c=RecoveryCodec();core,*_=read(files)
    if c.sha(files[SNAPSHOT])!=core['public_pin'] or oh!=core['public_head']:
        h=publish(storage,output,tip);return h,{'publication':'RECOVERED_ONLY'}
    require(of[SNAPSHOT]==files[SNAPSHOT] and c.sha(of[SNAPSHOT])==core['public_pin'],'last-good output bytes drift')
    h,status=acquire();require(storage.head()==h,'writer result moved')
    return publish(storage,output,h),status
