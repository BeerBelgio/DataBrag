"""MC01 PROD-A2. Existing serialized Recovery intake, productive COMMITS only.
No authority issuer. The local PROD-A reader/guards remain unchanged. The
runtime has a distinct durable schema; preparation states are never admitted.
Only authenticated, independently pinned environment control may add credit.
"""
import base64, hashlib, http.client, json, os, re, subprocess, zlib
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from mc01_candidate import DES, OWNER, SOURCES, checked, digest, group, oid, pin, require, utc, encode
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT, overlay_prepared, origin_records
from mc01_prod_a import (read as read_a, pack, initial_control, advance_control, enrollment,
                        legacy_pins, heads, no_credit_rows, native_commits, validate_plan, CK, RK, R_KEY, KEY as AKEY)
from mc01_prod_releases import ReleaseLane, V2, read_control as read_release_control
from mc01_commits_dynamic import DynamicRest, Receipts, receipt_matches, x2_trust, production_trust
from mc01_i4_state import read_i4, advance_archive
from mc01_prospective import transition_from_checkpoint
from mc01_release_custody import empty as empty_r
from mc01_rb_intents import empty as empty_j
from recovery_intake import context, load_catalog, load_seed, publish_successor
from recovery_operational import (prepare, authority, ALLOWED, DES_REGISTRY_CANDIDATE, PAGES_WORKFLOWS,
                                  PROVIDER_ID, STORAGE, permitted, number_id, read_state)
from recovery_standing import configured, now, GitHubSignatures
from recovery_workflow import GitHubProofs, registry
from recovery_git import GitFiles, github_workspace, verify_repository, unseal
from transport import Rest
from fc08_github_writer import URL

KEY='mc01_prod_runtime'; SCHEMA='mc01-productive-runtime-state/1'
WF='.github/workflows/recovery-intake.yml'; WF_ID=446943791
REPO='BeerBelgio/DataBrag'; ENVIRONMENT='recovery-databrag'; OUTPUT='refs/heads/snapshot-output'
CONTROL_PATH='/repos/'+REPO+'/environments/'+ENVIRONMENT+'/variables/MC01_RUNTIME_CONTROL'
ACCEPTED='dfb782ea0fe6210f6c6e64026a4212af80a298b4b28cccbd56bb72453a765754'
BOUNDARY='f58c864f1b661ab3600308569b5fda922ae0f805ae573747933ee57fd5f5cd0a'
ADOPTED=sorted(['7ae070df4a32dd6ecb7fc0b8befc0b4ad6def33e7088815d88054ab91f3af710','98658b05446b9145df4a0d65c22146bdd5dd7af2d4452d5eacd54133672c91ab','a67b2920ad1cef341e4490c5305cd41f986edd54152a93e2ca51bb8141955780'])
ISO_ROOT='45a703c3fa647d3ba86ecbfe0abc23f5145ba65a890051ccd472eae97d963040'
# Original minimized public receipt fields only. No raw job log, source text,
# tokens, grant, private seal, boundary document, or arbitrary evidence blob.
DES_RECEIPT=set('actor_id base credit_authorized event head manifest_sha256 policy policy_sha256 probe_sha256 pull_request repository_id run_attempt run_id schema scope status verifier_sha256 workflow_sha workflow_sha256'.split())
CROSS_RECEIPT=set('actor_id base caller_sha256 commit_count credit_authorized executor_role head inventory_sha256 lineage_sha256 manifest_sha256 policy_sha256 pr_id previous_manifests_sha256 pull_request repository_id reusable_sha256 run_attempt run_id schema scope status trusted_ref verifier_sha256'.split())
PR_FIELDS=set('actor author authority base base_repository boundary collaboration commits executors head head_repository inventory mandate manifest merge merge_verified merged_at policy pr receipt receipt_at receipt_attempt receipt_base receipt_head repository role verifier'.split())
COMMIT_FIELDS=set('author bot committer disposition mixed parents signature'.split())

def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(raw,expected,limit=256*1024):
    require(type(raw) is bytes and 0<len(raw)<=limit and sha(raw)==expected,'exact control/material bytes')
    def unique(pairs):
        d=dict(pairs);require(len(d)==len(pairs),'duplicate JSON key');return d
    d=json.loads(raw,object_pairs_hook=unique);require(encode(d)==raw,'canonical JSON');return d

