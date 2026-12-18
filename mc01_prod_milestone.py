"""R2 versioned milestone lane. Same central checkpoint, CAS and output refs.

The historic Recovery codec remains strict. R2 retains the actual R1 snapshot
as a compatibility view inside its sealed envelope; no second writer, ledger,
repository or private custody is introduced. Admission is bound to an independent
control, complete native inventory and the durable B2 original-proof journal.
"""
from copy import deepcopy
from mc01_candidate import OWNER, checked, digest, oid, pin, require, utc
from mc01_milestones import (REGISTRY, BASIS, boundary_checked, inventory_checked,
                             identity, tag_identity)
from mc01_rb_intents import (MILESTONE_CONFIG, productive_config, auth_checked,
                             add, draft_checked, empty, preserve, validate, resolve, cancel,
                             native_checked, request_key)
from mc01_rb_native import NativeConflict
import mc01_owner_state as owner_state
from patrimony import checkpoint as census
from mc01_rb_b2 import no_overlap
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
from des_snapshot import metric
from snapshot_provider import encode, sha
from operational_snapshot import _validate, parse

KEY='mc01_milestone_runtime'
SCHEMA='mc01-productive-runtime-state/3'
CONTROL='mc01-milestone-control/1'
CONTROL_NAME='MC01_MILESTONE_CONTROL'
CONTROL_ENV='MC01_MILESTONE_CONTROL_SHA256'


def bundle_checked(b,bp):
    checked(b,bp)
    require(set(b)=={'schema','scope','owner','generation','previous','status','root','boundary','boundary_pin',
                     'candidate','workflow','legacy','start','expires','recovery_until','configs','armed','seal'}
            and b['schema']==CONTROL and b['scope']=='PRODUCTIVE' and b['owner']==OWNER
            and type(b['generation']) is int and b['generation']>0 and b['status'] in ('ENABLED','REVOKED')
            and (b['previous'] is None if b['generation']==1 else digest(b['previous']))
            and digest(b['root']) and oid(b['candidate']) and digest(b['workflow'])
            and set(b['legacy'])=={'authority','standing','cutover','merge_boundary'}
            and all(digest(x) for x in b['legacy'].values()) and b['root'] not in b['legacy'].values()
            and utc(b['start'])<utc(b['expires'])<=utc(b['recovery_until']), 'independent milestone control')
    boundary=boundary_checked(b['boundary'],b['boundary_pin'])
    require(boundary['visibility']=='OWNER_READBACK' and utc(boundary['baseline']['cutoff'])<=utc(b['start']), 'authenticated baseline only')
    # Draft names/IDs are not necessarily public. Current owner readback has zero
    # drafts. Hold rather than disclose them in the public checkpoint.
    require(all(v['draft']==0 for v in boundary['counts'].values()),'private draft at seal; reserve with separately reviewed disclosure')
    require(type(b['armed']) is list and len(b['armed'])<=1 and set(b['armed'])<=set(REGISTRY)
            and (b['status']=='ENABLED' or not b['armed']) and set(b['configs'])==set(REGISTRY),'eight prepared / at most one armed')
    for r,c in b['configs'].items():
        src=boundary['inventory']['sources'][r];boot=bootstrap(boundary,r)
        require(c['schema']==MILESTONE_CONFIG and productive_config(c) and c['repository']==r
                and c['boundary']==b['boundary_pin'] and c['authority']==b['root']
                and c['workflow_sha']==b['candidate'] and c['start']==b['start'] and c['expires']==b['expires']
                and c['scope_pin']==pin(scope(boundary,r)) and c['bootstrap_pin']==pin(boot)
                and c['denied_pin']==pin(sorted(x['id'] for x in src['releases'])), 'milestone producer binding')
    z=b['seal'];require(set(z)=={'storage','output','checkpoint','snapshot','approved_at'} and oid(z['storage']) and oid(z['output'])
        and digest(z['checkpoint']) and digest(z['snapshot']) and utc(z['approved_at'])>=utc(boundary['baseline']['cutoff']), 'exact seal approval')
    return b


def bootstrap(b,r):
    src=b['inventory']['sources'][r]
    return {'repository':r,'releases':deepcopy(src['releases']),'tags':deepcopy(src['tags'])}


def scope(b,r):
    # B2 add() consumes the represented/review/transition group partition. The
    # new boundary reserves every existing ID and tag, not the historical 19.
    return {'repository':r,'represented':[],'review':[],'transition':[],'start':b['inventory']['sources'][r]['head']}


