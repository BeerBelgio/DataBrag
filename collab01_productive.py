"""COLLAB-01 productive qualitative control. No numeric authority or writer.

Owner-configured canonical bytes fetched by the separate Control Reader.
Only the existing R2 Intake may invoke this path. Durable grants/admissions
are public-minimal and append-only. Missing pin pauses new collection;
explicit revocation is terminal for this root. No retrospective mandate.
"""
from copy import deepcopy
from collab01 import SOURCES, OWNER, authority as isolated_authority, collect_records
from memory import instant, require
from operational_snapshot import parse
from recovery_operational import group, store_provenance, number_id, oid
from snapshot_provider import encode, fields, hex64, sha

NAME = 'COLLAB01_CONTROL'
ENV = NAME + '_SHA256'
PATH = '/repos/BeerBelgio/DataBrag/environments/recovery-databrag/variables/' + NAME
SCHEMA = 'des-collab01-control/1'


def control_shape(g):
    fields(g, 'schema scope owner migration root generation previous status valid_from expires prospective_since sources historical')
    require(g['schema'] == SCHEMA and g['scope'] == 'PRODUCTIVE_QUALITATIVE_ONLY' and g['owner'] == OWNER,
            'qualitative control identity')
    hex64(g['migration']); hex64(g['root'])
    require(g['root'] != g['migration'] and type(g['generation']) is int and g['generation'] > 0 and
            g['status'] in ('ENABLED','REVOKED'), 'qualitative control shape')
    if g['generation'] == 1: require(g['previous'] is None and g['status'] == 'ENABLED', 'initial control')
    else: hex64(g['previous'])
    require(instant(g['valid_from']) <= instant(g['prospective_since']) < instant(g['expires']), 'qualitative window')
    # Reuse the exact reviewed scope and historical schema; no numeric routes,
    # even if an administrator accidentally supplies a Standing/MC01 grant.
    v = {k:g[k] for k in ('owner','valid_from','expires','prospective_since','sources','historical')}
    v.update(schema='des-collab01-isolated/1',scope='ISOLATED_NO_CREDIT')
    raw=encode(v);isolated_authority(raw,sha(raw),g['prospective_since'])
    return g


def control_pin(g):
    return sha(encode(g))


def active(g,at):
    return g['status']=='ENABLED' and instant(g['prospective_since']) <= instant(at) < instant(g['expires'])


def read_control(e,get):
    expected=e.get(ENV)
    if not expected:return None
    hex64(expected)
    reader=e.get('MC01_CONTROL_READ_TOKEN')
    require(reader and reader not in (e.get('GH_TOKEN'),e.get('MC01_RELEASES_SOURCE_READ_TOKEN')), 'separate control reader')
    row=get(PATH,reader)
    require(row['name']==NAME and type(row['value']) is str, 'qualitative variable identity')
    return control_shape(parse(row['value'].encode(),expected,limit=16384))


def successor(old,new):
    require(new['generation']==old['generation']+1 and new['previous']==control_pin(old) and
            old['status']=='ENABLED', 'qualitative generation drift or revoked root')
    fixed=('schema','scope','owner','migration','root','valid_from','prospective_since','sources','historical')
    require(all(new[k]==old[k] for k in fixed), 'qualitative authority changed outside review')
    # Revocation can be recorded after expiration. Renewal is explicit and
    # cannot shorten or shift the original prospective boundary.
    require(instant(new['expires'])>=instant(old['expires']), 'qualitative expiry regressed')


