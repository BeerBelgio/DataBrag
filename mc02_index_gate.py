"""Mandatory INDEX admission inside MC02 projection.
Trusted context pins arrive independently of plan/notice. The plan carries
private material; no raw reports or artifact bytes are retained in checkpoint.
One isolated epoch per immutable lane boundary. No authority issuance.
"""
from copy import deepcopy
from mc01_candidate import checked,digest,group,pin,require,utc,encode
from mc02_index_admission import validate_session,epoch,sha,PROJECT,PRODUCER
from mc02_producer import config,reconcile,qualify_event
from mc02_projects import registry as check_registry

SCOPE='local:'+PROJECT
METRIC='TEST SESSIONS'
def retained(lane,n):
    """Both reader and writer enforce correspondence of origins and rows."""
    rows={k:r for k,r in lane['archive'].items() if r['scope']==SCOPE}
    st=lane.get('index')
    if st is None:
        require(not rows,'INDEX row without admitted custody');return None
    require(n==METRIC and set(st)=={'schema','epoch','producer','registry','admissions','closure','context','prior_inventory','boundary','authority'}
            and st['schema']=='mc02-index-custody/1' and all(digest(st[k]) for k in ('epoch','producer','registry','closure','context','prior_inventory','boundary','authority')) and st['boundary']==lane['boundary'],'INDEX custody schema')
    a=st['admissions'];require(type(a) is list and set(rows)=={x['row']['native'] for x in a} and len(rows)==len(a),'INDEX archive binding')
    previous=None;reports=set();names=set()
    for i,x in enumerate(a,1):
        require(set(x)=={'entry','row','reservation','start','review','material','evidence','reports','decision','context'},'INDEX admitted record')
        entry=x['entry'];r=entry['receipt'];ev=entry['event'];q=x['row']
        require(r['project']==PROJECT and r['kind']=='test' and r['epoch']==st['epoch'] and ev['stream']==pin(['MC02_PRODUCER_STREAM/1',PROJECT,'test',st['epoch'],PRODUCER,st['producer']]) and ev['sequence']==i and ev['previous']==previous and ev['receipt']==pin(r)
                and ev['identity']==q['native']==q['group']==group(PROJECT,'test',r['native']) and rows[q['native']]==q and q['epoch']==st['epoch'] and q['boundary']==st['boundary'] and q['authority']==st['authority'] and q['verdict']=='ELIGIBLE','retained INDEX origin')
        require(all(digest(x[k]) for k in ('reservation','start','review','material','evidence','decision','context')) and x['evidence']==r['evidence'] and x['decision']==q['decision'],'retained proof binding')
        require(r['native'] not in names and type(x['reports']) is list and x['reports']==sorted(set(x['reports'])) and x['reports'] and all(digest(y) for y in x['reports']) and not reports.intersection(x['reports']),'retained duplicate')
        reports.update(x['reports']);names.add(r['native']);previous=pin(ev)
    return st

