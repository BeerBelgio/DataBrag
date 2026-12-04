"""Private informational seed. Callers supply independently approved digests from custody."""
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from memory import digest, instant, require
from operational_snapshot import (DES_REGISTRY_CANDIDATE, HISTORICAL, _collect_sources,
                                  _validate, parse, qualified_group)
from pilot import PilotRest
from snapshot_provider import SCHEMA, encode, fields, hex64, number
from des_snapshot import metric

POLICY = 'FC08-INFORMATIONAL/1'
CATALOG = '298cdd10cde9a5485b43029c7e764b09e0eff56a'
KINDS = ['repository', 'commit', 'release']


class ReadOnlyPilot(PilotRest):
    """Four one-shot sessions at 50 GET each, including their quota preflights."""
    def _allowed(self, path, q):
        super()._allowed(path, q)
        if self._preflighting:
            return
        base = '/repos/' + self.repository
        if path in (base, base + '/git/ref/heads/main'):
            require(not q, 'unexpected query')
            return
        require(path in (base+'/commits', base+'/releases'), 'FC08 endpoint')
        keys = {'page','per_page','sha'} if path.endswith('/commits') else {'page','per_page'}
        require(set(q)==keys and q['page']<=30, 'FC08 pagination')
        if not hasattr(self,'list_requests'):
            self.list_requests = Counter()
        self.list_requests[path] += 1
        require(self.list_requests[path]<=30, 'FC08 endpoint budget')


class _ObservedPilot(ReadOnlyPilot):
    """Emit only allowlisted scalar measurements. A callback error stops the session."""
    def __init__(self, *args, observer, source_id, **kwargs):
        self._observer = observer
        self._source_id = source_id
        self._responses = 0
        super().__init__(*args, **kwargs)

    def _https(self, target, headers):
        # Count wire responses before PilotRest checks status, headers and reserves.
        from transport import Wire
        result = super()._https(target, headers)
        if isinstance(result, Wire):
            self._responses += 1
        return result

    def _emit(self, phase):
        values = dict(attempts=self.requests, responses=self._responses, budget=self.budget)
        for label, quota in [('initial', self.initial_quota), ('last', self.quota)]:
            for field in ('limit', 'remaining', 'reset'):
                values[label+'_'+field] = quota[field] if quota is not None else None
        diagnostics = self.quota_diagnostics()
        for field in ('reason', 'allowance', 'protected_floor', 'effective_reset'):
            values[field] = diagnostics[field]
        values.update(diagnostics['drift'])
        try:
            self._observer(phase, source_id=self._source_id, **values)
        except BaseException:
            self.stopped = True
            raise

    def _measure(self, call, *args):
        require(not self.stopped, 'pilot stopped')
        self._emit('request_pending')
        try:
            result = call(*args)
        except BaseException:
            self.stopped = True
            self._emit('request_failed')
            raise
        self._emit('request_finished')
        return result

    def preflight(self):
        return self._measure(super().preflight)

    def get(self, path, q):
        return self._measure(super().get, path, q)


def inputs(raw, pin):
    b = parse(raw,pin)
    fields(b,'policy sources catalog projects activities values baseline_id observed_at source_cutoffs authority')
    require(b['policy']==POLICY and b['catalog']==CATALOG,'binding policy/catalog')
    expected = {rid:{'id':rid,'locator':loc,'role':role,'kinds':KINDS}
                for rid,(loc,role) in DES_REGISTRY_CANDIDATE.items()}
    require(b['sources']==expected and set(b['source_cutoffs'])==set(expected),'registry scope')
    for t in b['source_cutoffs'].values():
        require(instant(t)<=instant(b['observed_at']),'observation chronology')
    require(b['baseline_id']=='ag04-pr8-b2' and set(b['values'])==set(HISTORICAL)|{'PROJECTS','ACTIVITIES'},'baseline')
    for v in b['values'].values():
        number(v)
    fields(b['authority'],'b1 b2 checkpoint registry rules policy contract decision metrics continuity')
    for h in b['authority'].values():
        hex64(h)
    require(isinstance(b['activities'],list) and b['activities']==sorted(set(b['activities'])) and
            all(re.fullmatch(r'[A-Z0-9]+-[0-9]{3}',v) for v in b['activities']),'activities')
    ids=[]
    for project in b['projects']:
        fields(project,'id state collaboration')
        require(re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',project['id']) and
                project['state'] in ('HOLD','ACTIVE','COMPLETED') and project['collaboration'] is None,'pinned catalog')
        ids.append(project['id'])
    require(ids and ids==sorted(set(ids)), 'project inventory')
    return b


