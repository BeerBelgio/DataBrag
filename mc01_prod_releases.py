"""RELEASES productive control and central transaction phases. No CLI or secrets by default."""
from copy import deepcopy
from adapters import Adapter
from mc01_candidate import SOURCES, OWNER, checked, digest, pin, require, utc
from mc01_adapters import LOCATORS
from mc01_i4_state import advance_archive
from mc01_prod_a import enrollment, advance_control, kernel_enrollments, validate_plan, pack
from mc01_rb_intents import add, draft_checked, productive_config, preserve, resolve, PRODUCT_CONFIG
from mc01_rb_state import _controlled_plan
from mc01_rb_b2 import observe, no_overlap
from mc01_rb_native import NativeConflict
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT

CONTROL_NAME = 'MC01_RELEASES_CONTROL'
INDEX = '1383674086'
DES_ID = '1478953693'
V2 = 'mc01-productive-runtime-state/2'

def read_control(env, get):
    from mc01_prod_runtime import CONTROL_PATH, canonical
    expected = env.get('MC01_RELEASES_CONTROL_SHA256')
    if expected is None:
        return None
    token = env['MC01_CONTROL_READ_TOKEN']
    require(token and token != env.get('GH_TOKEN'), 'independent control reader')
    path = CONTROL_PATH.rsplit('/',1)[0] + '/' + CONTROL_NAME
    row = get(path, token)
    require(row['name'] == CONTROL_NAME, 'RELEASES control identity')
    return canonical(row['value'].encode(), expected)