def admit_plan(n,previous,plan,b,bp,g,gp,at,context,catalog):
    # Cannot bypass with an empty inventory, a generic producer row, or a
    # different kind. Separate INDEX build/revision adapters are not enrolled.
    old=retained(previous,n);rows={k:r for k,r in plan['rows'].items() if r['scope']==SCOPE}
    # This candidate has exactly one supported TEST SESSIONS producer.
    # A generic or renamed project scope must not be a back door around the
    # native admission. Expand only with independently qualified adapters.
    if n==METRIC:
        require(set(b['scopes'])=={SCOPE},'unenrolled TEST SESSIONS producer scope')
    if SCOPE not in b['scopes']:
        require(not rows and old is None,'INDEX scope dropped');return None
    require(n==METRIC and context is not None and catalog is not None,'INDEX producer authority and material mandatory')
    # Independently supplied pin. Never derive trust from the plan or receipt.
    t,tp=context;t=checked(t,tp)
    require(set(t)=={'schema','scope','boundary','grant','registry','epoch','producer','closure','coverage','initial','sessions'}
            and t['schema']=='mc02-index-admission-context/1' and t['scope']=='ISOLATED_ONLY'
            and t['boundary']==bp and t['grant']==gp and all(digest(t[k]) for k in ('registry','epoch','producer','closure','coverage','initial')),'INDEX context scope')
    d=plan['index'];require(set(d)=={'registry','epoch','producer','closure','initial','entries','new'},'INDEX plan material')
    reg=check_registry(d['registry'],t['registry'],catalog)
    e=epoch(d['epoch'],t['epoch'],t['registry'],at)
    c=config(d['producer'],t['producer'],t['registry'])
    require(e['authority']==g['authority'] and b['scopes'][SCOPE]==t['epoch'] and c['epoch']==t['epoch'] and c['project']==PROJECT and c['producer']==PRODUCER and c['kind']=='test'
            and c['adapter']==e['adapter'] and c['role']==e['role'] and c['toolchain']==e['hosts'][e['coordinator']]['toolchain'],'INDEX producer enrollment')
    initial=checked(d['initial'],t['initial'])
    require(set(initial)=={'schema','epoch','inventory','prior_native','prior_reports','proof'} and initial['schema']=='mc02-index-initial-custody/1'
            and initial['epoch']==t['epoch'] and initial['inventory']==e['initial_inventory'] and digest(initial['proof']),'initial private custody')
    prior_native=initial['prior_native'];prior_reports=initial['prior_reports']
    from mc02_index_admission import ident
    require(prior_native==sorted(set(prior_native)) and all(ident(v) for v in prior_native)
            and prior_reports==sorted(set(prior_reports)) and all(digest(v) for v in prior_reports),'prior inventory')
    accepted=deepcopy(old['admissions']) if old else []
    if old:require(all(old[k]==t[k] for k in ('epoch','producer','registry')) and old['prior_inventory']==t['initial'],'INDEX immutable epoch/custody')
    prefix=[x['entry'] for x in accepted];entries=d['entries']
    require(type(entries) is list and len(entries)<=10000,'bounded producer entries')
    summary=reconcile(c,t['producer'],entries,d['closure'],t['closure'],reg,t['registry'],catalog,prefix)
    require(d['closure']['at']==at,'current closure required')
    cover,cp=plan['coverage'][SCOPE];require(cp==t['coverage'] and cover['proof']==t['closure'],'coverage/closure binding')
    require(set(rows)=={x['event']['identity'] for x in entries} and len(rows)==len(entries)==summary['count'],'producer/row inventory')
    new=entries[len(prefix):];keys={x['event']['identity'] for x in new}
    require(set(d['new'])==keys==set(t['sessions']),'exact new evidence inventory')
    seen_native=set(prior_native)|{x['entry']['receipt']['native'] for x in accepted}
    seen_reports=set(prior_reports)|{r for x in accepted for r in x['reports']}
    for entry in new:
        r=entry['receipt'];ev=entry['event'];key=ev['identity'];p=t['sessions'][key];x=d['new'][key]
        require(set(p)=={'reservation','start','review','receipt','decision'} and all(digest(v) for v in p.values()) and set(x)=={'reservation','start','reports','review','decision','artifact'},'trusted new admission')
        # A previously approved reservation cannot be moved to another event.
        proof,result=validate_session(e,t['epoch'],t['registry'],x['reservation'],p['reservation'],x['start'],p['start'],x['reports'],x['review'],p['review'],r,p['receipt'],at,expected_previous=ev['previous'],prior_native=seen_native,prior_reports=seen_reports)
        require(result['identity']==key and result['production_credits']==0 and type(x['artifact']) is bytes and 0<len(x['artifact'])<=64*1024*1024 and sha(x['artifact'])==r['artifact'] and pin(proof)==r['evidence'],'actual private bytes')
        material=dict(schema='mc02-local-material/1',receipt=p['receipt'],artifact=r['artifact'],evidence=r['evidence'],before=None,status='BYTES_VERIFIED_ONLY')
        decision=checked(x['decision'],p['decision'])
        require(decision['verifier']==e['verifier'] and decision['verdict']=='ELIGIBLE','independent eligible decision')
        q=qualify_event(entry,c,t['producer'],reg,t['registry'],catalog,material,pin(material),decision,p['decision'],bp,g['authority'],at)
        require(q==rows[key],'derived row differs from proposed row')
        reports=sorted(v['report'] for v in proof['legs'])
        accepted.append(dict(entry=deepcopy(entry),row=deepcopy(q),reservation=p['reservation'],start=p['start'],review=p['review'],material=pin(material),evidence=pin(proof),reports=reports,decision=p['decision'],context=tp))
        seen_native.add(r['native']);seen_reports.update(reports)
    out=dict(schema='mc02-index-custody/1',epoch=t['epoch'],producer=t['producer'],registry=t['registry'],admissions=accepted,closure=t['closure'],context=tp,prior_inventory=t['initial'],boundary=bp,authority=g['authority'])
    retained(dict(archive=rows,index=out,boundary=bp),n)
    # Identical closure and already retained entries must not generate a
    # new checkpoint solely because the caller omits raw material on replay.
    if old and not new and old['closure']==out['closure']:
        require(old['authority']==out['authority'] and old['admissions']==out['admissions'],'replay custody drift')
        return old
    return out
