"""Additive R2 owner-origin state and local Intake candidate.

No hosted control reader or native proof transport is installed by this tranche.
Only an independently authenticated control and original-proof adapter may
construct OwnerLane. Existing App journal and historical reservations are immutable.
"""
from copy import deepcopy
from mc01_candidate import OWNER, checked, digest, native_id, pin, require, utc
from mc01_milestones import REGISTRY, identity, tag_identity
from mc01_owner_release import _receipt

KEY = 'owner_publications'
SCHEMA = 'mc01-owner-publications/1'
CONTROL = 'mc01-owner-publication-control/1'

def control_checked(g, gp):
    checked(g, gp)
    require(set(g) == {'schema','scope','owner','root','milestone_root','boundary',
                        'generation','previous','status','start','expires','sources'}
            and g['schema'] == CONTROL and g['scope'] == 'PRODUCTIVE_OWNER_PUBLICATION'
            and type(g['owner']) is int and g['owner'] == OWNER
            and all(digest(g[k]) for k in ('root','milestone_root','boundary'))
            and g['root'] != g['milestone_root'] and type(g['generation']) is int
            and g['generation'] > 0 and
            (g['previous'] is None if g['generation'] == 1 else digest(g['previous']))
            and g['status'] in ('ENABLED','REVOKED')
            and type(g['sources']) is list and g['sources'] == sorted(set(g['sources']))
            and bool(g['sources']) and set(g['sources']) <= set(REGISTRY)
            and utc(g['start']) < utc(g['expires']), 'owner control')
    return g

def active(g, at):
    return g['status'] == 'ENABLED' and utc(g['start']) <= utc(at) < utc(g['expires'])

def successor(old, new):
    fixed = ('schema','scope','owner','root','milestone_root','boundary','start','sources')
    require(new['generation'] == old['generation'] + 1 and new['previous'] == pin(old)
            and old['status'] == 'ENABLED' and all(new[k] == old[k] for k in fixed)
            and utc(new['expires']) >= utc(old['expires']), 'owner control chain')

def app_keys(s):
    ids,tags=set(),set()
    for i in s['journal']['intents'].values():
        a=i['origin']['authorization'];r=a['repository']
        ids.add(identity(r,a['draft']));tags.add(tag_identity(r,a['tag']))
    return ids,tags

def owner_keys(s):
    q=s.get(KEY,{}).get('origins',{})
    return set(q), {tag_identity(o['proof']['receipt']['repository'],o['proof']['receipt']['tag']) for o in q.values()}

def proof_checked(p, c, g, at):
    require(set(p) == {'receipt','receipt_pin','job','config_pin','started_at','completed_at'}
            and p['receipt_pin'] == pin(p['receipt']) and p['config_pin'] == pin(c)
            and native_id(p['job']) and active(g,at), 'retained owner proof')
    d=_receipt(p['receipt'],c,g['start'],at)
    require(d['repository'] in g['sources'] and utc(d['published_at']) <= utc(p['started_at'])
            <= utc(p['completed_at']) <= utc(at), 'owner proof time/scope')
    return d

def validate_state(s):
    if KEY not in s:return
    q=s[KEY]
    require(set(q)=={'schema','history','origins'} and q['schema']==SCHEMA
            and type(q['history']) is list and q['history'] and type(q['origins']) is dict,
            'owner durable state')
    ms=s['history'][0]
    grants={}
    for i,g in enumerate(q['history'],1):
        control_checked(g,pin(g))
        require(g['generation']==i and g['milestone_root']==ms['root']
                and g['boundary']==s['boundary_pin'] and g['root'] not in ms['legacy'].values()
                and utc(g['start'])>=utc(s['boundary']['baseline']['cutoff']), 'owner authority binding')
        if i==1:require(g['status']=='ENABLED','initial owner authority')
        else:successor(q['history'][i-2],g)
        grants[pin(g)]=g
    configs={pin(b):b for b in s['history']}
    ai,atags=app_keys(s);seen_tags=set();runs=set();jobs=set()
    for k,o in q['origins'].items():
        require(set(o)=={'proof','proof_pin','grant','milestone','adopted_at'}
                and o['proof_pin']==pin(o['proof']) and o['grant'] in grants
                and o['milestone'] in configs,'owner durable proof binding')
        p=o['proof'];r=p['receipt']['repository'];b=configs[o['milestone']]
        g=grants[o['grant']];a=o['adopted_at']
        require(b['status']=='ENABLED' and utc(b['start'])<=utc(a)<utc(b['expires'])
                and utc(a)<=utc(s['projection_at']), 'owner retained milestone enrollment')
        d=proof_checked(p,b['configs'][r],g,a)
        ik,tk=identity(r,d['release']),tag_identity(r,d['tag'])
        require(k==ik and ik not in ai and ik not in s['reserved']['ids']
                and tk not in atags and tk not in s['reserved']['tags'] and tk not in seen_tags
                and (r,d['run']) not in runs and (r,p['job']) not in jobs, 'cross-path owner identity reuse')
        seen_tags.add(tk);runs.add((r,d['run']));jobs.add((r,p['job']))

