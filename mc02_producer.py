"""Producer adapter to the existing normal runner and evidence directory.
No watcher, database, network, per-command manual tracker or authority issuer.
One producer chain per project/kind/epoch; stable delivery/session ID is input
from the actual runner, not a random identifier per invocation.
"""
import json,os,stat
from pathlib import Path
from mc01_candidate import checked,digest,encode,group,pin,require,utc
from mc02_receipts import capture,validate,identity,load,atomic_write,KINDS,ident,check_material,qualify_material,journal_retain
from mc02_projects import receipt_project,journal_anchor
SCHEMA='mc02-producer/1'
def config(c,cp,registry_pin):
    c=checked(c,cp)
    require(set(c)=={'schema','scope','project','kind','epoch','producer','registry','adapter','toolchain','role'} and c['schema']==SCHEMA and c['scope']=='ISOLATED_ONLY'
            and ident(c['project']) and ident(c['producer']) and c['kind'] in KINDS and all(digest(c[k]) for k in ('epoch','registry','adapter','toolchain')) and c['registry']==registry_pin and c['role'] in ('OWNER','OWNER_DELEGATED'),'producer contract')
    return c
def stream(c,cp):return pin(['MC02_PRODUCER_STREAM/1',c['project'],c['kind'],c['epoch'],c['producer'],cp])
def event(c,cp,receipt,rp,seq,previous):
    r=validate(checked(receipt,rp))
    require(all(r[k]==c[k] for k in ('project','kind','epoch','role')) and r['environment']['toolchain']==c['toolchain'],'receipt/producer mismatch')
    require(type(seq) is int and seq>=1 and (previous is None if seq==1 else digest(previous)),'sequence')
    return dict(schema='mc02-producer-event/1',stream=stream(c,cp),sequence=seq,previous=previous,identity=identity(r),receipt=rp)
def inventory(c,cp,entries):
    prev=None;seen=set();rows={}
    for i,entry in enumerate(entries,1):
        require(set(entry)=={'event','receipt'},'event envelope');r=entry['receipt'];rp=pin(r);e=entry['event']
        require(e==event(c,cp,r,rp,i,prev) and e['identity'] not in seen,'producer gap, duplicate or chain drift')
        seen.add(e['identity']);rows[e['identity']]=entry;prev=pin(e)
    return dict(stream=stream(c,cp),count=len(entries),tip=prev,inventory=pin(sorted((k,pin(v['event'])) for k,v in rows.items())))
def read_stream(root,c,cp):
    root=Path(root);require(root.is_dir() and not root.is_symlink() and stat.S_IMODE(root.stat().st_mode)&0o077==0,'private evidence directory')
    prefix=stream(c,cp)+'-';paths=sorted(root.glob(prefix+'*.event.json'))
    require(len(paths)<=10000,'bounded producer stream')
    entries=[]
    for i,p in enumerate(paths,1):
        require(p.name==prefix+f'{i:08d}.event.json','missing sequence')
        entries.append(load(p))
    inventory(c,cp,entries);return entries
def produce(c,cp,registry,registry_pin,catalog,*,native,mandate,source,artifact,root,argv,stdout=None):
    c=config(c,cp,registry_pin);require(ident(native) and digest(mandate),'existing native delivery/session ID')
    from mc02_projects import registry as check_registry
    d=check_registry(registry,registry_pin,catalog)
    require(c['project'] in d['projects'] and (source is None or d['pages'].get(source['repository'])==c['project']),'producer project binding')
    root=Path(root);entries=read_stream(root,c,cp);key=group(c['project'],c['kind'],native)
    spec=dict(project=c['project'],kind=c['kind'],native=native,epoch=c['epoch'],mandate=mandate,role=c['role'],source=source)
    for x in entries:
        if x['event']['identity']==key:
            require(all(x['receipt'][k]==v for k,v in spec.items()),'producer replay conflict');return x
    # Exclusive stream lock, retained on interruption: no blind retry or
    # silently missing event. Recovery reconciles against original custody.
    lock=root/(stream(c,cp)+'.pending')
    atomic_write(lock,encode(dict(identity=key,sequence=len(entries)+1)))
    try:
        require(read_stream(root,c,cp)==entries,'concurrent producer advance')
        r=capture(spec,artifact,c['toolchain'],root,argv,stdout=stdout);receipt_project(r,registry,registry_pin,catalog)
        e=event(c,cp,r,pin(r),len(entries)+1,pin(entries[-1]['event']) if entries else None)
        out=dict(event=e,receipt=r);target=root/(stream(c,cp)+'-'+f'{len(entries)+1:08d}.event.json')
        staged=root/(target.name+'.stage');atomic_write(staged,encode(out));os.link(staged,target,follow_symlinks=False);staged.unlink()
        require(read_stream(root,c,cp)==entries+[out],'producer exact readback');lock.unlink();return out
    except BaseException:raise
def reconcile(c,cp,entries,closure,clp,registry,rp,catalog,previous):
    """External closure must bind the entire controlled stream, including
    no-op and failed sessions. Directory inventory alone never proves zero.
    Previously retained prefix cannot be replaced or truncated."""
    c=config(c,cp,rp);summary=inventory(c,cp,entries);d=checked(closure,clp)
    require(set(d)=={'schema','scope','producer','registry','summary','at','proof'} and d['schema']=='mc02-producer-closure/1' and d['scope']=='ISOLATED_ONLY' and d['producer']==cp and d['registry']==rp and d['summary']==summary and digest(d['proof']),'independent producer closure')
    utc(d['at'])
    require(entries[:len(previous)]==previous,'producer prefix lost')
    for x in entries:
        receipt_project(x['receipt'],registry,rp,catalog);require(utc(x['receipt']['completed_at'])<=utc(d['at']),'receipt after closure')
    return summary
def qualify_event(entry,c,cp,registry,rp,catalog,material,mp,decision,dp,bp,authority,at,journal=None):
    c=config(c,cp,rp);r=receipt_project(entry['receipt'],registry,rp,catalog);e=entry['event']
    require(e==event(c,cp,r,pin(r),e['sequence'],e['previous']),'producer event binding')
    require(decision['anchor']==journal_anchor(registry,rp,catalog),'catalogue custody anchor')
    q=qualify_material(r,pin(r),material,mp,decision,dp,bp,authority,at)
    if journal is not None:require(journal_retain(journal,r,pin(r),decision,dp,bp,authority,at)==q,'Journal decision mismatch')
    return q