def admission(binding, pin, facts, coverage, *, delta_raw=None, delta_pin=None):
    """Called after bounded collection. A separate custody pin covers every eligible decision
    and the complete reviewed group inventory, including baseline overlap and exclusions.
    """
    b=inputs(binding,pin)
    scopes={(s['source_id'],s['kind']):s for s in coverage}
    require(len(scopes)==len(coverage) and set(scopes)=={(r,k) for r in b['sources'] for k in KINDS},'observation scope')
    require(set(facts)==set(b['sources']) and all(set(f)==set(KINDS) for f in facts.values()),'fact scope')
    for rid,s in b['sources'].items():
        repo=facts[rid]['repository'].get(rid,{})
        require(repo.get('full_name')==s['locator'] and repo.get('default_branch')=='main' and repo.get('private') is False,'repository identity')
        require(scopes[rid,'commit']['anchor'] in facts[rid]['commit'],'reachable main anchor missing')
        require(instant(scopes[rid,'commit']['cutoff'])>=instant(b['observed_at']),'pre-baseline observation')
    require((delta_raw is None)==(delta_pin is None),'decision pin missing')
    plans={}
    if delta_pin is not None:
        d=parse(delta_raw,delta_pin,limit=16*1024*1024)
        fields(d,'policy binding_sha256 coverage_sha256 plans')
        require(d['policy']==POLICY and d['binding_sha256']==pin and d['coverage_sha256']==digest(coverage),'delta scope')
        plans=d['plans'];require(type(plans) is dict and set(plans)<={'COMMITS','RELEASES'},'dynamic metric')
    out={}
    for name in HISTORICAL:
        basis=name.lower().replace(' ','-')+'-owner'
        base=dict(id=b['baseline_id'],value=b['values'][name],cutoff=b['observed_at'],scope=basis,policy=POLICY)
        if name not in plans:
            out[name]=metric(base['value'],'BASELINE_ONLY',basis,base,baseline=base)
            continue
        p=plans[name]
        fields(p,'baseline_inventory baseline_inventory_sha256 disjoint_scope_sha256 decisions expected_groups')
        for k in ('baseline_inventory_sha256','disjoint_scope_sha256'):
            hex64(p[k])
        # Exact custody-approved set difference, independent of event time.
        kind={'COMMITS':'commit','RELEASES':'release'}[name]
        inventory=p['baseline_inventory']
        require(type(inventory) is list and len(inventory)==base['value'] and
                digest(inventory)==p['baseline_inventory_sha256'],'baseline evidence inventory')
        previous=set()
        prior_tags=set()
        for item in inventory:
            fields(item,'source native tag')
            key=(item['source'],item['native'])
            require(all(type(s) is str and s for s in key) and key not in previous,'baseline group')
            previous.add(key)
            if kind=='release':
                require(type(item['tag']) is str and item['tag'],'baseline release tag')
                prior_tags.add((key[0],item['tag']))
            else:
                require(item['tag'] is None,'commit tag')
        observed={(rid,n) for rid,f in facts.items() for n in f[kind]}
        covered={};groups=set();tags=set()
        for row in p['decisions']:
            fields(row,'event relation qualification_sha256 release_object')
            e=row['event'];rid,n=e['source'],e['native'];key=(rid,n)
            require(e['metric']==name and e['kind']==kind and key in observed,'decision scope')
            if key in covered:
                require(row==covered[key],'conflicting decision')
                continue
            covered[key]=row
            hex64(row['qualification_sha256'])
            g=qualified_group(e,b['sources'],facts)
            require(instant(e['at'])<=instant(scopes[rid,kind]['cutoff']),'future decision')
            require(e['disposition']!='REVIEW' and row['relation'] in ('BASELINE_MEMBER','VERIFIED_DISJOINT'),'unresolved overlap')
            require((key in previous)==(row['relation']=='BASELINE_MEMBER'),'baseline membership mismatch')
            if g is None or row['relation']=='BASELINE_MEMBER':
                continue
            if name=='RELEASES':
                tag=facts[rid][kind][n]['tag_name']
                obj=row['release_object'];fields(obj,'tag object_sha')
                require(obj['tag']==tag and re.fullmatch('[0-9a-f]{40}',obj['object_sha']) and (rid,tag) not in tags|prior_tags,'release proof')
                tags.add((rid,tag))
            else:
                require(row['release_object'] is None,'commit proof')
            groups.add(g)
        require(set(covered)==observed and [list(g) for g in sorted(groups)]==p['expected_groups'],'incomplete approved scope')
        out[name]=metric(base['value']+len(groups),'BASELINE_DELTA',basis,
                         {'scope':p['disjoint_scope_sha256'],'inventory':p['baseline_inventory_sha256'],
                          'decisions':[digest(covered[k]) for k in sorted(covered)],
                          'baseline':base,'groups':p['expected_groups']},baseline=base,delta=len(groups))
    for name,rows in [('PROJECTS',b['projects']),('ACTIVITIES',b['activities'])]:
        out[name]=metric(len(rows),'FULL','des-catalog-'+name.lower(),rows)
    doc=dict(schema=SCHEMA,synthetic=False,policy=POLICY,cutoff=max((s['cutoff'] for s in coverage),key=instant),
             sources=coverage,metrics=out,projects=b['projects'])
    return encode(_validate(doc,False,POLICY))