def preserve(old,new):
    if KEY not in old:return
    require(KEY in new and new[KEY]['history'][:len(old[KEY]['history'])]==old[KEY]['history']
            and all(new[KEY]['origins'].get(k)==v for k,v in old[KEY]['origins'].items()),
            'owner history or credit lost')

def credit_rows(s):
    rows={}
    for k,o in s.get(KEY,{}).get('origins',{}).items():
        d=o['proof']['receipt']
        rows[k]={'fact':pin([d['repository'],d['release'],d['tag'],d['target'],d['published_at'],d['prerelease']]),
                 'decision':pin([o['grant'],o['milestone'],o['proof_pin']]),'native':k}
    return rows

class OwnerLane:
    def __init__(self,g,gp,reread,proof,clock):
        self.g=control_checked(g,gp);self.gp=gp;self.reread=reread;self.proof=proof;self.clock=clock
    def fresh(self,at):
        require(self.reread()==self.gp and active(self.g,at)==active(self.g,self.clock()),
                'owner control drift/window')
    def admit(self,s,at,*,owner_reconcile):
        self.fresh(at);out=deepcopy(s);g=self.g
        require(g['milestone_root']==s['history'][0]['root'] and g['boundary']==s['boundary_pin'],
                'owner control not bound to sealed milestone lane')
        if KEY not in out:
            require(owner_reconcile and g['generation']==1 and g['status']=='ENABLED'
                    and utc(s['projection_at'])<=utc(at)<=utc(g['start']),
                    'owner zero enrollment requires prospective owner reconcile')
            out[KEY]={'schema':SCHEMA,'history':[deepcopy(g)],'origins':{}}
        elif pin(out[KEY]['history'][-1])!=self.gp:
            require(owner_reconcile,'owner control change requires owner reconcile')
            successor(out[KEY]['history'][-1],g)
            out[KEY]['history'].append(deepcopy(g))
        validate_state(out);preserve(s,out);return out
    def pending(self,s,inventory):
        """Defer reservation until original proof resolves; no inferred actor."""
        ids,tags=owner_keys(s);ai,atags=app_keys(s);pending={}
        for r,src in inventory['sources'].items():
            for row in src['releases']:
                ik,tk=identity(r,row['id']),tag_identity(r,row['tag'])
                if ik in ids:
                    d=s[KEY]['origins'][ik]['proof']['receipt']
                    require(row['tag']==d['tag'] and not row['draft'] and
                            src['tags'][row['tag']]['target']==d['target'] and
                            (row['prerelease'] is d['prerelease'] or (d['prerelease'] and not row['prerelease'])),
                            'credited owner identity drift')
                    continue
                require(tk not in tags,'credited owner tag reused')
                if row['draft'] or ik in ai or tk in atags or ik in s['reserved']['ids'] or tk in s['reserved']['tags']:
                    continue
                if any(r in g['sources'] and utc(g['start'])<utc(row['published_at'])<utc(g['expires'])
                       for g in s[KEY]['history'] if g['status']=='ENABLED'):
                    pending[ik]=(r,row,src['tags'][row['tag']])
        return pending
    def collect(self,s,inventory,at):
        self.fresh(at);out=deepcopy(s);pending=self.pending(s,inventory)
        if not active(self.g,at):return out,bool(pending)
        b=s['history'][-1];unresolved=False
        for k,(r,row,tag) in sorted(pending.items()):
            if r not in self.g['sources'] or utc(row['published_at'])<=utc(self.g['start']):
                unresolved=True;continue
            p=self.proof(r,row,tag,b['configs'][r],self.g['start'],at)
            if p is None:unresolved=True;continue
            d=proof_checked(p,b['configs'][r],self.g,at)
            require(d['repository']==r and d['release']==row['id'] and d['tag']==row['tag']
                    and d['target']==tag['target'] and d['prerelease'] is row['prerelease']
                    and d['published_at']==row['published_at'],'owner inventory/proof mismatch')
            out[KEY]['origins'][k]={'proof':deepcopy(p),'proof_pin':pin(p),'grant':self.gp,
                                  'milestone':pin(b),'adopted_at':at}
        if out[KEY]['origins']!=s[KEY]['origins']:out['projection_at']=at
        self.fresh(at);validate_state(out);preserve(s,out);return out,unresolved
