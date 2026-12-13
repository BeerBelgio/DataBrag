"""Local-only COMMITS activation preparation. No remote writer or issuer.
Existing I4 transaction and Recovery publication handshake are reused.
"""
from pathlib import Path
from copy import deepcopy
from mc01_candidate import DES, OWNER, SCOPES, checked, digest, group, oid, pin, require, utc, encode
from mc01_adapters import LOCATORS, acquire_graph, acquire_des_pr, reaches
from mc01_crossrepo import ReadAPI, acquire_crossrepo_pr
from mc01_i4_state import read_i4, actual_cycle
from mc01_prospective import transition_from_checkpoint
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
from mc01_commits_dynamic import BoundAdapter, Receipts, providers, plan, receipt_matches, marker_path
from recovery_intake import publish_successor
from recovery_git import GitFiles

KEY='mc01_commits_custody'
SCHEMA='mc01-commits-native-custody/1'
LEGACY_KEYS=('authority','standing','cutover','merge_boundary')

def seal_checked(seal,sp):
    s=checked(seal,sp)
    require(s['schema']=='mc01-commits-seal-candidate/1' and s['status']=='SEALED_INPUTS_DES_REVIEW_REQUIRED'
            and s['scope']=='NO_CREDIT_PRIVATE_COORDINATION' and s['historical_baseline']==1370 and s['historical_review']==40
            and s['new_credits']==0 and digest(s['archive_sha256']) and digest(s['marker_challenge'])
            and set(s['sources'])==set(LOCATORS),'private seal shape')
    counts={'represented':0,'review':0}
    for r,x in s['sources'].items():
        require(oid(x['observed_head']),'preseal source anchor')
        sets=[set(x[k]) for k in ('represented','review','transition')]
        require(all(len(v)==len(x[k]) and all(digest(z) for z in v) for v,k in zip(sets,('represented','review','transition')))
                and not (sets[0]&sets[1] or sets[0]&sets[2] or sets[1]&sets[2]),'sealed identity partition')
        for k in counts:counts[k]+=len(x[k])
    require(counts['represented']+s['frozen_historical_source_counts']['represented']==1370
            and counts['review']+s['frozen_historical_source_counts']['review']==40,'historical baseline binding')
    return s

def scope_approval(seal,sp,approval,ap,trust_pin,at):
    s=seal_checked(seal,sp);a=checked(approval,ap)
    require(a['schema']=='mc01-commits-scope-approval/1' and a['scope']=='ISOLATED_ONLY'
            and a['owner']==OWNER and a['seal_sha256']==sp and a['archive_sha256']==s['archive_sha256']
            and a['trust_sha256']==trust_pin and a['opaque_archive_bound'] is True
            and utc(s['created_at_local_utc'])<=utc(a['approved_at'])<=utc(at)<utc(a['expires']),'independent DES scope approval required')
    return a

def marker_document(r,seal,sp):
    s=seal_checked(seal,sp);require(r in LOCATORS,'marker source')
    return dict(schema='mc01-commits-frontier-marker/1',repository=r,scope='TRANSITION_ONLY_NO_CREDIT',
                seal_sha256=sp,challenge=s['marker_challenge'])