def acquire_once(binding, binding_pin, go_raw, trusted_go_pin, *, code_head, token, custody, delta_raw=None, observer=None):
    """Trusted launcher verifies the running checkout and supplies its head and owner decision
    pin out of band. custody is the protected persistent directory for every launch.
    """
    import os
    from snapshot_provider import sha
    b=inputs(binding,binding_pin)
    go=parse(go_raw,trusted_go_pin)
    fields(go,'operation code_head binding_sha256 expires_at cutoffs delta_sha256')
    require(go['operation']=='FC08-ONE-READ-ONLY' and go['code_head']==code_head and
            re.fullmatch('[a-f0-9]{40}',code_head) and go['binding_sha256']==binding_pin,'prospective GO')
    import subprocess
    work=Path(__file__).resolve().parent
    head=subprocess.check_output(['git','-C',str(work),'rev-parse','HEAD'],text=True).strip()
    require(head==code_head and not subprocess.check_output(
        ['git','-C',str(work),'status','--porcelain','--untracked-files=normal']),'unreviewed checkout')
    now=datetime.now(timezone.utc)
    require(now<instant(go['expires_at']) and set(go['cutoffs'])==set(b['sources']),'expired or incomplete GO')
    for rid,t in go['cutoffs'].items():
        require(instant(b['observed_at'])<=instant(t)<=now,'approved observation cutoff')
    require(go['delta_sha256']==(None if delta_raw is None else sha(delta_raw)),'decision bundle')
    folder=Path(custody)
    require(folder.resolve()==folder and folder.is_dir() and folder.stat().st_mode&0o077==0,'protected custody')
    # Exclusive durable claim before credential access, including failed attempts.
    with (folder/(trusted_go_pin+'.used')).open('xb') as claim:
        claim.write(trusted_go_pin.encode());claim.flush();os.fsync(claim.fileno())
    active_source = None
    if observer is not None:
        observer('claimed')
    def start(s):
        nonlocal active_source
        require(datetime.now(timezone.utc)<instant(go['expires_at']),'GO expired')
        options = dict(budget=50,api_version='2022-11-28',live=True,approved=True,token=token)
        if observer is None:
            pilot = ReadOnlyPilot(s['locator'], **options)
        else:
            if active_source is not None:
                observer('source_complete', source_id=active_source)
            active_source = s['id']
            observer('source_started', source_id=active_source)
            pilot = _ObservedPilot(s['locator'], observer=observer, source_id=active_source, **options)
        pilot.preflight()
        return pilot
    facts,coverage=_collect_sources(b['sources'],go['cutoffs'],start,100,public_main_only=True)
    require(datetime.now(timezone.utc)<instant(go['expires_at']),'GO expired during collection')
    if observer is not None:
        observer('source_complete', source_id=active_source)
    raw = admission(binding,binding_pin,facts,coverage,delta_raw=delta_raw,delta_pin=go['delta_sha256'])
    if observer is not None:
        observer('acquisition_complete')
    return raw