def validate_custody(records,migration):
    q=records.get('qualitative')
    if q is None:return
    fields(q,'history adopted')
    require(type(q['history']) is list and q['history'] and type(q['adopted']) is dict, 'qualitative custody')
    known={}
    for i,g in enumerate(q['history']):
        control_shape(g);require(g['migration']==migration and g['generation']==i+1, 'qualitative history binding')
        if i:successor(q['history'][i-1],g)
        known[control_pin(g)]=g
    for key,p in q['adopted'].items():
        fields(p,'control at evidence kind proof observed_head')
        hex64(key);hex64(p['evidence']);oid(p['observed_head'])
        require(p['control'] in known and key in records['collaboration'], 'unbound qualitative evidence')
        g=known[p['control']];r=records['collaboration'][key]
        require(active(g,p['at']) and r['repository'] in g['sources'] and r['accepted_by_owner'] is True and
                r['execution']=='EXTERNAL' and key==group(r['repository'],'collaboration',r['pr']) and
                p['evidence']==sha(encode(r)), 'qualified record drift')
        fields(p['proof'],'merged_at fork');number_id(p['proof']['fork'])
        require(p['proof']['fork']!=r['repository'] and instant(p['proof']['merged_at'])<=instant(p['at']),
                'qualitative proof chronology')
        if p['kind']=='HISTORICAL':
            require(any(all(r[k]==x[k] for k in ('repository','pr','number','head','merge')) and
                        all(p['proof'][k]==x[k] for k in ('fork','merged_at')) for x in g['historical']),
                    'historical grant binding')
        else:
            require(p['kind']=='PROSPECTIVE' and instant(p['proof']['merged_at'])>=instant(g['prospective_since']),
                    'prospective grant binding')


def collect(records,scopes,g,at,transport,migration,owner_reconcile):
    """Prepare immutable provenance in memory; writer is exclusively Intake."""
    control_shape(g);validate_custody(records,migration)
    out=deepcopy(records);q=out.setdefault('qualitative',dict(history=[],adopted={}))
    gp=control_pin(g);require(g['migration']==migration, 'qualitative migration binding')
    if not q['history'] or gp!=control_pin(q['history'][-1]):
        require(owner_reconcile, 'qualitative authority change requires owner reconcile')
        if q['history']:successor(q['history'][-1],g)
        else:require(g['generation']==1 and g['previous'] is None and g['status']=='ENABLED', 'qualitative initial authority')
        require(instant(g['valid_from'])<=instant(at), 'qualitative authority not yet active')
        q['history'].append(deepcopy(g))
    if active(g,at):
        heads={rid:scopes[rid]['commit']['head'] for rid in g['sources']}
        retained={(out['collaboration'][key]['repository'],out['collaboration'][key]['pr'])
                  for key,p in q['adopted'].items() if p['kind']=='HISTORICAL'}
        for record,proof,kind in collect_records(g,at,transport,heads,retained_historical=retained):
            key=group(record['repository'],'collaboration',record['pr'])
            store_provenance(out,record)
            if key not in q['adopted']:
                q['adopted'][key]=dict(control=gp,at=at,evidence=sha(encode(record)),kind=kind,
                                       proof=deepcopy(proof),observed_head=heads[record['repository']])
            else:
                p=q['adopted'][key]
                require(p['proof']==proof and p['evidence']==sha(encode(record)), 'qualitative replay conflict')
    require(out['decisions']==records['decisions'] and all(out['collaboration'].get(k)==v for k,v in records['collaboration'].items()),
            'qualitative custody or decision drift')
    validate_custody(out,migration)
    return out


class IntakeControl:
    def __init__(self,e,services,at,migration,core,owner_reconcile,other_roots=()):
        self.services=services;self.e=e;self.at=at;self.migration=migration;self.owner_reconcile=owner_reconcile
        self.g=services.collaboration_control(e) if e.get(ENV) else None
        require(not e.get(ENV) or self.g is not None, 'configured qualitative control missing')
        if self.g is not None:
            control_shape(self.g)
            require(control_pin(self.g)==e[ENV] and self.g['migration']==migration and
                    self.g['root'] not in {core[k] for k in ('authority','standing','cutover','merge_boundary')} | set(other_roots), 'qualitative control binding')
            self.fresh()

    def fresh(self):
        if self.g is not None:
            other=self.services.collaboration_control(self.e)
            require(other==self.g and control_pin(other)==self.e[ENV] and
                    active(self.g,self.at)==active(self.g,self.services.clock()), 'qualitative control drift')

    def apply(self,records,scopes,transport):
        if self.g is None:return records
        return collect(records,scopes,self.g,self.at,transport,self.migration,self.owner_reconcile)
