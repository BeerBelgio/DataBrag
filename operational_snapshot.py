"""FC08 operational seam, synthetic-only qualification.
No live entrypoint or credential lookup. All evidence inputs are explicit.
The original fixture and single-source validator remain unchanged.
"""
import json
import re
from adapters import Adapter
from evidence import Journal
from memory import Blocked, digest, instant, require
from snapshot_provider import SCHEMA, METRICS, KINDS, GAPS, CAP, encode, fields, number, hex64, sha
from des_snapshot import metric

# Public DES continuity candidate, NOT a live whitelist or authorization.
DES_REGISTRY_CANDIDATE = {
    '1478953693': ('BeerBelgio/Digital-EcoSystem','DES'),
    '1383674086': ('BeerBelgio/index-html','INDEX'),
    '1366402920': ('BeerBelgio/beerbelgio.github.io','HUB'),
    '1427040556': ('BeerBelgio/b4-m4l','B4M4L'),
}
SYNTHETIC_POLICY='FC08-SYNTHETIC/1'
HISTORICAL=METRICS[:6]
QUALITY={'FULL':'QUALIFIED_SCOPE','BASELINE_DELTA':'QUALIFIED_DISJOINT_DELTA',
         'BASELINE_ONLY':'FROZEN','UNKNOWN':'NOT_AVAILABLE'}

def ident(v):
    require(type(v) is str and re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',v) is not None,'invalid identity')

def numeric_id(v):
    require(type(v) is str and re.fullmatch(r'[1-9][0-9]{0,19}',v) is not None,'invalid source identity')

def parse(raw,pin,*,limit=CAP):
    require(type(raw) is bytes and len(raw)<=limit,'document bound')
    hex64(pin);require(sha(raw)==pin,'document pin')
    def pairs(xs):
        d={}
        for k,v in xs:
            require(k not in d,'duplicate key')
            d[k]=v
        return d
    try:
        doc=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs)
        require(encode(doc)==raw,'canonical bytes')
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise Blocked('invalid canonical document') from None
    return doc

def registry(doc):
    fields(doc,'synthetic policy sources')
    require(doc['synthetic'] is True and doc['policy']==SYNTHETIC_POLICY,'synthetic only')
    require(type(doc['sources']) is list and 0<len(doc['sources'])<=20,'registry size')
    ids=set();names=set();roles=set()
    for s in doc['sources']:
        fields(s,'id locator role kinds')
        numeric_id(s['id'])
        # Public real source identities may be exercised only with invented
        # wire responses. They do not authorize a live connection.
        if s['id'] in DES_REGISTRY_CANDIDATE:
            require((s['locator'],s['role'])==DES_REGISTRY_CANDIDATE[s['id']],'DES registry mismatch')
        else:
            require(type(s['locator']) is str and re.fullmatch(r'demo/[a-z0-9-]+',s['locator']) is not None,'synthetic locator')
        require(s['role'] in ('DES','INDEX','HUB','B4M4L'),'role')
        require(s['id'] not in ids and s['locator'] not in names and s['role'] not in roles,'registry collision')
        ids.add(s['id']);names.add(s['locator']);roles.add(s['role'])
        require(type(s['kinds']) is list and s['kinds']==[k for k in KINDS if k in s['kinds']]
                and 'repository' in s['kinds'] and 'commit' in s['kinds'],'scope inventory')
    require('DES' in roles,'DES source missing')
    require(not (ids & DES_REGISTRY_CANDIDATE.keys()) or ids <= DES_REGISTRY_CANDIDATE.keys(),'mixed registry namespaces')
    return {s['id']:s for s in doc['sources']}

def collect(transport, reg, cutoffs, *, page_size=100):
    """Reuse Adapter/Journal with independently scoped transport. Caller selects
    the exact registry and cutoffs. Only synthetic locators are admitted here.
    """
    sources=registry(reg)
    require(set(cutoffs)==set(sources),'cutoff scope')
    # No live transport, even if a caller constructs one by mistake.
    from transport import Rest
    require(type(transport) is Rest and transport._token is None and transport._exchange != transport._https,'offline Rest required')
    return _collect_sources(sources,cutoffs,lambda _:transport,page_size)