def verify_marker(rest,r,merge,seal,sp,approval,ap,at,capture):
    """Actual native verification only after independently approved seal.
    The input approval pin is an external trust input, not a locally issued grant.
    Marker bytes bind the fresh post-seal challenge. Existing producer proof
    authenticates owner integration; the marker is never a credit.
    """
    a=scope_approval(seal,sp,approval,ap,rest.trust_pin,at);ad=BoundAdapter(rest,r)
    require(ad.head()==merge and oid(merge),'marker must be exact current main')
    m=ad.get(ad.base+'/commits/'+merge).body;parents=[x['sha'] for x in m['parents']]
    require(m['sha']==merge and len(parents)==2,'marker wrapper')
    base,head=parents
    require(reaches(ad,seal['sources'][r]['observed_head'],base),'preseal source lineage')
    g=acquire_graph(ad,base,expected_tip=merge);require(g.rows[merge]==parents,'marker graph')
    p=ad.lookup(g,merge);v=rest.trust['sources'][r]
    e=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=v['policy'],verifier=v['verifier'],
           authority=ap,boundary=pin(['MARKER_ONLY_NO_CREDIT',sp,r,merge]),start=a['approved_at'],expires=a['expires'])
    pp=providers(rest,{r:(e,pin(e))},capture)[r]
    with rest.binding(r,p['number'],base,head,merge):
        api=ReadAPI(ad);path=marker_path(r);directory,name=path.rsplit('/',1)
        old=api.tree_entries(base,directory);new=api.tree_entries(head,directory)
        require(name not in old and name in new and new[name]['type']=='blob' and new[name]['mode']=='100644','fresh immutable marker')
        raw=rest.bytes_at(LOCATORS[r],head,path)
        import hashlib
        require(raw==encode(marker_document(r,seal,sp)) and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==new[name]['sha'],'marker seal bytes')
        h=ad.get(ad.base+'/commits/'+head).body
        require(m['commit']['tree']['sha']==h['commit']['tree']['sha'],'marker merge tree')
        route=acquire_des_pr if r==DES else acquire_crossrepo_pr
        _,origin=route(ad,g,p['number'],pp,e,pin(e),at)
    proof=origin['proof'];require(utc(a['approved_at'])<utc(proof['receipt_at'])<utc(proof['merged_at'])<=utc(at),'postseal marker receipt chronology')
    key=receipt_matches(origin,capture.rows)
    require(ad.head()==merge,'marker moved')
    return dict(repository=r,merge=merge,base=base,head=head,marker_blob=new[name]['sha'],marker_sha256=hashlib.sha256(raw).hexdigest(),
                approval=ap,seal=sp,graph_sha256=pin(g.doc),transition=sorted(group(r,'commit',sha) for sha in g.rows),
                origin=origin,receipt=capture.rows[key])

def prepare_boundary(rest,core,seal,sp,approval,ap,markers,at):
    """Read-only: actual four markers + already reconciled isolated checkpoint.
    No marker creation, no live authority or productive enrolment.
    """
    scope_approval(seal,sp,approval,ap,rest.trust_pin,at)
    require(set(markers)==set(LOCATORS) and not core['credits']['COMMITS'],'initial prospective domain only')
    capture=Receipts();proofs={};scopes=[];observed=transition_from_checkpoint(core)
    for r in sorted(LOCATORS):
        require(core['scopes'][r]['commit']['head']==markers[r],'reconcile local checkpoint to marker first')
        m=verify_marker(rest,r,markers[r],seal,sp,approval,ap,at,capture);proofs[r]=m
        s=seal['sources'][r];old=set(s['represented']);review=set(s['review'])
        bridge=(set(s['transition'])|set(m['transition'])|{x['group'] for x in observed.values() if x['repository']==r and x['kind']=='commit'})-old-review
        scopes.append(dict(repository=r,kind='commit',start=m['merge'],represented=sorted(old),review=sorted(review),transition=sorted(bridge),
                           proof=pin(['MC01_POSTSEAL_FRONTIER/1',sp,ap,pin(m)])))
    b=dict(schema='mc01-boundary-candidate/1',metric='COMMITS',scopes=scopes)
    return b,pin(b),proofs

def isolated_grant(core,b,bp,trust,tp,approval,ap,at):
    """Build isolated grant from independently pinned explicit candidate approval.
    This does not mutate Standing 03, issue production authority or enroll.
    """
    checked(b,bp);checked(trust,tp);a=checked(approval,ap)
    require(a['schema']=='mc01-commits-isolated-grant-approval/1' and a['scope']=='ISOLATED_ONLY' and a['owner']==OWNER
            and a['boundary']==bp and a['trust']==tp and digest(a['authority_root']) and utc(a['start'])<=utc(at)<utc(a['expires'])
            and a['legacy']=={k:core.get(k) for k in LEGACY_KEYS},'independent candidate grant required')
    e={}
    for r,t in trust['sources'].items():
        v=dict(schema='MC01-ATTRIBUTION-CANDIDATE/1',repository=r,operations=['commit'],policy=t['policy'],verifier=t['verifier'],
               authority=a['authority_root'],boundary=bp,start=a['start'],expires=a['expires'])
        e[r]=(v,pin(v))
    g=dict(schema='mc01-prospective-authority-candidate/1',scope='ISOLATED_ONLY',start=a['start'],expires=a['expires'],legacy=a['legacy'],
           boundaries={'COMMITS':bp},authority_root=a['authority_root'],enrollments={'COMMITS':{r:p for r,(_,p) in e.items()}})
    return g,pin(g),e