def public_receipt(o,rows):
    k=receipt_matches(o,rows);r=rows[k];d=json.loads(r['raw']);p=o['proof']
    require(set(o)=={'kind','proof','enrollment','at'} and o['kind']=='pr' and set(p)==PR_FIELDS,'public origin allowlist')
    require(set(o['enrollment'])=={'schema','repository','operations','policy','verifier','authority','boundary','start','expires'},'public enrollment metadata only')
    require(re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}',p['mandate']) is not None and p['role'] in ('OWNER','OWNER_DELEGATED') and all(x in ('Echo','Codex','BeerBelgio') for x in p['executors']) and p['collaboration'] in ('INTERNAL','NONE_DECLARED'),'public mandate metadata')
    require(all(set(v)==COMMIT_FIELDS and v['signature'] in ('valid','unsigned') and v['disposition']=='MANDATE_COVERED' and type(v['author']) is int and type(v['committer']) is int and type(v['bot']) is bool and type(v['mixed']) is bool and all(oid(x) for x in v['parents']) for v in p['commits'].values()),'public commit metadata')
    require(all(digest(p[k]) for k in ('authority','boundary','inventory','manifest','policy','receipt','verifier')) and all(oid(p[k]) for k in ('base','head','merge','receipt_base','receipt_head')) and p['repository']==p['base_repository']==p['head_repository']==r['repository'] and p['actor']==p['author']==OWNER and p['merge_verified'] is True and p['receipt_attempt']==1 and type(p['pr']) is str and p['pr'].isdigit(),'public origin scalars')
    require(utc(p['receipt_at'])<utc(p['merged_at'])<=utc(o['at']),'public proof chronology')
    require(set(d)==(DES_RECEIPT if r['repository']==DES else CROSS_RECEIPT),'public receipt field allowlist')
    require(all(type(v) in (str,int,bool) and (type(v) is not str or re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}',v)) for v in d.values()) and '\n' not in r['raw'] and '\r' not in r['raw'],'one public receipt record only')
    return k

def inner_view(files):
    c=RecoveryCodec();q=c.unseal(files[STATE]);p=q.pop(KEY,None)
    require(AKEY not in q,'preparation checkpoint forbidden')
    if p is None:
        core=c.read(files);require(not core['credits']['COMMITS'] and not core['credits']['RELEASES'],'legacy credit outside runtime');return None,files
    require(set(p)=={'schema','migration','public_material','standing_history','control'} and p['schema'] in (SCHEMA,V2) and digest(p['migration']) and digest(p['public_material']),'productive state schema')
    a=deepcopy(p['control']);require(set(a)=={'legacy','lanes','adopted'},'productive control fields')
    # Explicit transient adapter to the accepted preparation codec. No A
    # checkpoint may enter this runtime, and no scope flag is persisted.
    a.update(schema='mc01-prod-a-preparation/1',scope='PREPARATION_ONLY',migration=p['migration'])
    return p,{STATE:c.seal(dict(q,**{AKEY:a})),SNAPSHOT:files[SNAPSHOT]}

def read_runtime(files):
    from mc01_prod_milestone import KEY as MKEY, read as read_milestones
    if MKEY in RecoveryCodec().unseal(files[STATE]):return read_milestones(files)
    return _read_r1(files)

def _read_r1(files):
    c=RecoveryCodec();p,inner=inner_view(files)
    if p is None:
        core=c.read(files);return core,c.validate(files[SNAPSHOT],core['snapshot']),None,None
    core,ext,legacy,doc,arc,i4,cu,r,j,a=read_a(inner)
    if p['schema']==SCHEMA:
        require(not core['credits']['RELEASES'] and ext['origins']['RELEASES']=={} and r==empty_r() and j==empty_j() and a['lanes']['RELEASES']['generation']==0,'RELEASES disabled')
    else:
        from mc01_rb_intents import productive_config, PRODUCT_CONFIG
        lane=a['lanes']['RELEASES']; seal=arc['lanes']['RELEASES']['sealed']
        require(lane['generation']>0 and seal is not None and r==empty_r() and 'pilot_seal' not in j,
                'mixed RELEASES runtime state')
        for item in j['intents'].values():
            require(item['origin']['config']['schema']==PRODUCT_CONFIG and productive_config(item['origin']['config']) and item['origin']['config']['boundary']==seal['boundary'], 'nonproductive journal')
        require(doc['metrics']['RELEASES']['mode']=='BASELINE_DELTA','unqualified v2 release projection')
    require(set(core['credits']['COMMITS'])>=set(ADOPTED),'adopted credits lost')
    require(sorted(g for groups in a['adopted'].values() for g in groups)==ADOPTED,'exact original adoption')
    require(arc['lanes']['COMMITS']['sealed']['boundary']==BOUNDARY,'boundary drift')
    require(set(cu['receipts'])=={public_receipt(o,cu['receipts']) for o in ext['origins']['COMMITS'].values()},'public original receipt inventory')
    observed=transition_from_checkpoint(core)
    require(all(observed.get(k)==v for l in arc['lanes'].values() for k,v in l['archive'].items()),'only public observed archive rows')
    h=p['standing_history'];require(type(h) is list and h and len(h)==len(set(h)) and all(digest(x) for x in h) and h[-1]==core['standing'],'standing history')
    require(all(len(b)<=4*1024*1024 for b in files.values()),'public storage bound')
    return core,doc,p,(ext,legacy,arc,i4,cu,r,j,a)

def consumer_state(files):
    """Versioned read-only provider admission for DiGEST. Only published
    state is consumable; the consumer still verifies exact native refs."""
    core,doc,_,_=read_runtime(files)
    require(core['snapshot']==core['public_pin']==sha(files[SNAPSHOT]),'pending output is not consumer input')
    return core


def durable(inner,meta):
    c=RecoveryCodec();q=c.unseal(inner[STATE]);a=q.pop(AKEY);require(a['migration']==meta['migration'],'migration binding')
    p=deepcopy(meta);p['control']={k:a[k] for k in ('legacy','lanes','adopted')}
    out={STATE:c.seal(dict(q,**{KEY:p})),SNAPSHOT:inner[SNAPSHOT]};read_runtime(out);return out

def control_checked(d,dp,e):
    a=checked(d,dp)
    fields=set(a)
    if a.get('schema')=='mc01-runtime-control/2':
        require('technical_rebind' in fields and type(a['technical_rebind']) is dict, 'original control required')
        fields.remove('technical_rebind')
    require(fields=={'schema','scope','owner','repository','workflow_id','environment','candidate','workflow','material','public_material','migration','enrollment'} and a['schema'] in ('mc01-runtime-control/1','mc01-runtime-control/2') and a['scope']=='PRODUCTIVE' and a['owner']==OWNER and a['repository']==PROVIDER_ID and a['workflow_id']==WF_ID and a['environment']==ENVIRONMENT,'independent productive control')
    require(a['candidate']==e['RECOVERY_DB_HEAD'] and a['workflow']==e['RECOVERY_RUNTIME_WORKFLOW_SHA256'] and digest(a['material']) and digest(a['public_material']),'control runtime binding')
    require(a['enrollment'] is None or type(a['enrollment']) is dict,'control lane');return a

def check_rebind(previous, successor, lane):
    """Only candidate/workflow and chain coordinates may change in a technical rebind."""
    require(type(previous) is dict and previous['lane']=='COMMITS' and previous['status']=='ENABLED',
            'active original COMMITS enrollment required')
    parent=pin(previous)
    require(successor['previous']==parent and successor['generation']==previous['generation']+1
            and (lane['config']==parent or lane['config']==pin(successor)), 'rebind ancestry')
    require(previous['candidate']!=successor['candidate'] or previous['workflow']!=successor['workflow'],
            'rebind has no technical change')
    mutable={'generation','previous','candidate','workflow'}
    require({k:v for k,v in previous.items() if k not in mutable}==
            {k:v for k,v in successor.items() if k not in mutable}, 'technical rebind changed authority')

def material_checked(material,mp,publication):
    m=checked(material,mp)
    require(set(m)=={'schema','boundary','custody'} and m['schema']=='mc01-runtime-material/1','private material schema')
    b=checked(m['boundary'],BOUNDARY);require(b['metric']=='COMMITS','boundary lane')
    x=m['custody'];require(set(x)=={'schema','accepted_receipt','origins','receipts','archive','metric'} and x['schema']=='mc01-runtime-public-adoption/1' and x['accepted_receipt']==ACCEPTED and pin(x)==publication,'independent public disclosure pin')
    credits={}
    for k,o in x['origins'].items():
        checked(o,k);public_receipt(o,x['receipts']);n,rows=origin_records(o);require(n=='COMMITS' and not set(credits)&set(rows),'adoption overlap');credits.update(rows)
    require(sorted(credits)==ADOPTED and set(x['receipts'])=={o['proof']['receipt'] for o in x['origins'].values()},'exact adopted identities')
    require(x['archive']['sealed']['boundary']==BOUNDARY,'adopted archive');return b,x,credits

def migration(files,prepared,tip,oh,ctl,cp,material,at,e,rest):
    """New exact productive migration from LIVE, never from rehearsal bytes."""
    c=RecoveryCodec();l=c.read(files);q=c.read(prepared);ld=c.validate(files[SNAPSHOT],l['snapshot']);qd=c.validate(prepared[SNAPSHOT],q['snapshot']);m=ctl['migration']
    require(type(m) is dict and set(m)=={'schema','scope','owner','storage','output','checkpoint','snapshot','heads','legacy','accepted_receipt','public_material','approved_at'} and m['schema']=='mc01-runtime-migration/1' and m['scope']=='PRODUCTIVE' and m['owner']==OWNER,'new migration approval')
    require(m['storage']==tip and m['output']==oh==l['public_head'] and m['checkpoint']==c.sha(files[STATE]) and m['snapshot']==l['public_pin']==c.sha(files[SNAPSHOT]) and m['legacy']==legacy_pins(l)==legacy_pins(q) and m['accepted_receipt']==ACCEPTED and m['public_material']==ctl['public_material'],'exact current LIVE migration')
    require(utc(m['approved_at'])<=utc(at) and utc(at)>utc(ld['cutoff']) and heads(q)==m['heads'] and q['credits']==l['credits'] and q['local']==l['local'] and q['public_head']==l['public_head'] and q['public_pin']==l['public_pin'],'migration fresh full observation; no intervening credit')
    no_credit_rows(q,l)
    require(qd['metrics']==ld['metrics'] and q['workflow_evidence']==l['workflow_evidence'] and q['assessments']==l['assessments'],'no unrelated adoption; reconcile legacy first')
    b,x,credits=material_checked(material,ctl['material'],ctl['public_material'])
    # No imported checkpoint or private archive. Adopt explicitly approved
    # minimized original evidence and public transition rows only.
    old=q['credits']['COMMITS'];require(not old and not q['credits']['RELEASES'],'legacy must be unmigrated')
    metric=x['metric'];want=dict(ld['metrics']['COMMITS'],value=1373,mode='BASELINE_DELTA',quality='QUALIFIED_DISJOINT_DELTA',delta=3,evidence_sha256=sha(encode([BOUNDARY,sorted(credits)])[:-1]))
    require(metric==want,'accepted metric projection')
    q['credits']['COMMITS']=credits;qd['metrics']['COMMITS']=metric
    # Full prepare may be a semantic NOOP, but the complete observation
    # witnesses a new cutoff for the changed metric (same kernel rule).
    for cells in q['scopes'].values():
        require(all(utc(cell['at'])<=utc(at) and cell['head']==cells['commit']['head'] for cell in cells.values()),'mixed migration observations')
        for cell in cells.values():cell['at']=at
    for source in qd['sources']:
        source['cutoff']=at
        if source['kind']=='commit':source['anchor']=q['scopes'][source['source_id']]['commit']['head']
    qd['cutoff']=at
    raw=c.encode(qd);q['snapshot']=c.sha(raw)
    ext=dict(schema='mc01-recovery-candidate/2',mode='ISOLATED_CANDIDATE',origins={'COMMITS':x['origins'],'RELEASES':{}})
    arc=advance_archive(read_i4(files)[4],l,q,{},dict(boundaries={}),at);arc['lanes']['COMMITS']=x['archive']
    cu=dict(schema='mc01-commits-native-custody/1',receipts=x['receipts'])
    a=initial_control(pin(m),q,{k:sorted(origin_records(o)[1]) for k,o in x['origins'].items()})
    cfg=ctl['enrollment'];require(cfg is not None and cfg['status']=='ENABLED' and all(v['anchor']==m['heads'][r] for r,v in cfg['sources'].items()),'exact initial enrollment anchors')
    rt=runtime_args(e,rest);enrollment(cfg,pin(cfg),q,'COMMITS',at,a['lanes']['COMMITS'],**rt)
    require(utc(cfg['start'])<=utc(at)<utc(cfg['expires']),'initial enrollment window')
    capture=Receipts();plan,ex=native_commits(rest,q,ext,cu,b,BOUNDARY,cfg,at,{},capture);validate_plan('COMMITS',plan,cfg,q,ext,ex,{},at)
    require(plan['origins']==x['origins'] and not capture.rows,'migration zero only')
    # Use accepted complete-domain projection to enforce the initial zero oracle.
    from mc01_candidate import project
    z=project('COMMITS',b,BOUNDARY,plan['coverage'],plan['coverage_pins'],credits,metric,at)
    require(z['status']=='QUALIFIED' and z['credits']==credits and z['metric']==metric,'initial zero domain')
    lane=a['lanes']['COMMITS'];advance_control(lane,cfg,pin(cfg));lane['exclusions']=ex
    i4={STATE:c.seal(dict(q,mc01=ext,mc01_prospective=arc)),SNAPSHOT:raw}
    inner=pack(i4,cu,empty_r(),empty_j(),a)
    return durable(inner,dict(schema=SCHEMA,migration=pin(m),public_material=ctl['public_material'],standing_history=[q['standing']],control={} ))

def runtime_args(e,rest):
    return dict(candidate_head=e['RECOVERY_DB_HEAD'],workflow_pin=e['RECOVERY_RUNTIME_WORKFLOW_SHA256'],trust_pin=rest.trust_pin,isolated_root=ISO_ROOT)

def project_runtime(files,prepared,at,e,ctl,material,rest,owner_reconcile,release=None,*,defer=False):
    c=RecoveryCodec();core,doc,p,parts=read_runtime(files);ext,legacy,arc,i4,cu,r,j,a=parts;nc=c.read(prepared)
    require(all(nc[k]==core[k] for k in ('authority','cutover','merge_boundary')) and all(nc['credits'][n]==core['credits'][n] for n in core['credits'] if n!='MERGES'),'ordinary authority/credit preservation')
    require(all(nc['credits']['MERGES'].get(k)==v for k,v in core['credits']['MERGES'].items()),'MERGES credit loss')
    no_credit_rows(nc,core)
    meta=deepcopy(p);a=deepcopy(a)
    # Only existing owner reconciliation may renew MERGES Standing. Keep
    # original origins and their old enrollment pin; new control may be needed.
    if nc['standing']!=core['standing']:
        require(owner_reconcile and nc['standing'] not in meta['standing_history'],'standing renewal owner or rollback')
        meta['standing_history'].append(nc['standing']);a['legacy']=legacy_pins(nc)
    base=read_i4(i4,c)[5];v=c.unseal(base[STATE]);v['standing']=nc['standing'];base={STATE:c.seal(v),SNAPSHOT:base[SNAPSHOT]}
    plans={};status='DISABLED';pending=None;capture=Receipts()
    if ctl is not None:
        cfg=ctl['enrollment']
        if cfg is not None:
            try:
                require(ctl['public_material']==p['public_material'],'public adoption pin drift')
                lane=a['lanes']['COMMITS']
                if 'technical_rebind' in ctl:check_rebind(ctl['technical_rebind'],cfg,lane)
                cp=pin(cfg);enrollment(cfg,cp,nc,'COMMITS',at,lane,**runtime_args(e,rest))
                advanced=deepcopy(lane);advance_control(advanced,cfg,cp)
                if cfg['status']=='REVOKED' or not utc(cfg['start'])<=utc(at)<utc(cfg['expires']):status='REVOKED_OR_EXPIRED';a['lanes']['COMMITS']=advanced
                else:
                    b=checked(material['boundary'],BOUNDARY);require(pin(material)==ctl['material'],'private material pin')
                    plan,ex=native_commits(rest,nc,ext,cu,b,BOUNDARY,cfg,at,lane['exclusions'],capture);validate_plan('COMMITS',plan,cfg,core,ext,ex,lane['exclusions'],at)
                    rs=dict(cu['receipts'],**capture.rows)
                    for o in plan['origins'].values():public_receipt(o,rs)
                    plans['COMMITS']=plan;advanced['exclusions']=ex;pending=advanced;status='HOLD'
            except (ValueError,TypeError,KeyError,OSError,TimeoutError,RecursionError) as exc:
                status='HOLD'
                # Static reasons only. Do not copy exception text or remote responses.
                known={'original AG03 unavailable','current producer bytes','original log budget',
                       'enrollment receipt binding','transferred or ambiguous branch',
                       'ambiguous branch object','transport stopped or request budget exhausted'}
                reason=exc.args[0] if exc.args and type(exc.args[0]) is str else ''
                print('COMMITS review:',reason if reason in known else 'qualification held')
    release_status=None
    new_journal=j
    if release is not None:
        release_status='HOLD'
        try:
            if release.admit(core,a,at):
                new_journal=release.observe_alternatives(j)
                rp,release_archive=release.plan(core,ext,nc,arc,new_journal,a,at)
                plans['RELEASES']=rp
            else:
                release.fresh()
                if p['schema']==V2:
                    advance_control(a['lanes']['RELEASES'],release.cfg,pin(release.cfg))
                release_status='REVOKED_OR_EXPIRED'
        except (ValueError,TypeError,KeyError,OSError,TimeoutError,RecursionError):
            pass
    def assemble(commits_ok=True,releases_ok=True):
        # Reuse the same observations on a late control change. Each invocation
        # gets a fresh copy so a rejected lane cannot leak a generation or receipt.
        accepted=plans.copy()
        control=deepcopy(a)
        metadata=deepcopy(meta)
        journal=new_journal if releases_ok and p['schema']==V2 else j
        cs,rs=status,release_status
        if not commits_ok:
            control['lanes']['COMMITS']=deepcopy(parts[-1]['lanes']['COMMITS'])
            accepted.pop('COMMITS',None)
            cs='HOLD_CONTROL_DRIFT'
        if not releases_ok:
            control['lanes']['RELEASES']=deepcopy(parts[-1]['lanes']['RELEASES'])
            accepted.pop('RELEASES',None)
            rs='HOLD_CONTROL'
        result,outcomes=overlay_prepared(base,prepared,accepted,at,_full_observation_at=at)
        if outcomes.get('COMMITS')=='QUALIFIED_ISOLATED':
            control['lanes']['COMMITS']=pending;cs='QUALIFIED'
        na=advance_archive(arc,core,nc,{},dict(boundaries={}),at)
        if outcomes.get('RELEASES')=='QUALIFIED_ISOLATED':
            na['lanes']['RELEASES']=release_archive
            advance_control(control['lanes']['RELEASES'],release.cfg,pin(release.cfg))
            journal=new_journal
            metadata['schema']=V2
            rs='QUALIFIED'
        v=c.unseal(result[STATE])
        result[STATE]=c.seal(dict(v,mc01_prospective=na))
        _,rx,*_=read_i4(result,c)
        records=deepcopy(cu['receipts'])
        for o in rx['origins']['COMMITS'].values():
            k=o['proof']['receipt']
            if k not in records:records[k]=capture.rows[k]
            public_receipt(o,records)
        out=durable(pack(result,dict(cu,receipts=records),r,journal,control),metadata)
        return out,cs if rs is None else cs+' RELEASES_'+rs
    return assemble if defer else assemble()

def authenticated_context(event,e,run,workflow_bytes):
    require(e.get('RECOVERY_MODE')=='live','A2 runtime is LIVE-compatible; isolated paths remain separate')
    notice=context(event,e,milestone_owner=True);sender=str(event['sender']['id']);require(e.get('GITHUB_JOB')=='intake' and e.get('RECOVERY_RUNTIME_ENVIRONMENT')==ENVIRONMENT and e.get('GITHUB_ACTOR_ID')==sender and str(event['repository']['id'])==PROVIDER_ID,'job/actor/event binding')
    require(run['id']==int(e['GITHUB_RUN_ID']) and run['workflow_id']==WF_ID and run['path']==WF and run['head_sha']==e['RECOVERY_DB_HEAD'] and run['head_branch']=='main' and run['event']=='workflow_dispatch' and run['status']=='in_progress' and run['run_attempt']==1 and str(run['repository']['id'])==str(run['head_repository']['id'])==PROVIDER_ID and str(run['actor']['id'])==str(run['triggering_actor']['id'])==sender,'authenticated native run')
    require(sha(workflow_bytes)==e['RECOVERY_RUNTIME_WORKFLOW_SHA256'],'independent workflow digest')
    if notice:
        r,k,n=notice['source'],notice['kind'],notice['native']
        if k in ('collaboration','milestone-owner'):number_id(n)
        elif k=='pages-head':require(oid(n),'pages notice')
        else:permitted(r,k,n)
    return notice

class Port:
    """Explicit writer port. Remote construction has no arbitrary target and
    requires exact authenticated hosted context; local uses actual GitFiles
    against local repositories only. No isolated guards are bypassed."""
    def __init__(self,base,guard,*,remote=False):
        require(type(base) is GitFiles and base.ref in (STORAGE,OUTPUT) and base.paths==frozenset((STATE,SNAPSHOT) if base.ref==STORAGE else (SNAPSHOT,)),'writer exact ref/file scope')
        if remote:require(base.address==URL,'writer exact provider')
        else:require(Path(base.address).is_absolute() and Path(base.address).is_dir() and not Path(base.address).is_symlink(),'local qualification target')
        self.base=base;self.guard=guard;self.ref=base.ref
        self.cas_guard=None
    def head(self):return self.base.head()
    def current(self):return self.base.current()
    def read(self,h):return self.base.read(h)
    def g(self,*a,**kw):return self.base.g(*a,**kw)
    def save(self,expected,files):
        if self.ref==STORAGE:read_runtime(files)
        else:
            from mc01_prod_milestone import validate_snapshot
            validate_snapshot(files[SNAPSHOT],sha(files[SNAPSHOT]))
        self.guard();return self.base.save(expected,files,before_push=self.cas_guard)

def publish(storage,output,h):
    files=storage.read(h);read_runtime(files);c=RecoveryCodec();p=c.unseal(files[STATE]);new=publish_successor(storage,output,h,files[SNAPSHOT],p)
    final=storage.read(new);core,*_=read_runtime(final)
    require(c.unseal(final[STATE])==dict(p,public_head=core['public_head'],public_pin=c.sha(final[SNAPSHOT])) and output.current()==(core['public_head'],{SNAPSHOT:final[SNAPSHOT]}),'full publication receipt')
    return new

def intake(event,e,services):
    """Single actual entrypoint logic; tests supply isolated ports and public
    synthetic transport, never production credentials. Notice is routing only."""
    notice=authenticated_context(event,e,services.run(),services.workflow_bytes());services.guard()
    storage,output=services.storage,services.output
    tip,files=storage.current();oh,of=output.current();require(tip is not None and oh is not None,'existing storage/output required')
    core,doc,meta,_=read_runtime(files)
    from mc01_prod_milestone import SCHEMA as M3, CONTROL_ENV
    if notice and notice['kind']=='milestone-owner':
        require(meta is not None and meta['schema']==M3 and e.get(CONTROL_ENV),'owner notice requires installed R2')
    if meta is not None and (meta['schema']==M3 or e.get(CONTROL_ENV)):
        from mc01_prod_milestone import intake as milestone_intake
        return milestone_intake(event,e,services,notice,tip,files,oh,of)
    if sha(files[SNAPSHOT])!=core['public_pin'] or oh!=core['public_head']:
        require(e['RECOVERY_MODE']=='live','pending live publication; no shadow acquisition');h=publish(storage,output,tip);return h,'RECOVERED_ONLY'
    require(of[SNAPSHOT]==files[SNAPSHOT] and sha(of[SNAPSHOT])==core['public_pin'],'last-good output drift')
    require(meta is None or e['RECOVERY_MODE']=='live','extended state requires live reader')
    at=services.clock();ap=e['RECOVERY_AUTHORITY_SHA256'];auth=authority(base64.b64decode(e['RECOVERY_AUTHORITY_B64'],validate=True),ap);standing=configured(e,ap,at)
    require(standing is not None and standing[0]['sources']=={DES:['merge']} and not standing[0]['keys'],'MERGES only runtime')
    require(auth and ap==core['authority'],'migration authority cannot change in this runtime')
    require(standing[1]==core['standing'] or notice is None,'standing renewal requires owner reconciliation')
    ctl,cp,material=services.control(e);rt=services.observation(auth,ap,standing,at)
    seed,tr,catalog,signatures,wf=rt
    # Legacy route without independent control is preserved, including
    # notice-specific collection. Existing extended state needs full prepare.
    legacy=files if meta is None else read_runtime(files)[3][1]
    migrating=meta is None and ctl is not None and ctl['migration'] is not None and notice is None
    full=meta is not None or notice is None
    prepared=prepare(legacy,seed,auth,ap,tr,None if full else notice,catalog,at,standing=standing,signatures=signatures,workflow=wf)
    out=prepared;status='LEGACY'
    def current_control():return services.control(e)[1]==cp and cp is not None
    release=None
    release_requested=bool(e.get('MC01_RELEASES_CONTROL_SHA256'))
    if meta is not None and release_requested:
        try:release=services.releases(e)
        except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):pass
    # Resolve at most one outstanding mutation. This path has only the source reader.
    if release is not None and meta['schema']==V2:
        journal=read_runtime(files)[3][6]
        pending=[(key,item) for key,item in journal['intents'].items()
                 if item['attempt'] and item['resolution'] is None and key not in journal['conflicts']]
        if pending:
            key,item=sorted(pending)[0]
            try:
                recovered,_=release.journal(storage,output,at,'resolve',item['origin']['authorization']['repository'],key)
            except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):
                recovered=tip
            # Any intermediate CAS must have changed only RELEASES custody.
            new_tip,new_files=storage.current()
            require(recovered==new_tip,'concurrent central journal write')
            previous=RecoveryCodec().unseal(files[STATE]);updated=RecoveryCodec().unseal(new_files[STATE])
            require(new_files[SNAPSHOT]==files[SNAPSHOT] and all(updated[k]==v for k,v in previous.items()
                    if k not in (KEY,RK)),'unrelated state advanced during recovery')
            if new_tip!=tip:
                expected=deepcopy(previous[KEY]);expected['control']['lanes']['RELEASES']=updated[KEY]['control']['lanes']['RELEASES']
                require(updated[KEY]==expected,'concurrent control change')
            tip,files=new_tip,new_files
    def control_state():
        release_ok=not release_requested
        if release is not None:
            try:
                release.fresh()
                release_ok=release.active_at(at)==release.active_at(release.clock())
            except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):release_ok=False
        return ctl is None or current_control(),release_ok

    nc=RecoveryCodec().read(prepared)
    assemble=None
    if migrating:
        try:
            require(current_control(),'migration control drift')
            out=migration(files,prepared,tip,oh,ctl,cp,material,at,e,services.native());status='MIGRATED_ZERO'
        except (ValueError,TypeError,KeyError,OSError,TimeoutError,RecursionError):out=prepared;status='MIGRATION_HOLD'
        services.before_save(nc,standing,full,notice)
        if not control_state()[0]:out=prepared;status='MIGRATION_HOLD_CONTROL_DRIFT'
    elif meta is not None:
        assemble=project_runtime(files,prepared,at,e,ctl,material,services.native(),notice is None,release,defer=True)
        services.before_save(nc,standing,full,notice)
    else:
        services.before_save(nc,standing,full,notice)
    require(storage.head()==tip and output.head()==oh,'refs moved before CAS')
    if assemble is None:
        h=storage.save(tip,out)
    else:
        class LaneDrift(Exception):
            pass
        admitted=list(control_state())
        def check_cas():
            fresh=control_state()
            if any(was and not now_ok for was,now_ok in zip(admitted,fresh)):
                admitted[:]=[was and now_ok for was,now_ok in zip(admitted,fresh)]
                raise LaneDrift()
        storage.cas_guard=check_cas
        try:
            # At most two lanes can be removed. No second native collection
            # or mutation retry: LaneDrift is raised only before git push.
            while True:
                out,status=assemble(*admitted)
                try:
                    h=storage.save(tip,out)
                    break
                except LaneDrift:
                    require(storage.head()==tip and output.head()==oh,'shared CAS moved')
        finally:
            storage.cas_guard=None
    require(storage.current()==(h,out),'state CAS readback')
    if e['RECOVERY_MODE']=='live':h=publish(storage,output,h)
    return h,status