def _collect_sources(sources,cutoffs,transport_for,page_size,*,public_main_only=False):
    j=Journal(':memory:')
    facts={};coverage=[]
    try:
        for rid,s in sorted(sources.items()):
            cutoff=cutoffs[rid];instant(cutoff)
            a=Adapter(transport_for(s),rid,s['locator'],page_size=page_size)
            metadata=a.guard()['payload']
            require(metadata['full_name']==s['locator'],'locator mismatch')
            if public_main_only:
                require(metadata['private'] is False and metadata['default_branch']=='main','public main required')
            facts[rid]={}
            for kind in s['kinds']:
                cp=j.sync(a,kind,cutoff,full=True)
                cov=j.coverage(rid,kind)[-1]
                require(cov['scope']=='ENUMERATION' and cov['until']==cutoff,'scope incomplete')
                rows=j.rows(rid,kind)
                require(all(r['state']=='PRESENT' for r in rows),'non-present resource')
                facts[rid][kind]={r['rid']:json.loads(r['payload']) for r in rows}
                if kind=='commit':
                    for r in rows:
                        evidence=j.evidence(rid,kind,r['rid'],'account_association')
                        require(bool(evidence),'commit association missing')
                        facts[rid][kind][r['rid']]['fc08_account_association']=json.loads(evidence[-1]['record'])
                coverage.append({'source_id':rid,'kind':kind,'cutoff':cutoff,
                    'coverage':cov['quality'],'gaps':sorted(cov['gaps']),'anchor':cp['anchor']})
            require(a.head()==j.checkpoint(rid,'commit')['anchor'],'main drift across scopes')
            require(a.guard()['payload']==metadata,'metadata drift')
    finally:
        j.close()
    return facts,coverage

def validate(doc):
    """Same 0.1 fields and modes; generalizes source cardinality only.
    Synthetic policy remains mandatory. No schema or canonical fixture change.
    """
    return _validate(doc,True,SYNTHETIC_POLICY)

def _validate(doc, synthetic, policy):
    fields(doc,'schema synthetic policy cutoff sources metrics projects')
    require(doc['schema']==SCHEMA and doc['synthetic'] is synthetic and doc['policy']==policy,'snapshot policy')
    top=instant(doc['cutoff'])
    require(type(doc['sources']) is list and 0<len(doc['sources'])<=100,'scope count')
    keys=[];clocks={}
    for s in doc['sources']:
        fields(s,'source_id kind cutoff coverage gaps anchor')
        numeric_id(s['source_id']);require(s['kind'] in KINDS,'kind')
        t=instant(s['cutoff']);require(t<=top,'source beyond cutoff')
        rid=s['source_id'];require(rid not in clocks or clocks[rid]==t,'mixed source cutoff')
        clocks[rid]=t
        require(s['coverage']=='OBSERVED_NOT_EXHAUSTIVE_HISTORY' and s['gaps']==GAPS,'coverage')
        require((s['kind']=='commit' and type(s['anchor']) is str and re.fullmatch('[0-9a-f]{40}',s['anchor'])) or (s['kind']!='commit' and s['anchor'] is None),'anchor')
        keys.append((rid,KINDS.index(s['kind'])))
    require(keys==sorted(set(keys)) and max(clocks.values())==top,'scope ordering')
    require(all((rid,KINDS.index('repository')) in keys and (rid,KINDS.index('commit')) in keys for rid in clocks),'required scopes')
    require(type(doc['projects']) is list and 0<len(doc['projects'])<=1000,'projects')
    ids=[]
    for p in doc['projects']:
        fields(p,'id state collaboration');ident(p['id']);ids.append(p['id'])
        require(p['state'] in ('ACTIVE','HOLD','COMPLETED') and (p['collaboration'] is None or type(p['collaboration']) is bool),'project shape')
    require(ids==sorted(set(ids)),'project collision')
    require(type(doc['metrics']) is dict and set(doc['metrics'])==set(METRICS),'metrics')
    for m in doc['metrics'].values():
        fields(m,'value mode quality basis baseline delta evidence_sha256')
        ident(m['basis']);hex64(m['evidence_sha256'])
        mode=m['mode'];require(mode in QUALITY and m['quality']==QUALITY[mode],'metric mode')
        if mode=='UNKNOWN':
            require(m['value'] is None and m['baseline'] is None and m['delta'] is None,'unknown')
            continue
        number(m['value'])
        if mode=='FULL':
            require(m['baseline'] is None and m['delta'] is None,'full')
            continue
        b=m['baseline'];fields(b,'id value cutoff scope policy');ident(b['id']);number(b['value'])
        require(b['scope']==m['basis'] and b['policy']==doc['policy'] and instant(b['cutoff'])<=top,'baseline')
        if mode=='BASELINE_ONLY':
            require(m['value']==b['value'] and m['delta'] is None,'frozen')
        else:
            number(m['delta']);require(m['value']==b['value']+m['delta'],'delta')
    require(doc['metrics']['PROJECTS']['mode']=='FULL' and doc['metrics']['PROJECTS']['value']==len(ids),'catalog count')
    return doc