def active(b,at):
    return b['status']=='ENABLED' and utc(b['start'])<=utc(at)<utc(b['expires'])


def initial(b,bp):
    bundle_checked(b,bp)
    require(b['generation']==1 and b['status']=='ENABLED' and b['armed']==[], 'zero seal with no source armed')
    return {'schema':SCHEMA,'boundary':deepcopy(b['boundary']),'boundary_pin':b['boundary_pin'],
            'history':[deepcopy(b)],'journal':empty(),'reserved':deepcopy(b['boundary']['reservations']),
            'adopted':{},'projection_at':b['boundary']['baseline']['cutoff']}


def state_checked(s):
    fields={'schema','boundary','boundary_pin','history','journal','reserved','adopted','projection_at'}
    require(fields <= set(s) <= fields | {owner_state.KEY, census.KEY}
            and s['schema']==SCHEMA,'milestone durable state')
    if census.KEY in s:
        census.validate(s[census.KEY])
    b=boundary_checked(s['boundary'],s['boundary_pin']);utc(s['projection_at'])
    require(type(s['history']) is list and s['history'],'control history required')
    for i,control in enumerate(s['history'],1):
        bundle_checked(control,pin(control));require(control['generation']==i and control['boundary']==b and control['boundary_pin']==s['boundary_pin'],'immutable boundary/control sequence')
        if i==1:require(control['status']=='ENABLED' and control['armed']==[],'zero first generation')
        else:
            old=s['history'][i-2]
            require(control['previous']==pin(old) and control['root']==old['root'] and control['seal']==old['seal'],'control chain/root drift')
    j=validate(s['journal']);require('pilot_seal' not in j and not j['alternatives'],'no pilot or legacy alternatives')
    base=b['reservations'];res=s['reserved'];require(set(res)=={'ids','tags'} and all(res[k].get(x)==v for k in base for x,v in base[k].items()),'bootstrap tombstones lost')
    for k,row in res['ids'].items():
        require(set(row)=={'repository','release','initial','classification'} and k==identity(row['repository'],row['release']) and row['initial']['id']==row['release'] and row['classification'] in ('BOOTSTRAP_RESERVED_NO_CREDIT','ALTERNATIVE_NO_CREDIT'),'reserved identity')
        v=row['initial'];require(set(v)=={'id','tag','draft','prerelease','published_at'} and v['draft'] is False and type(v['prerelease']) is bool,'public reservation shape');utc(v['published_at'])
        require(tag_identity(row['repository'],row['initial']['tag']) in res['tags'],'reserved tag missing')
    for k,row in res['tags'].items():require(set(row)=={'repository','tag'} and k==tag_identity(row['repository'],row['tag']),'reserved tag key')
    seen=set()
    for k,i in j['intents'].items():
        o=i['origin'];a=o['authorization'];c=o['config'];r=a['repository'];ik=identity(r,a['draft']);tk=tag_identity(r,a['tag'])
        require(c['schema']==MILESTONE_CONFIG and c['boundary']==s['boundary_pin'] and ik not in seen and ik not in res['ids'] and tk not in res['tags'],'journal/reservation separation')
        seen.add(ik)
        require(utc(a['at'])>utc(b['baseline']['cutoff']) and any(x['status']=='ENABLED' and x['armed']==[r] and x['configs'][r]==c for x in s['history']),'intent lacks retained enrollment')
        if k in s['adopted']:
            z=i['resolution'];ad=s['adopted'][k]
            require(z is not None and z['status']=='PUBLISHED' and set(ad)=={'native_pin','at'} and ad['native_pin']==z['native_pin']
                    and utc(z['at'])<=utc(ad['at'])<=utc(s['projection_at']),'adopted original evidence')
    require(set(s['adopted'])<=set(j['intents']),'unbound milestone credits')
    owner_state.validate_state(s)
    return s


def preserve_state(old,new):
    state_checked(old);state_checked(new)
    # Journal, seal and owner operations may never advance or discard a census.
    require(old.get(census.KEY)==new.get(census.KEY),'unrelated Patrimony mutation')
    require(new['boundary']==old['boundary'] and new['history'][:len(old['history'])]==old['history']
            and utc(new['projection_at'])>=utc(old['projection_at']) and all(new['reserved'][k].get(x)==v for k in old['reserved'] for x,v in old['reserved'][k].items())
            and all(new['adopted'].get(x)==v for x,v in old['adopted'].items()),'durable milestone history lost')
    preserve(old['journal'],new['journal']);owner_state.preserve(old,new);return new