def read_activation(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);custody=payload.pop(KEY,dict(schema=SCHEMA,receipts={}))
    require(set(custody)=={'schema','receipts'} and custody['schema']==SCHEMA,'receipt custody schema')
    inner={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,ext,legacy,doc,p,_=read_i4(inner,c)
    used={receipt_matches(o,custody['receipts']) for o in ext['origins']['COMMITS'].values() if o['kind']=='pr'}
    require(used==set(custody['receipts']),'unbound retained receipt')
    return core,ext,legacy,doc,p,inner,custody

def local(storage,ref):
    require(type(storage) is GitFiles and storage.ref==ref and Path(storage.address).is_absolute()
            and Path(storage.address).is_dir() and not Path(storage.address).is_symlink(),'local filesystem GitFiles only')

class CustodyStore:
    """Preserve native originals in the existing checkpoint's outer extension."""
    def __init__(self,base,capture):
        local(base,'refs/heads/mc01-isolated');self.base=base;self.capture=capture;self.ref=base.ref;self.address=base.address
    def current(self):
        tip,files=self.base.current();return tip,read_activation(files)[5]
    def read(self,head):return read_activation(self.base.read(head))[5]
    def head(self):return self.base.head()
    def save(self,tip,inner):
        expected,old=self.base.current();require(expected==tip,'local checkpoint moved')
        _,_,_,_,_,_,prior=read_activation(old)
        c=RecoveryCodec();core,ext,_,_,_,_=read_i4(inner,c)
        records=dict(prior['receipts'])
        for o in ext['origins']['COMMITS'].values():
            if o['kind']!='pr':continue
            key=o['proof']['receipt']
            if key not in records:records[key]=self.capture.rows[key]
            receipt_matches(o,records)
        require(all(records.get(k)==v for k,v in prior['receipts'].items()),'native original lost')
        payload=c.unseal(inner[STATE]);full={STATE:c.seal(dict(payload,**{KEY:dict(schema=SCHEMA,receipts=records)})),SNAPSHOT:inner[SNAPSHOT]}
        read_activation(full);head=self.base.save(tip,full)
        require(self.base.read(head)==full and self.base.head()==head,'custody CAS readback');return head

def shadow(storage,seed,authority,authority_pin,legacy_transport,catalog,at,*,standing,signatures,workflow,
           rest=None,boundary=None,candidate=None,candidate_pin=None,enrollments=None,personal=None,enabled=False):
    """Existing Recovery actual prepare, all four sources, separate lane budget.
    Only local storage is accepted. Disabled path is a forward reader/fallback,
    never a downgrade to the old reader. It retains all originals and credits.
    """
    local(storage,'refs/heads/mc01-isolated');_,files=storage.current()
    _,ext,_,_,p,_,custody=read_activation(files);capture=Receipts();wrapped=CustodyStore(storage,capture)
    plans={};boundaries={}
    if enabled:
        require(rest is not None and rest is not legacy_transport and boundary is not None and enrollments is not None,'separate COMMITS acquisition')
        b,bp=boundary
        def qualified(core,doc):
            q=providers(rest,enrollments,capture)
            return plan(rest,core,ext,b,bp,enrollments,q,capture,custody['receipts'],at,personal=personal)
        plans['COMMITS']=qualified
        if p['lanes']['COMMITS']['sealed'] is None:boundaries['COMMITS']=boundary
    return actual_cycle(wrapped,seed,authority,authority_pin,legacy_transport,None,catalog,at,plans,
                        candidate=candidate,candidate_pin=candidate_pin,boundaries=boundaries,standing=standing,signatures=signatures,workflow=workflow)

def publish_versioned(storage,output,storage_head):
    """Local-only reuse of existing Recovery CAS publication and readback.
    Pass the full sealed payload rather than its stripped legacy view.
    """
    local(storage,'refs/heads/mc01-isolated');local(output,'refs/heads/snapshot-output')
    require(storage.head()==storage_head,'publication source moved')
    before=storage.read(storage_head);read_activation(before)
    c=RecoveryCodec();state=c.unseal(before[STATE])
    head=publish_successor(storage,output,storage_head,before[SNAPSHOT],state)
    after=storage.read(head);read_activation(after);now=c.unseal(after[STATE])
    require(after[SNAPSHOT]==before[SNAPSHOT] and now==dict(state,public_head=now['public_head'],public_pin=c.sha(after[SNAPSHOT]))
            and output.head()==now['public_head'] and output.read(now['public_head'])[SNAPSHOT]==after[SNAPSHOT],'full checkpoint publication preservation')
    return head