class ReleaseLane:
    """The bundle is pinned by the environment. The native port has no journal credential."""
    def __init__(self, bundle, control_pin, reread, transport, proofs, runtime, clock):
        checked(bundle,control_pin)
        require(set(bundle)=={'schema','enrollment','configs','boundary','bootstraps','armed'}
                and bundle['schema']=='mc01-releases-control/1', 'RELEASES control schema')
        self.bundle=bundle
        self.pin=control_pin
        self.reread=reread
        self.transport=transport
        self.proofs=proofs
        self.runtime=runtime
        self.clock=clock
        self.cfg=bundle['enrollment']
        self.configs={r:(c,pin(c)) for r,c in bundle['configs'].items()}
        require(set(self.configs)==set(SOURCES)==set(bundle['bootstraps']), 'four-source closure')
        require(bundle['armed'] in ([],[INDEX],[DES_ID]), 'one approved publication route')
        for r,(c,cp) in self.configs.items():
            src=self.cfg['sources'][r]
            require(c['schema']==PRODUCT_CONFIG and productive_config(c) and c['repository']==r and src['producer_config']==cp
                    and c['authority']==self.cfg['authority_root'] and c['boundary']==self.cfg['boundary']
                    and c['verifier']==src['verifier'] and c['receipt_verifier']==src['reusable']
                    and c['receipt_workflow']==str(src['workflow_id']) and c['dispatch_workflow_sha256']==src['caller']
                    and c['workflow_sha']==self.cfg['candidate'] and c['start']==self.cfg['start']
                    and c['expires']==self.cfg['expires'], 'producer contract')
        checked(bundle['boundary'],self.cfg['boundary'])

    def fresh(self):
        require(self.reread()==self.pin,'RELEASES independent control drift')

    def active_at(self,at):
        return self.cfg['status']=='ENABLED' and utc(self.cfg['start'])<=utc(at)<utc(self.cfg['expires'])

    def control_ready(self,r,cp):
        self.fresh()
        if r not in self.configs or self.configs[r][1]!=cp:
            return False
        c=self.configs[r][0]
        return utc(c['start'])<=utc(self.clock())<utc(c['expires']) and self.proofs.source_ready(c)

    def admit(self,core,control,at):
        self.fresh()
        cfg=self.cfg
        enrollment(cfg,pin(cfg),core,'RELEASES',at,control['lanes']['RELEASES'],**self.runtime)
        other=control['lanes']['COMMITS']['history']
        require(all(cfg['authority_root']!=x['root'] for x in other),'distinct RELEASES authority')
        return self.active_at(at)

    def observe_alternatives(self,journal):
        self.fresh()
        observed=journal
        for r,(boot,boot_pin,denied) in self.bundle['bootstraps'].items():
            checked(boot,boot_pin)
            observed=observe(Adapter(self.transport,r,LOCATORS[r],max_pages=20),observed,boot,denied)
        preserve(journal,observed)
        for key,item in observed['intents'].items():
            auth=item['origin']['authorization']
            if any(row['repository']==auth['repository'] and (row['id']==auth['draft'] or row['tag']==auth['tag'])
                   for row in observed['alternatives'].values()):
                observed['conflicts'][key]='NATIVE_ORIGIN_CONFLICT'
        return preserve(journal,observed)

    def plan(self,core,ext,prepared,archive,journal,control,at):
        cfg=self.cfg
        require(self.admit(core,control,at),'RELEASES inactive')
        boundary=self.bundle['boundary'];bp=cfg['boundary']
        old=archive['lanes']['RELEASES']
        if old['sealed'] is None:
            require(not ext['origins']['RELEASES'] and not journal['intents'],'zero adoption')
        else:
            require(old['sealed']['boundary']==bp,'sealed RELEASES boundary drift')
        lane=advance_archive({'schema':archive['schema'],'lanes':{'RELEASES':old}},core,prepared,
                             {} if old['sealed'] else {'RELEASES':(boundary,bp)},
                             {'boundaries':{} if old['sealed'] else {'RELEASES':bp}},at)['lanes']['RELEASES']
        plan=_controlled_plan(self.transport,prepared,ext,journal,boundary,bp,kernel_enrollments(cfg),
                              self.bundle['bootstraps'],self.configs,self,at,productive=True)
        validate_plan('RELEASES',plan,cfg,core,ext,{}, {},at)
        self.fresh()
        return plan,lane

    def journal(self,storage,output,at,operation,source,identity,*,publisher=None):
        """One phase per call. Native read-only recovery has no publisher capability."""
        from mc01_prod_runtime import read_runtime, durable, Port, STORAGE, OUTPUT
        require(type(storage) is Port and storage.ref==STORAGE,'central Recovery writer required')
        tip,files=storage.current()
        core,_,meta,parts=read_runtime(files)
        require(type(output) is Port and output.ref==OUTPUT and
                output.current()==(core['public_head'],{SNAPSHOT:files[SNAPSHOT]}),'recover pending output first')
        ext,legacy,archive,i4,custody,records,old,control=parts
        require(meta['schema']==V2 and archive['lanes']['RELEASES']['sealed']['boundary']==self.cfg['boundary']
                and core['snapshot']==core['public_pin'],'sealed source and published last good required')
        active=self.admit(core,control,at)
        require(source in self.configs,'source not enrolled')
        cfg,cp=self.configs[source]
        if operation=='intent':
            require(active and source in self.bundle['armed'] and self.control_ready(source,cp) and publisher is None,'publication disabled')
            auth=self.proofs.authorization(identity,cfg,cp,at)
            require(auth['operation']=='PUBLISH' and auth['repository']==source,'native owner authorization')
            scopes=[s for s in self.bundle['boundary']['scopes'] if s['repository']==source]
            require(len(scopes)==1,'unique source boundary')
            scope=scopes[0]
            boot,_,denied=self.bundle['bootstraps'][source]
            new,key=add(old,auth,pin(auth),cfg,cp,self.proofs.draft(source,auth['draft']),at,scope,boot,denied)
        else:
            key=identity
            item=old['intents'][key];origin=item['origin'];auth=origin['authorization']
            require(auth['repository']==source and not old['conflicts'],'original source or conflict')
            if operation=='attempt':
                require(active and source in self.bundle['armed'] and self.control_ready(source,cp) and origin['config_pin']==cp and publisher is not None,'publisher not armed')
                if item['attempt'] or item['resolution']:return tip,'RECONCILE_ONLY'
                require(self.proofs.authorization(auth['run'],cfg,cp,at)==auth,'original owner job changed')
                no_overlap(old,source)
                require(draft_checked(self.proofs.draft(source,auth['draft']),auth)==origin['draft_digest'],'draft drift')
                new=deepcopy(old);new['intents'][key]['attempt']={'at':at,'readback_head':tip}
            elif operation=='resolve':
                require(publisher is None and item['attempt'] and utc(self.cfg['start'])<=utc(at)<utc(self.cfg['recovery_until']),'read-only recovery window')
                try:
                    native=self.proofs.original(item,at)
                    if native is None:return tip,'HOLD_ORIGINAL'
                    new=resolve(old,key,native,pin(native),at)
                except NativeConflict:
                    new=deepcopy(old);new['conflicts'][key]='NATIVE_ORIGIN_CONFLICT'
            else:raise ValueError('unknown journal phase')
        preserve(old,new)
        if old==new:return tip,'NOOP'
        controls=deepcopy(control)
        advance_control(controls['lanes']['RELEASES'],self.cfg,pin(self.cfg))
        out=durable(pack(i4,custody,records,new,controls),meta)
        self.fresh()
        until=self.cfg['recovery_until'] if operation=='resolve' else self.cfg['expires']
        require(utc(self.cfg['start'])<=utc(self.clock())<utc(until),'phase window expired')
        def phase_guard():
            self.fresh()
            require(output.head()==core['public_head'],'output advanced during journal phase')
            require(utc(self.cfg['start'])<=utc(self.clock())<utc(until),'phase window expired')
        storage.cas_guard=phase_guard
        try:head=storage.save(tip,out)
        finally:storage.cas_guard=None
        require(storage.current()==(head,out),'phase CAS readback')
        if operation=='attempt':
            self.fresh()
            require(storage.head()==head and draft_checked(self.proofs.draft(source,auth['draft']),auth)==origin['draft_digest'],'post-attempt drift')
            def final_guard():
                require(self.control_ready(source,cp),'publisher readiness drift')
                require(storage.head()==head and output.head()==core['public_head'],'journal/output drift before mutation')
            publisher.publish(source,auth,origin['draft_digest'],final_guard)
        return head,key