def decode(raw,pin):
    return validate(parse(raw,pin))

def semantic(doc):
    validate(doc)
    return _semantic(doc)

def _semantic(doc):
    return digest({'schema':doc['schema'],'synthetic':doc['synthetic'],'policy':doc['policy'],
      'projects':doc['projects'],'metrics':doc['metrics'],
      'scopes':[{k:v for k,v in s.items() if k not in ('cutoff','anchor')} for s in doc['sources']]})

def catalog_from_des(root, dashboard):
    """Use the existing trusted DES parser, not a second counting grammar.
    Caller must independently pin the DES checkout and parser before invocation.
    No subprocess, network or import of untrusted PR code here.
    Returns minimal states and actual open ID inventory (private until approved).
    """
    root=root.resolve();projects=[];activities=[]
    for folder in sorted((root/'PROJECTS').iterdir()):
        if not folder.is_dir() or folder.name.startswith('_'):
            continue
        require(not folder.is_symlink(),'catalog symlink')
        ident(folder.name)
        paths=[folder/n for n in ('STATUS.md','NEXT-STEPS.md','CHANGELOG.md')]
        require(all(p.is_file() and not p.is_symlink() for p in paths),'incomplete diary')
        status=dashboard.status_data(paths[0].read_text(encoding='utf-8'),paths[0])
        tasks=dashboard.tasks_data(paths[1].read_text(encoding='utf-8'),paths[1],status)
        state=status['work_state']
        states = dict.fromkeys(('TO_PREPARE','READY_FOR_CODEX','IN_CODEX','CODEX_DELIVERED_REVIEW','AWAITING_MATTE_TEST','FEEDBACK_READY'),'ACTIVE')
        states.update(PAUSED='HOLD', DONE='COMPLETED', COMPLETED='COMPLETED')
        require(state in states,'unmapped DES work state')
        projects.append({'id':folder.name,'state':states[state],'collaboration':None})
        activities.extend(t['id'] for t in tasks)
    require(projects and len(activities)==len(set(activities)),'catalog collision')
    return projects,sorted(activities)

def qualified_group(event, sources, facts):
    """Consume already qualified decisions, never grant credit from a REST fact.
    Fact digest binds exact normalized payload. The decision's evidence digest
    is an independently authorized input, not a proof invented by this module.
    """
    fields(event,'metric source kind native at fact_sha256 evidence_sha256 disposition')
    name=event['metric'];rid=event['source'];kind=event['kind'];native=event['native']
    require(name in HISTORICAL and rid in sources,'event scope')
    require(kind in ('commit','release','pr','run'),'event kind')
    require(type(native) is str and native in facts[rid].get(kind,{}),'qualified fact missing')
    payload=facts[rid][kind][native]
    hex64(event['evidence_sha256']);require(event['fact_sha256']==digest(payload),'fact drift')
    instant(event['at'])
    require(event['disposition'] in ('ELIGIBLE','EXCLUDED','SUPPORT','REVIEW','MAINTENANCE'),'disposition')
    if event['disposition']!='ELIGIBLE':
        return None
    if name=='COMMITS':
        require(kind=='commit','commit mapping')
        # Git committer time is a historical proxy, not authenticated authorship.
        require(event['at']==payload['git_committer']['date'],'commit time mismatch')
        account=payload['fc08_account_association']['author']
        login=(account or {}).get('login','')
        require('[bot]' not in (login+' '+payload['git_author']['name']).lower(),'bot excluded by historical predicate')
        require(account is not None,'unqualified account association')
        return (rid,kind,native)
    if name=='RELEASES':
        require(kind=='release' and payload['draft'] is False and payload['prerelease'] is False
                and payload['published_at']==event['at'],'release mapping')
        return (rid,kind,native)
    if name=='MERGES':
        require(kind=='pr' and sources[rid]['role']=='DES' and payload['state']=='closed'
                and payload['merged_at']==event['at'] and payload['merge_commit_sha'],'merge mapping')
        return (rid,kind,str(payload['number']))
    if name=='BUILDS':
        require(kind=='run' and payload['status']=='completed' and payload['conclusion']=='success'
                and payload['head_branch']=='main' and payload['name']=='pages build and deployment'
                and event['at']==(payload['run_started_at'] or payload['created_at']),'build mapping')
        return (rid,'pages-head',payload['head_sha'])
    raise ValueError('local metric cannot derive from REST')