def credit_rows(s):
    rows={}
    for k,ad in s['adopted'].items():
        i=s['journal']['intents'][k];n=i['resolution']['native'];r=n['repository'];ik=identity(r,n['release'])
        rows[ik]={'fact':pin([r,n['release'],n['tag'],n['target'],n['published_at'],n['prerelease']]),
                  'decision':pin([i['origin_pin'],ad['native_pin']]),'native':ik}
    extra=owner_state.credit_rows(s);require(not set(rows)&set(extra),'cross-path credit collision');rows.update(extra)
    return rows


def projection(s):
    state_checked(s);base=s['boundary']['baseline'];rows=credit_rows(s)
    return metric(base['value']+len(rows),'BASELINE_DELTA',BASIS,{'boundary':s['boundary_pin'],'credits':rows},baseline=base,delta=len(rows))


def validate_snapshot(raw,p):
    """Public consumer/output format validator; not a storage admission proof."""
    from recovery_operational import validate_snapshot as legacy_validate, HISTORY
    doc=parse(raw,p);m=doc['metrics']['RELEASES']
    if m['basis']!=BASIS:return legacy_validate(raw,p)
    require(m['mode']=='BASELINE_DELTA' and m['baseline']['id'].startswith('mc01-milestones-v2-'),'versioned milestone baseline')
    _validate(doc,False,doc['policy'])
    # Check every unchanged historic contract via the old validator, substituting
    # only a legal historical RELEASES metric for its compatibility view.
    base=deepcopy(doc);b=dict(m['baseline'],id='compatibility-only',scope='releases-owner',value=HISTORY['RELEASES'])
    base['metrics']['RELEASES']=metric(b['value'],'BASELINE_ONLY','releases-owner',b,baseline=b)
    v=encode(base);legacy_validate(v,sha(v));return doc


def compatibility(files):
    c=RecoveryCodec();q=c.unseal(files[STATE]);x=q.pop(KEY,None)
    if x is None:return files,None
    require(set(x)=={'schema','state','base_snapshot'} and x['schema']==SCHEMA and isinstance(x['base_snapshot'],str),'v3 envelope')
    raw=x['base_snapshot'].encode();s=state_checked(x['state']);require(q['credits']['RELEASES']==credit_rows(s),'milestone credit binding')
    q['credits']['RELEASES']={};q['snapshot']=sha(raw)
    return {STATE:c.seal(q),SNAPSHOT:raw},s


def projected_doc(core,doc,s):
    out=deepcopy(doc);out['metrics']['RELEASES']=projection(s)
    at=s['projection_at'];require(utc(at)>=utc(doc['cutoff']) and utc(at)>=utc(s['boundary']['baseline']['cutoff']),'projection clock')
    if at!=doc['cutoff']:
        require(all(utc(cell['at'])>=utc(at) and cell['head']==cells['commit']['head'] for cells in core['scopes'].values() for cell in cells.values()),'fresh ordinary observation required')
        for source in out['sources']:
            source['cutoff']=at
            if source['kind']=='commit':source['anchor']=core['scopes'][source['source_id']]['commit']['head']
        out['cutoff']=at
    return out


def read(files):
    from mc01_prod_runtime import _read_r1,SCHEMA as R1
    c=RecoveryCodec();base,s=compatibility(files)
    require(s is not None,'milestone state required');core,doc,meta,parts=_read_r1(base)
    require(meta is not None and meta['schema']==R1 and not core['credits']['RELEASES'] and s['boundary']['historical_metric']==doc['metrics']['RELEASES'],'R1 compatibility envelope')
    require(all(x['root'] not in {core[k] for k in ('authority','standing','cutover','merge_boundary')} and all(h['root']!=x['root'] for h in parts[-1]['lanes']['COMMITS']['history']) for x in s['history']),'separate authority')
    if owner_state.KEY in s:
        roots={core[k] for k in ('authority','standing','cutover','merge_boundary')} | {h['root'] for h in parts[-1]['lanes']['COMMITS']['history']} | {h['root'] for h in s['history']}
        roots.update(g['root'] for g in core.get('workflow_evidence',{}).get('qualitative',{}).get('history',[]))
        from mc01_prod_runtime import ISO_ROOT
        roots.add(ISO_ROOT)
        require(all(g['root'] not in roots for g in s[owner_state.KEY]['history']),'separate owner publication authority')
    q=c.unseal(files[STATE]);require(q['snapshot']==sha(files[SNAPSHOT]),'outer snapshot binding')
    outer=validate_snapshot(files[SNAPSHOT],q['snapshot']);require(encode(projected_doc(core,doc,s))==files[SNAPSHOT],'derived milestone snapshot mismatch')
    core['snapshot']=q['snapshot'];core['credits']['RELEASES']=credit_rows(s)
    require(all(len(v)<=4*1024*1024 for v in files.values()),'storage bound')
    return core,outer,dict(meta,schema=SCHEMA),parts


