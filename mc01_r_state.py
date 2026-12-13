"""MC01-R isolated wrapper of I4 actual_cycle and the existing Git CAS.
Custody is stored even when RELEASES is held; no additional repository or DB.
"""
from copy import deepcopy
from pathlib import Path
from mc01_candidate import SOURCES,checked,pin,require
from mc01_adapters import LOCATORS
from mc01_release_custody import empty,validate,preserve,collect,ArchivedProofs,archive_for_projection
from mc01_i4_state import read_i4,actual_cycle
from mc01_i4_integration import releases
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT

KEY='mc01_release_custody'

def read_r(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);custody=payload.pop(KEY,None)
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,ext,_,_,_,_=read_i4(inner,c);archive=validate(custody if custody is not None else empty())
    # No migration of preexisting unbound RELEASES credits by convenience.
    for o in ext['origins']['RELEASES'].values():
        p=o['proof'];matches=[v for v in archive['records'].values() if v['event']==dict(repository=p['repository'],id=p['release'],tag=p['tag'],target=p['target'],at=p['at'])]
        require(len(matches)==1,'credited release origin absent from custody')
        s=matches[0]['source'];require(p['receipt']==pin([s['run'],s['job'],s['receipt'],s['reusable_sha']]),'credited receipt drift')
    return inner,archive

class Store:
    def __init__(self,storage,tip,old,new):
        self.base=storage;self.ref=storage.ref;self.address=storage.address;self.tip=tip
        self.old=old;self.new=preserve(old,new)
    def current(self):
        tip,files=self.base.current();require(tip==self.tip,'custody CAS changed')
        inner,old=read_r(files);require(old==self.old,'custody state changed');return tip,inner
    def save(self,tip,files):
        require(tip==self.tip,'custody CAS boundary')
        c=RecoveryCodec();p=c.unseal(files[STATE]);require(KEY not in p,'nested custody')
        raw={STATE:c.seal(dict(p,**{KEY:self.new})),SNAPSHOT:files[SNAPSHOT]}
        read_r(raw);head=self.base.save(tip,raw);require(self.base.read(head)==raw,'custody exact readback');return head
    def read(self,head):return read_r(self.base.read(head))[0]
    def head(self):return self.base.head()

def cycle(storage,seed,authority,authority_pin,transport,notice,catalog,at,plans,*,candidate,candidate_pin,boundaries,standing,signatures,workflow,
          source_configs,providers,release_boundary,bootstraps,enrollments,release_transport,original_providers=None,oracles=None):
    from adapters import Adapter
    from mc01_release_transport import ReleaseRest
    require(storage.ref=='refs/heads/mc01-isolated' and Path(storage.address).is_absolute() and
            Path(storage.address).is_dir() and not Path(storage.address).is_symlink(),'isolated storage only')
    tip,files=storage.current();require(tip is not None,'missing checkpoint')
    inner,old=read_r(files);core,ext,_,_,_,_=read_i4(inner);archive=deepcopy(old)
    scans={};plans=dict(plans);require('RELEASES' not in plans,'release plan must use custody')
    # Distinct bounded transport: a RELEASES scan exhausting its request
    # budget cannot prevent the independent legacy MERGES acquisition.
    if isinstance(release_transport,ReleaseRest) and release_transport is not transport:
        for r,(cfg,cp) in source_configs.items():
            try:
                require(r in SOURCES,'source custody scope')
                archive,scans[r]=collect(Adapter(release_transport,r,LOCATORS[r],max_pages=20),cfg,cp,providers[r],archive,at)
            except (ValueError,KeyError,TypeError,OSError,TimeoutError):pass
    if release_boundary is not None:
        def plan(cstate,doc):
            b,bp=release_boundary;checked(b,bp)
            require(set(scans)==set(SOURCES),'release scan incomplete')
            archives={}
            for s in b['scopes']:
                r=s['repository'];boot,_,denied=bootstraps[r];o,op=(oracles or {}).get(r,(None,None))
                archives[r]=archive_for_projection(archive,scans[r],s,bp,boot,denied,source_configs[r][0]['start'],at,oracle=o,oracle_pin=op)
            wrapped={r:ArchivedProofs(v,archive) for r,v in providers.items()}
            previous={k:ArchivedProofs(v,archive) for k,v in (original_providers or {}).items()}
            return releases(release_transport,cstate,ext,b,bp,enrollments,wrapped,bootstraps,archives,at,original_providers=previous)
        plans['RELEASES']=plan
    wrapped=Store(storage,tip,old,archive)
    head,outcomes=actual_cycle(wrapped,seed,authority,authority_pin,transport,notice,catalog,at,plans,
                candidate=candidate,candidate_pin=candidate_pin,boundaries=boundaries,standing=standing,signatures=signatures,workflow=workflow)
    return head,outcomes,scans
