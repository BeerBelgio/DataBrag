"""Integrated Recovery preparation. One actual prepare and one local CAS.
Reuse accepted I4 and RB readers/validators; never invoke release publisher.
No live endpoint, no remote writer, no implicit authority.
"""
from copy import deepcopy
from mc01_candidate import BASE,pin,require,utc
from mc01_recovery import RecoveryCodec,STATE,SNAPSHOT
from mc01_i4_state import actual_cycle,read_i4
from mc01_commits_activation import KEY as CK,read_activation,local
from mc01_commits_dynamic import receipt_matches
from mc01_rb_state import read_rb,pack,R_KEY,KEY as RK
from mc01_rb_intents import preserve as preserve_rb
from mc01_release_custody import preserve as preserve_r
from mc02_recovery import KEY,LANES,read as read_mc02,project,credits
from recovery_intake import publish_successor
from des_snapshot import metric
def split(files):
    c=RecoveryCodec();payload=c.unseal(files[STATE]);release={k:payload.pop(k) for k in (R_KEY,RK) if k in payload}
    middle={STATE:c.seal(payload),SNAPSHOT:files[SNAPSHOT]}
    core,doc,legacy,p,custody,mc02,inner=read_mc02(middle)
    plain=c.unseal(inner[STATE]);plain.pop(CK,None)
    rb_input={STATE:c.seal(dict(plain,**release)),SNAPSHOT:files[SNAPSHOT]}
    i,r,j=read_rb(rb_input);require('pilot_seal' not in j,'sandbox NO_CREDIT journal barred')
    return core,doc,legacy,p,custody,mc02,i,r,j
class Stage:
    """I4's normal transaction is evaluated in memory; no intermediate commit.
    Exact private path only, final save uses the existing real GitFiles CAS."""
    def __init__(self,storage,tip,files):
        self.address=storage.address;self.ref='refs/heads/mc01-isolated';self.tip=tip;self.files=files;self.saved=False
    def current(self):return self.tip,self.files
    def save(self,tip,files):
        require(not self.saved and tip==self.tip,'multiple staging writes');self.saved=True;self.files=files;return self.tip
    def read(self,tip):require(tip==self.tip,'staging read');return self.files
    def head(self):return self.tip
def cycle(storage,seed,authority,ap,transport,catalog,at,mc01_plans,mc02_plans,*,candidate,candidate_pin,boundaries,standing,signatures,workflow,receipt_capture=None,release_update=None,index_context=None):
    local(storage,'refs/heads/mc02-integrated');tip,old=storage.current();require(tip is not None,'initial checkpoint required')
    c=RecoveryCodec();prior,old_doc,_,_,custody,ext,i,r,j=split(old)
    if release_update is not None:
        new_r,new_j=release_update
        r=preserve_r(r,new_r);j=preserve_rb(j,new_j)
        require('pilot_seal' not in j,'pilot journal')
    # RELEASES plan is supplied by the existing controlled acquisition route.
    # No intent creation, attempt, publisher or network mutation here.
    st=Stage(storage,tip,i)
    _,outcomes=actual_cycle(st,seed,authority,ap,transport,None,catalog,at,mc01_plans,candidate=candidate,candidate_pin=candidate_pin,boundaries=boundaries,standing=standing,signatures=signatures,workflow=workflow)
    require(st.saved,'missing prepare')
    core,orig,_,doc,_,_=read_i4(st.files,c)
    records=dict(custody['receipts'])
    for o in orig['origins']['COMMITS'].values():
        if o['kind']!='pr':continue
        k=o['proof']['receipt']
        if k not in records:require(receipt_capture is not None and k in receipt_capture.rows,'missing original receipt');records[k]=receipt_capture.rows[k]
        receipt_matches(o,records)
    # Validate RELEASES against the same staged checkpoint before applying MC02.
    rb=pack(st.files,r,j);read_rb(rb)
    payload=c.unseal(rb[STATE]);new=deepcopy(doc);ext=deepcopy(ext)
    heads={k:v['commit']['head'] for k,v in core['scopes'].items()}
    require(set(mc02_plans)<=set(LANES),'MC02 lane names')
    for n in LANES:
        require(doc['metrics'][n]==old_doc['metrics'][n] and core['credits'][n]==prior['credits'][n],'unrelated legacy change')
        if n not in mc02_plans:continue
        try:
            p=mc02_plans[n](deepcopy(core),deepcopy(doc)) if callable(mc02_plans[n]) else mc02_plans[n]
            lane=project(n,ext['lanes'][n],p,at,heads,index_context=index_context,catalog=catalog[0]);cr=credits(lane,n)
            m=metric(BASE[n]+len(cr),'BASELINE_DELTA',doc['metrics'][n]['basis'],[lane['boundary'],sorted(cr)],baseline=doc['metrics'][n]['baseline'],delta=len(cr))
            require(m==old_doc['metrics'][n] or utc(at)>utc(old_doc['cutoff']),'stale snapshot')
            core['credits'][n]=cr;new['metrics'][n]=m;ext['lanes'][n]=lane;outcomes[n]='QUALIFIED_ISOLATED'
        except (ValueError,TypeError,KeyError,RecursionError):outcomes[n]='HOLD'
    if new!=doc and utc(at)>utc(doc['cutoff']):
        for source in new['sources']:
            cells=core['scopes'][source['source_id']]
            require(all(utc(cell['at'])<=utc(at) and cell['head']==cells['commit']['head'] for cell in cells.values()),'mixed source anchors')
            source['cutoff']=at
            if source['kind']=='commit':source['anchor']=cells['commit']['head']
        for cells in core['scopes'].values():
            for cell in cells.values():cell['at']=at
        new['cutoff']=at
    raw=rb[SNAPSHOT] if new==doc else c.encode(new);core['snapshot']=c.sha(raw)
    payload.update(core);payload[CK]=dict(schema=custody['schema'],receipts=records);payload[KEY]=ext
    result={STATE:c.seal(payload),SNAPSHOT:raw};verified=split(result)
    require(all(verified[0].get(k)==prior.get(k) for k in ('authority','standing','cutover','merge_boundary')),'legacy authority drift')
    require(all(all(verified[0]['credits'][n].get(k)==v for k,v in vals.items()) for n,vals in prior['credits'].items()),'credit lost')
    head=storage.save(tip,result);require(storage.head()==head and storage.read(head)==result,'single CAS readback');return head,outcomes
def publish(storage,output,head):
    local(storage,'refs/heads/mc02-integrated');local(output,'refs/heads/snapshot-output')
    require(storage.head()==head,'storage moved');before=storage.read(head);split(before);c=RecoveryCodec();state=c.unseal(before[STATE])
    after=publish_successor(storage,output,head,before[SNAPSHOT],state)
    files=storage.read(after);split(files);now=c.unseal(files[STATE])
    require(files[SNAPSHOT]==before[SNAPSHOT] and now==dict(state,public_head=now['public_head'],public_pin=c.sha(files[SNAPSHOT])) and output.head()==now['public_head'] and output.read(now['public_head'])[SNAPSHOT]==files[SNAPSHOT],'full integrated readback')
    return after