def get_json(path,token,limit=512*1024):
    require(type(token) is str and re.fullmatch(r'[!-~]+',token),'authenticated read credential')
    h=http.client.HTTPSConnection('api.github.com',timeout=20)
    try:
        h.request('GET',path,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'beerbelgio-recovery-runtime'})
        r=h.getresponse();require(r.status==200 and not r.getheader('Retry-After'),'authenticated GET unavailable');raw=r.read(limit+1);require(len(raw)<=limit,'API bound');return json.loads(raw)
    finally:h.close()

def material_from_env(e,mp):
    parts=[e['MC01_RUNTIME_MATERIAL_B64_'+str(i)] for i in range(1,5)]
    require(all(len(x)<=48*1024 for x in parts) and parts[0] and all(parts[i] or not any(parts[i+1:]) for i in range(4)),'bounded material chunks')
    raw=base64.b64decode(''.join(parts),validate=True);z=zlib.decompressobj();b=z.decompress(raw,256*1024+1)
    require(len(b)<=256*1024 and z.eof and not z.unused_data and not z.unconsumed_tail,'material compressed bound');return canonical(b,mp)

def read_control(e,get=get_json):
    # Fresh GET through separately scoped reader. An env value alone is not
    # sufficient; stale pin/revocation/403 holds only the COMMITS lane.
    try:
        dp=e['MC01_RUNTIME_CONTROL_SHA256'];require(digest(dp),'control pin')
        require(e['MC01_CONTROL_READ_TOKEN']!=e.get('GH_TOKEN'),'separate control reader')
        row=get(CONTROL_PATH,e['MC01_CONTROL_READ_TOKEN']);require(row['name']=='MC01_RUNTIME_CONTROL','control variable identity')
        d=control_checked(canonical(row['value'].encode(),dp),dp,e)
        try:m=material_from_env(e,d['material'])
        except (ValueError,TypeError,KeyError,zlib.error):m=None
        return d,dp,m
    except (ValueError,KeyError,TypeError,OSError,TimeoutError,http.client.HTTPException,zlib.error):return None,None,None