def pack(base,s):
    from mc01_prod_runtime import _read_r1
    c=RecoveryCodec();core,doc,_,_=_read_r1(base);q=c.unseal(base[STATE]);require(KEY not in q,'nested milestone state')
    raw=encode(projected_doc(core,doc,s));q['snapshot']=sha(raw);q['credits']['RELEASES']=credit_rows(s)
    q[KEY]={'schema':SCHEMA,'state':deepcopy(s),'base_snapshot':base[SNAPSHOT].decode()}
    files={STATE:c.seal(q),SNAPSHOT:raw};read(files);return files


def read_control(e,get):
    from mc01_prod_runtime import CONTROL_PATH,canonical
    expected=e.get(CONTROL_ENV)
    if not expected:return None
    reader=e['MC01_CONTROL_READ_TOKEN'];require(reader and reader!=e.get('GH_TOKEN'),'independent control reader')
    row=get(CONTROL_PATH.rsplit('/',1)[0]+'/'+CONTROL_NAME,reader);require(row['name']==CONTROL_NAME,'control identity')
    b=canonical(row['value'].encode(),expected);return bundle_checked(b,expected)


class Lane:
    def __init__(self,b,bp,reread,inventory,proofs,runtime,clock,*,owner=None):
        self.b=bundle_checked(b,bp);self.bp=bp;self.reread=reread;self.inventory=inventory;self.proofs=proofs;self.runtime=runtime;self.clock=clock;self.last_inventory=None;self.owner=owner
    def owner_fresh(self,at):
        if self.owner is not None:self.owner.fresh(at)
    def fresh(self):require(self.reread()==self.bp,'milestone independent control drift')
    def admit(self,base,s,at):
        from mc01_prod_runtime import _read_r1
        from mc01_prod_a import legacy_pins
        self.fresh();b=self.b;core,_,_,parts=_read_r1(base)
        require(b['legacy']==legacy_pins(core) and b['candidate']==self.runtime['candidate_head'] and b['workflow']==self.runtime['workflow_pin']
                and all(h['root']!=b['root'] for h in parts[-1]['lanes']['COMMITS']['history']) and b['root']!=self.runtime['isolated_root'],'runtime and independent authority')
        if s is None:return initial(b,self.bp)
        state_checked(s);last=s['history'][-1];out=deepcopy(s)
        require(b['boundary']==s['boundary'] and b['seal']==last['seal'] and b['root']==last['root'],'sealed authority/boundary drift')
        if self.bp!=pin(last):
            require(b['generation']==last['generation']+1 and b['previous']==pin(last),'stale milestone control')
            out['history'].append(deepcopy(b))
        return preserve_state(s,out)
    def ready(self,r):
        self.fresh();return self.proofs.source_ready(self.b['configs'][r])
    def seal(self,base,original,tip,oh,at):
        from mc01_prod_runtime import _read_r1,SCHEMA as R1
        c=RecoveryCodec();old,doc,oldmeta,_=_read_r1(original);new,newdoc,newmeta,_=_read_r1(base);z=self.b['seal']
        require(oldmeta is not None and newmeta is not None and oldmeta['schema']==newmeta['schema']==R1 and not old['credits']['RELEASES'],'R2 zero migration requires historical RELEASES-disabled runtime')
        require(active(self.b,at) and utc(z['approved_at'])<=utc(at) and z['storage']==tip and z['output']==oh==old['public_head']
                and z['checkpoint']==sha(original[STATE]) and z['snapshot']==old['public_pin']==sha(original[SNAPSHOT]),'exact zero seal checkpoint')
        require(old['credits']==new['credits'] and doc['metrics']==newdoc['metrics'],'reconcile ordinary changes first')
        require(all(self.ready(r) for r in REGISTRY),'eight source readiness')
        self.last_inventory=self.inventory()
        require(self.last_inventory==self.b['boundary']['inventory'],'fresh complete inventory differs from approved seal')
        s=self.admit(base,None,at);s['projection_at']=at;self.fresh();return s
    def observe(self,s,inventory,at,*,pending=None):
        inventory_checked(inventory);out=deepcopy(s);j=out['journal'];owned={(i['origin']['authorization']['repository'],i['origin']['authorization']['draft']):k for k,i in j['intents'].items()}
        tags={(i['origin']['authorization']['repository'],i['origin']['authorization']['tag']):k for k,i in j['intents'].items()}
        oi,ot=owner_state.owner_keys(s);pending=pending or {}
        pt={tag_identity(r,row['tag']) for r,row,_ in pending.values()}
        for r,src in inventory['sources'].items():
            for row in src['releases']:
                own=owned.get((r,row['id']));alias=tags.get((r,row['tag']))
                if own is not None:
                    a=j['intents'][own]['origin']['authorization']
                    if row['tag']!=a['tag'] or (alias is not None and alias!=own):j['conflicts'][own]='NATIVE_ORIGIN_CONFLICT'
                    continue
                if alias is not None:j['conflicts'][alias]='NATIVE_ORIGIN_CONFLICT';continue
                if row['draft']:continue  # newly prepared drafts are not published alternatives
                ik=identity(r,row['id']);tk=tag_identity(r,row['tag'])
                if ik in oi or ik in pending:continue
                require(tk not in ot,'owner tag reuse')
                out['reserved']['ids'].setdefault(ik,dict(repository=r,release=row['id'],initial=deepcopy(row),classification='ALTERNATIVE_NO_CREDIT'))
                out['reserved']['tags'].setdefault(tk,dict(repository=r,tag=row['tag']))
            for tag in src['tags']:
                if (r,tag) not in tags and tag_identity(r,tag) not in ot|pt:out['reserved']['tags'].setdefault(tag_identity(r,tag),dict(repository=r,tag=tag))
        return preserve_state(s,out)
    def advance(self,base,s,at,*,owner_reconcile=False):
        current=self.admit(base,s,at);j=current['journal'];b=self.b
        if not active(b,at):return current,'REVOKED_OR_EXPIRED'
        require(owner_state.KEY not in current or self.owner is not None,'owner authority reader missing; preserve last-good')
        if self.owner is not None:current=self.owner.admit(current,at,owner_reconcile=owner_reconcile)
        inv=self.inventory();self.last_inventory=inv
        if self.owner is not None:current=self.owner.stage(current,inv,at)
        current=self.observe(current,inv,at);j=current['journal']
        if j['conflicts']:return current,'HOLD_CONFLICT'
        # Never adopt from unsealed/incomplete inventory or unqualified producer.
        try:ready=all(self.ready(r) for r in REGISTRY)
        except (ValueError,TypeError,KeyError,OSError):ready=False
        if not ready:return current,'HOLD_READINESS'
        for k,i in j['intents'].items():
            z=i['resolution']
            if k in current['adopted'] or z is None or z['status']!='PUBLISHED':continue
            n=z['native'];r=n['repository'];a=i['origin']['authorization'];src=inv['sources'][r];matches=[x for x in src['releases'] if x['id']==n['release']]
            require(len(matches)==1 and matches[0]['tag']==n['tag'] and not matches[0]['draft'] and (matches[0]['prerelease'] is n['prerelease'] or (n['prerelease'] and not matches[0]['prerelease']))
                    and (matches[0]['published_at']==n['published_at'] or (n['prerelease'] and not matches[0]['prerelease'] and utc(matches[0]['published_at'])>=utc(n['published_at']))) and src['tags'][n['tag']]['target']==n['target'],'native milestone readback')
            native_checked(i,n,z['native_pin'],at);require(utc(n['published_at'])>utc(s['boundary']['baseline']['cutoff']),'retroactive origin')
            current['adopted'][k]={'native_pin':z['native_pin'],'at':at}
        if current['adopted']!=s['adopted']:current['projection_at']=at
        pending_owner=False
        if self.owner is not None:current,pending_owner=self.owner.collect(current,inv,at)
        self.fresh();self.owner_fresh(at);return preserve_state(s,current),'HOLD_OWNER_ORIGINAL' if pending_owner else 'QUALIFIED'
    def journal(self,storage,output,at,operation,r,identifier,*,publisher=None,cancel_run=None):
        from mc01_prod_runtime import Port,STORAGE,OUTPUT,read_runtime
        require(type(storage) is Port and storage.ref==STORAGE and type(output) is Port and output.ref==OUTPUT,'shared central writer only')
        tip,files=storage.current();core,_,_,_=read_runtime(files);base,s=compatibility(files)
        require(s is not None and output.current()==(core['public_head'],{SNAPSHOT:files[SNAPSHOT]}) and core['snapshot']==core['public_pin'],'pending output; recover first')
        out=self.admit(base,s,at);j=out['journal'];b=self.b;cfg=b['configs'][r];cp=pin(cfg)
        if operation=='intent':
            require(active(b,at) and b['armed']==[r] and publisher is None and self.ready(r) and not j['conflicts'],'one armed publisher')
            a=self.proofs.authorization(identifier,cfg,cp,at);auth_checked(a,pin(a),cfg,cp,at)
            require(all(i['resolution'] is not None or i['origin']['authorization']==a for i in j['intents'].values()),'unresolved prior intent; reconcile before another publication')
            require(a['operation']=='PUBLISH' and utc(a['at'])>utc(s['boundary']['baseline']['cutoff']),'owner publication after seal')
            require(identity(r,a['draft']) not in s['reserved']['ids'] and tag_identity(r,a['tag']) not in s['reserved']['tags'],'reserved native identity')
            oi,ot=owner_state.owner_keys(s);require(identity(r,a['draft']) not in oi and tag_identity(r,a['tag']) not in ot,'owner native identity already credited')
            boot=bootstrap(s['boundary'],r);new,key=add(j,a,pin(a),cfg,cp,self.proofs.draft(r,a['draft'],cfg),at,scope(s['boundary'],r),boot,sorted(x['id'] for x in boot['releases']))
        else:
            key=identifier;i=j['intents'][key];a=i['origin']['authorization'];require(a['repository']==r,'intent source')
            if operation=='attempt':
                if i['attempt'] is not None or i['resolution'] is not None:return tip,'RECONCILE_ONLY'
                require(active(b,at) and b['armed']==[r] and self.ready(r) and publisher is not None and not j['conflicts'] and i['origin']['config_pin']==cp,'publication not armed')
                require(self.proofs.authorization(a['run'],cfg,cp,at)==a and draft_checked(self.proofs.draft(r,a['draft'],cfg),a)==i['origin']['draft_digest'],'original owner/draft drift')
                no_overlap(j,r);new=deepcopy(j);new['intents'][key]['attempt']={'at':at,'readback_head':tip}
            elif operation=='cancel':
                require(publisher is None and active(b,at) and i['attempt'] is None and i['resolution'] is None and i['origin']['config_pin']==cp,'cancel only before attempt under original config')
                cancellation=self.proofs.authorization(cancel_run,cfg,cp,at)
                require(cancellation['prerelease'] is a['prerelease'] and cancellation['draft_digest']==a['draft_digest'],'cancel exact draft')
                new=cancel(j,key,cancellation,pin(cancellation),cfg,cp,at)
            elif operation=='resolve':
                require(publisher is None and i['attempt'] and utc(b['start'])<=utc(at)<utc(b['recovery_until']),'read-only recovery window')
                if i['resolution'] is not None:return tip,'REPLAY'
                try:
                    n=self.proofs.original(i,at)
                    if n is None:return tip,'HOLD_ORIGINAL'
                    new=resolve(j,key,n,pin(n),at)
                except NativeConflict:
                    new=deepcopy(j);new['conflicts'][key]='NATIVE_ORIGIN_CONFLICT'
            else:raise ValueError('unknown journal phase')
        out['journal']=preserve(j,new);preserve_state(s,out);result=pack(base,out);require(result[SNAPSHOT]==files[SNAPSHOT],'journal must not publish')
        def guard():
            self.fresh();require(output.head()==core['public_head'] and utc(b['start'])<=utc(self.clock())<utc(b['recovery_until'] if operation=='resolve' else b['expires']),'journal drift/window')
        guard();storage.cas_guard=guard
        try:h=storage.save(tip,result)
        finally:storage.cas_guard=None
        require(storage.current()==(h,result),'journal CAS readback')
        if operation=='attempt':
            def final_guard():
                guard();require(self.ready(r) and storage.head()==h,'attempt readback changed')
            final_guard();publisher.publish(r,a,i['origin']['draft_digest'],final_guard)
        return h,key