def build(transport, registry_raw, registry_pin, authority_raw, authority_pin, cutoffs, *, page_size=100):
    """Exact independently pinned synthetic authority bundle. Historical
    metrics freeze unless a separately qualified complete decision scope exists.
    No actual baseline values or private authority inputs in this checkout.
    """
    reg=parse(registry_raw,registry_pin);sources=registry(reg)
    auth=parse(authority_raw,authority_pin)
    fields(auth,'synthetic policy registry_sha256 projects activities plans decisions')
    require(auth['synthetic'] is True and auth['policy']==reg['policy'] and auth['registry_sha256']==registry_pin,'authority binding')
    require(type(auth['plans']) is dict and set(auth['plans'])==set(HISTORICAL),'plan inventory')
    require(type(auth['decisions']) is list and len(auth['decisions'])<=2000,'decision bound')
    require(type(auth['activities']) is list and auth['activities']==sorted(set(auth['activities'])),'activity identity')
    for x in auth['activities']:
        require(type(x) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',x) is not None,'invalid activity identity')
    facts,coverage=collect(transport,reg,cutoffs,page_size=page_size)
    top=max(cutoffs.values(),key=instant)
    # Conflict detection before aggregation; replay identical evidence is a no-op.
    decisions={}
    for e in auth['decisions']:
        group=qualified_group(e,sources,facts)
        key=(e['metric'],e['source'],e['kind'],e['native'])
        require(instant(e['at'])<=instant(cutoffs[e['source']]),'future event')
        require(key not in decisions or decisions[key][0]==e,'conflicting decision')
        decisions[key]=(e,group)
    out={}
    for name in HISTORICAL:
        p=auth['plans'][name];fields(p,'mode basis baseline scope_proof_sha256 expected_groups')
        mode=p['mode'];ident(p['basis']);require(mode in QUALITY,'plan mode')
        b=p['baseline'];proof=p['scope_proof_sha256'];expected=p['expected_groups']
        relevant=[(e,g) for e,g in decisions.values() if e['metric']==name]
        if mode in ('UNKNOWN','BASELINE_ONLY'):
            require(not relevant and proof is None and expected==[],'frozen/unknown cannot adopt')
            if mode=='UNKNOWN':
                require(b is None,'unknown baseline')
                out[name]=metric(None,mode,p['basis'],{'mode':mode,'basis':p['basis']})
            else:
                require(type(b) is dict,'missing baseline')
                out[name]=metric(b['value'],mode,p['basis'],b,baseline=b)
            continue
        # The independently approved proof is a prerequisite, never inferred
        # from a timestamp or API enumeration. Exact expected qualified group
        # inventory detects omission, including a vanished post-baseline event.
        require(name not in ('REVISIONS','TEST SESSIONS'),'local metric requires separate evidence')
        hex64(proof)
        require(type(expected) is list and expected==sorted(expected) and all(type(g) is list and len(g)==3 and all(type(x) is str for x in g) for g in expected),'group inventory')
        require(len(expected)==len({tuple(g) for g in expected}),'duplicate expected group')
        require(all(e['disposition']!='REVIEW' for e,g in relevant),'unresolved eligible scope')
        # No eligible event outside the independently approved scope inventory.
        if name=='RELEASES':
            tags=set()
            for e,g in relevant:
                if g is None:continue
                tag=(e['source'],facts[e['source']]['release'][e['native']]['tag_name'])
                require(tag not in tags,'release tag conflict');tags.add(tag)
        groups=set()
        for e,g in relevant:
            if g is None:continue
            if mode=='BASELINE_DELTA':
                require(type(b) is dict and instant(e['at'])>instant(b['cutoff']),'baseline overlap')
            groups.add(g)
        require([list(g) for g in sorted(groups)]==expected,'qualified inventory mismatch')
        ev={'scope_proof_sha256':proof,'groups':expected,'basis':p['basis']}
        if mode=='FULL':
            require(b is None,'full plus baseline')
            out[name]=metric(len(groups),mode,p['basis'],ev)
        else:
            require(type(b) is dict,'missing baseline')
            ev['baseline']=b
            out[name]=metric(b['value']+len(groups),mode,p['basis'],ev,baseline=b,delta=len(groups))
    out['PROJECTS']=metric(len(auth['projects']),'FULL','des-catalog-projects',auth['projects'])
    out['ACTIVITIES']=metric(len(auth['activities']),'FULL','des-catalog-activities',auth['activities'])
    doc={'schema':SCHEMA,'synthetic':True,'policy':reg['policy'],'cutoff':top,
         'sources':coverage,'metrics':out,'projects':auth['projects']}
    return encode(validate(doc))