@contextmanager
def hosted(event,e):
    """Only this adapter has a remote writer. No production authorization is
    manufactured here. Exact hosted native metadata and code checkout required."""
    token=e['GH_TOKEN'];verify_repository(REPO,token)
    runpath='/repos/'+REPO+'/actions/runs/'+str(int(e['GITHUB_RUN_ID']))
    wf=Path(WF).read_bytes();authenticated_context(event,e,get_json(runpath,token),wf)
    def checkout():
        return subprocess.check_output(['/usr/bin/git','rev-parse','HEAD'],timeout=20,text=True).strip()
    require(checkout()==e['RECOVERY_DB_HEAD'] and subprocess.check_output(['/usr/bin/git','diff','--name-only','HEAD'],timeout=20)==b'','runtime checkout drift')
    def guard():
        require(get_json('/repos/'+REPO+'/git/ref/heads/main',token)['object']['sha']==e['RECOVERY_DB_HEAD'],'runtime main drift')
    guard()
    with github_workspace(REPO,token) as (work,url,git):
        require(url==URL,'exact writer locator')
        # Enforce remote target and exact two refs at transport edge. All
        # other operations are local or read-only on the existing workspace.
        def writer_git(cwd,*args,data=None):
            if args[0]=='push':require(len(args)==4 and args[1]=='--porcelain' and args[2]==url and re.fullmatch(r'[a-f0-9]{40}:refs/heads/(storage|snapshot-output)',args[3]),'remote push allowlist')
            return git(cwd,*args,data=data)
        class Services:
            def __init__(self):
                from patrimony.cycle import reader
                self.patrimony=reader(e)
                self.storage=Port(GitFiles(work,url,writer_git,STORAGE,(STATE,SNAPSHOT)),guard,remote=True)
                self.output=Port(GitFiles(work,url,writer_git,OUTPUT,(SNAPSHOT,)),guard,remote=True)
            def run(self):return get_json(runpath,token)
            def workflow_bytes(self):return wf
            def guard(self):guard()
            def clock(self):return now()
            def control(self,e):return read_control(e)
            def collaboration_control(self,e):
                from collab01_productive import read_control
                return read_control(e,get_json)
            def collaboration_transport(self):
                from collab01 import SOURCES as COLLAB_SOURCES
                return Rest([s['locator'] for s in COLLAB_SOURCES.values()],budget=120,api_version='2022-11-28',
                            live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
            def native(self):
                t=production_trust();return DynamicRest(t,pin(t),api_version='2022-11-28',live=True,token=lambda:token)
            def releases(self,e):
                from mc01_prod_source import Api, OriginalProofs
                from mc01_release_transport import ReleaseRest
                from mc01_adapters import LOCATORS
                bundle=read_release_control(e,get_json)
                expected=e['MC01_RELEASES_CONTROL_SHA256']
                reader=e['MC01_RELEASES_SOURCE_READ_TOKEN']
                require(reader not in (token,e['MC01_CONTROL_READ_TOKEN']),'separate source reader')
                transport=ReleaseRest(list(LOCATORS.values()),budget=300,api_version='2022-11-28',
                                      live=True,token=lambda:reader,min_remaining=50)
                proofs=OriginalProofs(Api(reader,read_only=True),reader,Api(token,read_only=True),token,transport)
                def fresh():return pin(read_release_control(e,get_json))
                return ReleaseLane(bundle,expected,fresh,transport,proofs,runtime_args(e,self.native()),self.clock)

            def milestones(self,e):
                from mc01_prod_source import Api, OriginalProofs
                from mc01_release_transport import ReleaseRest
                from mc01_milestone_native import stable_scan
                from mc01_milestones import REGISTRY
                from mc01_prod_milestone import Lane, CONTROL_ENV, read_control as read_milestone_control
                bundle=read_milestone_control(e,get_json);expected=e[CONTROL_ENV]
                reader=e['MC01_RELEASES_SOURCE_READ_TOKEN']
                require(reader and reader not in (token,e['MC01_CONTROL_READ_TOKEN']),'separate milestone source reader')
                api=Api(reader,read_only=True,budget=1500)
                transport=ReleaseRest(list(REGISTRY.values()),budget=300,api_version='2022-11-28',live=True,token=lambda:reader,min_remaining=50)
                proofs=OriginalProofs(api,reader,Api(token,read_only=True,budget=200),token,transport)
                def inventory():
                    # At zero the reader must establish draft visibility. Later
                    # public inventory and exact draft authorization are separate.
                    from mc01_prod_milestone import compatibility
                    _,sealed=compatibility(self.storage.current()[1])
                    return stable_scan(api,draft_visibility=sealed is None)
                from mc01_owner_state import OwnerLane,CONTROL_ENV as OWNER_ENV,read_control as read_owner_control
                owner=None
                if e.get(OWNER_ENV):
                    from mc01_owner_native import acquire
                    from adapters import Adapter
                    grant=read_owner_control(e,get_json)
                    def original(r,row,tag,c,start,at,historical):
                        return acquire(Adapter(transport,r,REGISTRY[r],max_pages=20),proofs,row,tag,c,start,at,historical)
                    owner=OwnerLane(grant,e[OWNER_ENV],lambda:pin(read_owner_control(e,get_json)),original,self.clock)
                return Lane(bundle,expected,lambda:pin(read_milestone_control(e,get_json)),inventory,proofs,runtime_args(e,self.native()),self.clock,owner=owner)

            def observation(self,a,ap,standing,at):
                tr=Rest([v[0] for v in DES_REGISTRY_CANDIDATE.values()],budget=384,api_version='2022-11-28',live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
                directory=Path(e['RECOVERY_DES_DIRECTORY']).resolve();self.catalog_head,cat=load_catalog(directory,a['des_head'],git,token)
                raw=git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json');src,act,probe=registry(raw)
                require({r:(s['locator'],tuple(s['kinds']),s['pages']) for r,s in src.items()}=={r:(loc,ALLOWED[r],PAGES_WORKFLOWS.get(r)) for r,(loc,_) in DES_REGISTRY_CANDIDATE.items()},'registry pin')
                def blob(ref,path):
                    from memory import Blocked
                    try:return git(directory,'show',ref+':'+path)
                    except Blocked:return None
                require(e.get('RECOVERY_WORKFLOW_EVIDENCE')=='yes','workflow evidence required')
                require(get_json('/repos/BeerBelgio/Digital-EcoSystem/git/ref/heads/main',token)['object']['sha']==self.catalog_head,'catalog drift')
                from des_producer_transition import transition, source_bytes
                trans=transition()
                git(directory,'merge-base','--is-ancestor',trans['reference'],self.catalog_head)
                source_bytes(blob,trans)
                require(sha(encode(a['merge_boundary']))==trans['merge_boundary'],'DES transition boundary drift')
                return load_seed(work,url,git),tr,cat,GitHubSignatures(token),GitHubProofs(
                    src,act,probe,blob,pin=a['des_head'],merge_pin=trans['reference'],
                    merge_exclusions=trans['merges_no_credit'],merge_boundary_pin=trans['merge_boundary'])
            def before_save(self,core,standing,full,notice):
                guard();require(configured(e,e['RECOVERY_AUTHORITY_SHA256'],now())==standing,'standing inactive')
                for rid in (ALLOWED if full else [notice['source']]):
                    loc=DES_REGISTRY_CANDIDATE[rid][0]
                    require(get_json('/repos/'+loc+'/git/ref/heads/main',token)['object']['sha']==core['scopes'][rid]['commit']['head'],'source changed before CAS')
                require(get_json('/repos/BeerBelgio/Digital-EcoSystem/git/ref/heads/main',token)['object']['sha']==self.catalog_head,'catalog changed before CAS')
        yield Services()

def main():
    e=os.environ;event=json.loads(Path(e['GITHUB_EVENT_PATH']).read_bytes())
    with hosted(event,e) as s:
        h,status=intake(event,e,s);core,doc,*_=read_runtime(s.storage.read(h))
        # Same provider signal as existing workflow. In live always allow
        # renderer/publisher recovery; shadow only sends minimized pins.
        with open(e['GITHUB_OUTPUT'],'a',encoding='utf-8') as f:
            for k,v in dict(notify='yes',commit=h,pin=core['snapshot'],authority=core['authority'],standing=core['standing']).items():print(k+'='+v,file=f)
        print('Recovery runtime:',status,'storage readback',h)
if __name__=='__main__':
    # The journal deliberately requires the exact canonical Port class.
    # Executing this file as __main__ must not construct a second Port type.
    from mc01_prod_runtime import main as runtime_main
    runtime_main()