def intake(event,e,services,notice,tip,files,oh,of):
    """Use actual R1 prepare/project/rebind and the same central writer.

    No native RELEASES control => preserve existing milestone lane and continue
    ordinary service. A failed lane does not rewrite a last-good projection.
    No publisher credential is available here, including recovery.
    """
    import base64,http.client
    from mc01_prod_runtime import (_read_r1, read_runtime, project_runtime, publish,
                                  prepare, authority, configured, DES)
    c=RecoveryCodec();core,doc,meta,_=read_runtime(files);storage,output=services.storage,services.output
    require(not e.get('MC01_RELEASES_CONTROL_SHA256'),'mixed R1/R2 control')
    if sha(files[SNAPSHOT])!=core['public_pin'] or oh!=core['public_head']:
        require(e['RECOVERY_MODE']=='live','pending live publication');return publish(storage,output,tip),'RECOVERED_ONLY'
    require(of[SNAPSHOT]==files[SNAPSHOT] and sha(of[SNAPSHOT])==core['public_pin'],'last-good drift')
    base,old=compatibility(files);bc,bd,bm,parts=_read_r1(base)
    at=services.clock();ap=e['RECOVERY_AUTHORITY_SHA256'];auth=authority(base64.b64decode(e['RECOVERY_AUTHORITY_B64'],validate=True),ap);standing=configured(e,ap,at)
    require(standing is not None and standing[0]['sources']=={DES:['merge']} and not standing[0]['keys'] and ap==core['authority'],'ordinary authority preservation')
    require(standing[1]==core['standing'] or notice is None,'standing renewal owner only')
    ctl,cp,material=services.control(e);lane=None
    if e.get(CONTROL_ENV):
        try:lane=services.milestones(e)
        except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):pass
    # Recover at most one unresolved attempt, no publication capability.
    recovery_hold=None
    if lane is not None and old is not None:
        pending=[(k,i) for k,i in old['journal']['intents'].items() if i['attempt'] and i['resolution'] is None and k not in old['journal']['conflicts']]
        if pending:
            k,i=sorted(pending)[0]
            try:
                recovered,outcome=lane.journal(storage,output,at,'resolve',i['origin']['authorization']['repository'],k)
                if outcome=='HOLD_ORIGINAL':recovery_hold='HOLD_ORIGINAL'
            except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException) as exc:
                recovered=tip;recovery_hold='HOLD_RECOVERY_EXCEPTION'
                # Fixed stage and exception category only; never raw provider messages.
                print('MC01 milestone recovery held:',type(exc).__name__,flush=True)
            nh,nf=storage.current();require(recovered==nh,'central journal changed unexpectedly')
            nb,ns=compatibility(nf);require(nb==base and nf[SNAPSHOT]==files[SNAPSHOT],'unrelated state advanced in recovery')
            preserve_state(old,ns);tip,files,old=nh,nf,ns
    from collab01_productive import IntakeControl, active as qualitative_active
    roots={x['root'] for x in parts[-1]['lanes']['COMMITS']['history']}
    if old is not None:
        roots.update(x['root'] for x in old['history'])
        roots.update(x['root'] for x in old.get(owner_state.KEY,{}).get('history',[]))
    if lane is not None and lane.owner is not None:roots.add(lane.owner.g['root'])
    qualitative=IntakeControl(e,services,at,ap,core,notice is None,roots)
    qt=services.collaboration_transport() if qualitative.g is not None and qualitative_active(qualitative.g,at) else None
    seed,tr,catalog,signatures,wf=services.observation(auth,ap,standing,at)
    prepared=prepare(parts[1],seed,auth,ap,tr,None,catalog,at,standing=standing,signatures=signatures,workflow=wf,
                     qualitative=(lambda records,scopes:qualitative.apply(records,scopes,qt)) if qualitative.g is not None else None)
    nc=c.read(prepared)
    assemble=project_runtime(base,prepared,at,e,ctl,material,services.native(),notice is None,None,defer=True)
    services.before_save(nc,standing,True,notice)
    qualitative.fresh()
    def commits_fresh():return ctl is None or services.control(e)[1]==cp and cp is not None
    commit_ok=commits_fresh();ordinary,cs=assemble(commit_ok,False)
    # The R1 assemble helper returns a RELEASES_HOLD_CONTROL suffix when its
    # second argument is false even with no R1 control. R2 owns that lane.
    cs=cs.split(' RELEASES_')[0]
    candidate=None;rs='DISABLED' if old is None else 'HOLD'
    if lane is not None:
        try:
            if old is None:
                require(notice is None and cs=='QUALIFIED','zero seal requires owner reconcile and COMMITS qualified')
                candidate=lane.seal(ordinary,base,tip,oh,at);rs='SEALED_ZERO'
            else:
                candidate,rs=lane.advance(ordinary,old,at,owner_reconcile=notice is None)
                if rs=='QUALIFIED' and any(i['attempt'] and i['resolution'] is None for i in candidate['journal']['intents'].values()):
                    rs=recovery_hold or 'HOLD_PENDING'
        except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException,RecursionError):rs='HOLD'
    # Trusted service only. The hosted adapter remains unconfigured until cutover.
    pending_census=census.prepare(old, getattr(services,'patrimony',None), at)
    def finalize(ordinary,state):
        if state is None:return ordinary
        oc,od,_,_=_read_r1(ordinary);s=deepcopy(state)
        if utc(od['cutoff'])>utc(s['projection_at']):s['projection_at']=od['cutoff']
        if utc(s['projection_at'])>utc(od['cutoff']) and not all(utc(cell['at'])>=utc(s['projection_at']) for cells in oc['scopes'].values() for cell in cells.values()):
            # prepare() can return the unchanged bytes on a semantic NOOP.
            # Its full native scan + before_save witnessed the new clock; do
            # not invent source anchors or advance the ordinary projection.
            require(s['projection_at']==at,'new clock without full observation')
            q=c.unseal(ordinary[STATE])
            for cells in q['scopes'].values():
                require(all(utc(cell['at'])<=utc(at) and cell['head']==cells['commit']['head'] for cell in cells.values()),'mixed full observation')
                for cell in cells.values():cell['at']=at
            ordinary={STATE:c.seal(q),SNAPSHOT:ordinary[SNAPSHOT]}
        if old is not None:preserve_state(old,s)
        pending_census.attach(s)
        return pack(ordinary,s)
    require(storage.head()==tip and output.head()==oh,'refs moved before CAS')
    class Drift(Exception):pass
    keep=[commit_ok,candidate is not None]
    def check_cas():
        # Do not let a revoked/drifting qualitative grant enter the shared CAS.
        # Abort this transaction; a fresh ordinary Intake can continue with the
        # qualitative grant paused, without losing the last-good projection.
        if qualitative.g is not None:
            services.before_save(nc,standing,True,notice)
            qualitative.fresh()
        changed=False
        if keep[0] and not commits_fresh():keep[0]=False;changed=True
        if keep[1]:
            try:
                lane.fresh();lane.owner_fresh(at);require(active(lane.b,at)==active(lane.b,lane.clock()),'control window changed')
                # Final native inventory readback for the zero seal. No new
                # baseline on stale source readback or a moving inventory.
                if lane.last_inventory is not None and (old is None or candidate!=old):require(lane.inventory()==lane.last_inventory,'inventory changed before milestone CAS')
            except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):keep[1]=False;changed=True
        if not pending_census.before_push():changed=True
        if changed:raise Drift()
    storage.cas_guard=check_cas
    try:
        while True:
            ob,cs=assemble(keep[0],False);cs=cs.split(' RELEASES_')[0]
            state=candidate if keep[1] else old
            # A zero seal may never be coupled to a failed technical rebind.
            if old is None and state is not None and cs!='QUALIFIED':state=None;keep[1]=False
            out=finalize(ob,state)
            try:h=storage.save(tip,out);break
            except Drift:require(storage.head()==tip and output.head()==oh,'CAS moved on control drift')
    finally:storage.cas_guard=None
    require(storage.current()==(h,out),'state CAS readback')
    h=publish(storage,output,h)
    status=cs+' MILESTONES_'+(rs if keep[1] or candidate is None else 'HOLD_CONTROL_DRIFT')
    if pending_census.status:
        status+=' PATRIMONY_'+pending_census.status
    return h,status
