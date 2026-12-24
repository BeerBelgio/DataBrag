"""COMMITS activation candidate: bounded dynamic discovery, existing verifiers.
No writer, authority issuance, or changes to accepted I4/X1/X2 paths.
"""
import base64, hashlib, json, re
from contextlib import contextmanager
from pathlib import Path
from adapters import Adapter, Response
from transport import Rest
from mc01_candidate import DES, OWNER, SCOPES, checked, digest, enrolled, group, native_id, oid, pin, require, replay_origin
from mc01_adapters import LOCATORS, acquire_graph, acquire_des_pr, acquire_personal, commit_coverage
from mc01_crossrepo import CrossRepoProofs, acquire_crossrepo_pr, PROBE, POLICY, REUSABLE
from mc01_probe import CALLER
from mc01_prospective import require_marker_descendants
from recovery_workflow import GitHubProofs, registry, preserved_receipt, unique
import recovery_workflow as legacy

CENTRAL='BeerBelgio/Digital-EcoSystem'
REGISTRY='SYSTEM/RECOVERY-SOURCES.json'
LEGACY=(legacy.POLICY,legacy.PROBE,legacy.PROBE_SCRIPT,legacy.VERIFIER,legacy.DOCUMENT_CI)
# Bound one complete native acquisition. S3 demonstrated exhaustion at GET
# 320 while qualifying four new source PRs, with healthy remote quota. Keep
# the per-cycle ceiling finite; Rest still enforces the real quota floor,
# endpoint allowlist, response bounds and fail-closed exhaustion.
CAP=1024
LOG_CAP=8
GRAPH_CAP=300
def marker_path(r):
    return 'SYSTEM/ATTRIBUTION/MC01/commits-frontier.json' if r==DES else '.des/attribution/commits-frontier.json'

def x2_trust():
    # Accepted producer pins, NOT an enrolment or a grant.
    c=json.loads(Path(__file__).with_name('MC01-X2-source-pins.json').read_text())
    rows={}
    for r,s in c['sources'].items():
        original=json.loads(c['receipts'][r])
        t=dict(workflow_id=s['workflow'],policy=original['policy_sha256'],verifier=original['verifier_sha256'])
        if r!=DES:t.update(caller=original['caller_sha256'],reusable=original['reusable_sha256'])
        rows[r]=t
    return dict(schema='mc01-commits-producer-pins/1',central_ref=c['central'],sources=rows)

def production_trust():
    from des_producer_transition import transition, extend_trust
    return extend_trust(x2_trust(), transition())

class DynamicRest(Rest):
    def __init__(self,trust,trust_pin,**kw):
        t=checked(trust,trust_pin)
        new=t['schema']=='mc01-commits-producer-pins/2'
        require(t['schema'] in ('mc01-commits-producer-pins/1','mc01-commits-producer-pins/2')
                and set(t)==({'schema','central_ref','sources','des_ref','des_transition'} if new else {'schema','central_ref','sources'})
                and set(t['sources'])==set(LOCATORS) and oid(t['central_ref'])
                and (not new or oid(t['des_ref']) and digest(t['des_transition'])),'trust scope')
        for r,v in t['sources'].items():
            require(set(v)==(({'workflow_id','policy','verifier','caller','probe','document_ci'} if new else {'workflow_id','policy','verifier'}) if r==DES else {'workflow_id','policy','verifier','caller','reusable'})
                    and type(v['workflow_id']) is int and v['workflow_id']>0 and all(digest(x) for k,x in v.items() if k!='workflow_id'),'producer pin shape')
        require(0<kw.get('budget',CAP)<=CAP,'COMMITS request budget')
        kw.setdefault('budget',CAP);kw.setdefault('max_bytes',8*1024*1024);kw.setdefault('min_remaining',100)
        self.trust=t;self.trust_pin=trust_pin;self.active=None
        super().__init__(list(LOCATORS.values()),**kw)

    @contextmanager
    def binding(self,r,number,base,head,merge):
        require(self.active is None and r in LOCATORS and type(number) is int and number>0
                and all(oid(x) for x in (base,head,merge)) and len({base,head,merge})==3,'PR binding')
        self.active=(r,number,base,head,merge)
        try:yield
        finally:self.active=None

    def _allowed(self,path,q):
        require(isinstance(path,str) and isinstance(q,dict) and not any(x in path for x in ('?','#','\\','%','\r','\n'))
                and all(x not in ('.','..') for x in path.split('/')),'unsafe path')
        matches=[(r,b) for r,name in LOCATORS.items() if path==(b:='/repos/'+name) or path.startswith(b+'/')]
        require(len(matches)==1,'source allowlist');r,b=matches[0];s=path[len(b):]
        active=self.active if self.active and self.active[0]==r else None
        if s.startswith('/contents/'):
            name=s[len('/contents/'):]
            require(set(q)=={'ref'} and oid(q['ref']),'exact content ref')
            central_ok=r==DES and ((q['ref']==self.trust['central_ref'] and name in (PROBE,POLICY,REUSABLE,REGISTRY,*LEGACY))
                                  or (q['ref']==self.trust.get('des_ref') and name in LEGACY))
            dynamic_ok=False
            if active:
                _,n,base,head,merge=active
                if r==DES:dynamic_ok=(name in LEGACY and q['ref'] in (base,head)) or (name==f'SYSTEM/ATTRIBUTION/mandates/pr-{n}.json' and q['ref']==head)
                else:dynamic_ok=(name==CALLER and q['ref'] in (base,head)) or (name==f'.des/attribution/mandates/pr-{n}.json' and q['ref']==head)
                dynamic_ok=dynamic_ok or (name==marker_path(r) and q['ref']==head)
            require(central_ok or dynamic_ok,'unbound contents');return
        if re.fullmatch(r'/git/(commits|trees)/[a-f0-9]{40}',s):
            require(active is not None and not q,'immutable PR tree only');return
        if re.fullmatch(r'/commits/[a-f0-9]{40}/pulls',s):
            require(set(q)<= {'page','per_page'} and all(type(v) is int and 1<=v<=(100 if k=='per_page' else 4) for k,v in q.items()),'association pagination');return
        if s.startswith('/actions/'):
            require(active is not None,'actions outside exact PR binding')
            _,n,base,head,merge=active
            if s==f"/actions/workflows/{self.trust['sources'][r]['workflow_id']}/runs":
                require(q.get('head_sha') in (base,head) and (q.get('event')=='pull_request_target' if r!=DES else 'event' not in q),'workflow/head binding')
                q=dict(q);q.pop('event',None)
            elif s=='/actions/runs':
                require(r==DES and q.get('head_sha')==head and 'event' not in q,'DES CI head binding')
            else:require(re.fullmatch(r'/actions/runs/[1-9][0-9]*/attempts/1/jobs',s) is not None,'original attempt only')
            return super()._allowed(path,q)
        if re.fullmatch(r'/pulls/[1-9][0-9]*/commits',s):
            require(active is not None and s==f'/pulls/{active[1]}/commits','PR commit inventory binding')
        else:
            require(s in ('','/git/ref/heads/main') or re.fullmatch(r'/commits/[a-f0-9]{40}|/compare/[a-f0-9]{40}\.\.\.[a-f0-9]{40}|/pulls/[1-9][0-9]*',s),'COMMITS endpoint')
        return super()._allowed(path,q)

    def bytes_at(self,repo,ref,path):
        d=self.get('/repos/'+repo+'/contents/'+path,{'ref':ref}).body
        require(d['type']=='file' and d['path']==path and d['encoding']=='base64','blob shape')
        raw=base64.b64decode(''.join(d['content'].split()),validate=True)
        require(0<len(raw)<=1024*1024 and len(raw)==d['size'] and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==d['sha'],'blob identity')
        return raw

class BoundAdapter(Adapter):
    def __init__(self,t,r):
        super().__init__(t,r,LOCATORS[r],max_pages=4)
    def lookup(self,g,merge):
        require(merge in g.first and len(g.rows[merge])==2,'not a first-parent merge')
        base,head=g.rows[merge]
        path=self.base+'/commits/'+merge+'/pulls'
        rows=self.stable(lambda:super(BoundAdapter,self).pages(path,key='id')[0])
        matches=[p for p in rows if p.get('merge_commit_sha')==merge and p.get('merged_at') and p.get('base',{}).get('ref')=='main']
        require(len(matches)==1,'unique native PR association')
        row=matches[0];n=row['number'];require(type(n) is int and n>0,'PR number')
        p=self.get(self.base+'/pulls/'+str(n)).body
        require(p['id']==row['id'] and p['number']==n and p['merge_commit_sha']==merge and p['head']['sha']==head
                and str(p['base']['repo']['id'])==str(p['head']['repo']['id'])==self.repo and p['base']['ref']=='main'
                and p['merged'] is True and p['draft'] is False and p['state']=='closed','independent exact PR binding')
        return p
    def runs_for(self,path,event=None):
        active=self.transport.active
        require(active and active[0]==self.repo,'missing PR binding')
        _,_,base,head,_=active
        allrows={}
        for ref in (head,base):
            q=dict(head_sha=ref)
            if event:q['event']=event
            rows,_=super().pages(path,envelope='workflow_runs',key='id',**q)
            for x in rows:
                require(x['head_sha']==ref and x['id'] not in allrows,'run filter/identity drift')
                allrows[x['id']]=x
        return [allrows[k] for k in sorted(allrows)]
    def pages(self,path,*,envelope=None,key='id',stop=None,**params):
        if params=={'event':'pull_request_target'} and envelope=='workflow_runs':
            require(stop is None and key=='id','bounded run inventory')
            rows=self.runs_for(path,'pull_request_target')
            return rows,dict(total_count=len(rows))
        return super().pages(path,envelope=envelope,key=key,stop=stop,**params)
    def get(self,path,**params):
        a=self.transport.active
        # The existing DES AG03 verifier requests a first page. Supply a
        # complete bounded inventory of the two exact native heads instead.
        if a and a[0]==self.repo==DES and params=={'per_page':30,'page':1} and path==self.base+f"/actions/workflows/{self.transport.trust['sources'][DES]['workflow_id']}/runs":
            rows=self.stable(lambda:self.runs_for(path))
            return Response(200,dict(total_count=len(rows),workflow_runs=rows))
        if a and a[0]==self.repo==DES and path==self.base+'/actions/runs' and params=={'head_sha':a[3],'per_page':30,'page':1}:
            rows=self.stable(lambda:super(BoundAdapter,self).pages(path,envelope='workflow_runs',key='id',head_sha=a[3])[0])
            require(all(x['head_sha']==a[3] for x in rows),'DES CI filter drift')
            return Response(200,dict(total_count=len(rows),workflow_runs=rows))
        return super().get(path,**params)

class Receipts:
    """Capture only the original minimized native receipt line, never raw logs."""
    def __init__(self,reader=preserved_receipt):
        self.reader=reader;self.rows={};self.calls=0
    def remember(self,r,job,label,raw):
        require(r in LOCATORS and type(job) is int and job>0 and type(raw) is str and 0<len(raw)<=4096,'receipt custody shape')
        d=json.loads(raw,object_pairs_hook=unique)
        expected='AG03_PREMERGE_RECEIPT' if r==DES else 'MC01_CROSS_REPO_RECEIPT'
        require(label==expected and d['repository_id']==int(r) and d['actor_id']==OWNER and d['run_attempt']==1
                and d['status']=='PASS' and d['credit_authorized'] is False and type(d['run_id']) is int and d['run_id']>0,'native receipt binding')
        key=hashlib.sha256(raw.encode('ascii')).hexdigest()
        row=dict(repository=r,job=job,label=label,raw=raw)
        require(key not in self.rows or self.rows[key]==row,'receipt custody conflict')
        self.rows[key]=row;return key
    def read(self,a,job,label='AG03_PREMERGE_RECEIPT'):
        require(self.calls<LOG_CAP,'original log budget');self.calls+=1
        raw=self.reader(a,job,label)
        if raw is not None:self.remember(a.repo,job,label,raw)
        return raw

def receipt_matches(origin,records):
    p=origin['proof'];key=p['receipt'];record=records.get(key)
    require(isinstance(record,dict) and set(record)=={'repository','job','label','raw'} and record['repository']==p['repository'],'missing retained original receipt')
    r=record['repository'];probe=Receipts()
    require(probe.remember(r,record['job'],record['label'],record['raw'])==key,'receipt hash')
    d=json.loads(record['raw'],object_pairs_hook=unique)
    require(d['head']==p['head'] and d['base']==p['base'] and d['policy_sha256']==p['policy']
            and d['verifier_sha256']==p['verifier'] and d['manifest_sha256']==p['manifest']
            and (r==DES or str(d['pr_id'])==p['pr']),'original receipt/origin mismatch')
    return key

def providers(rest,enrollments,capture):
    t=rest.trust;ref=t['central_ref']
    def read(ref,path):return rest.bytes_at(CENTRAL,ref,path)
    sources,activation,probe=registry(read(ref,REGISTRY))
    require(probe==t['sources'][DES]['workflow_id'] and set(sources)==set(LOCATORS),'registry pin')
    result={}
    for r,(e,ep) in enrollments.items():
        v=t['sources'][r]
        require(e['policy']==v['policy'] and e['verifier']==v['verifier'],'enrolled producer bytes')
        if r==DES:
            if t['schema']=='mc01-commits-producer-pins/2':
                from des_producer_transition import PATHS
                for name,path in PATHS.items():
                    require(hashlib.sha256(read(t['des_ref'],path)).hexdigest()==v[name],'DES producer trust bytes')
                result[r]=GitHubProofs(sources,activation,probe,read,pin=ref,read_receipt=capture.read,
                                       merge_pin=t['des_ref'])
            else:result[r]=GitHubProofs(sources,activation,probe,read,pin=ref,read_receipt=capture.read)
        else:
            x=dict(repository=r,authority=e['authority'],boundary=e['boundary'],central_ref=ref,**v)
            result[r]=CrossRepoProofs(x,pin(x),read,capture.read)
    return result

def plan(rest,core,ext,boundary,bp,enrollments,provers,capture,retained,at,*,personal=None):
    """Complete graph; bounded new PR acquisition; archived prior origins replay.
    Never substitute a receipt from a notice or grant automatic credit to
    a direct commit, transferred branch, missing association or old object.
    """
    b=checked(boundary,bp);require(b['metric']=='COMMITS','metric')
    scopes={(x['repository'],x['kind']):x for x in b['scopes']}
    require(set(scopes)==SCOPES['COMMITS'] and len(scopes)==len(b['scopes']),'scope inventory')
    old=ext['origins']['COMMITS'];by_merge={};by_personal={};origins={};coverage={}
    for key,o in old.items():
        checked(o,key);p=o['proof'];r=p['repository']
        table,identity=(by_merge,p['merge']) if o['kind']=='pr' else (by_personal,p['sha'])
        require((r,identity) not in table,'original alias');table[r,identity]=(key,o)
    for (r,kind),s in sorted(scopes.items()):
        e,ep=enrollments[r];enrolled(e,ep,r,'commit',at);require(e['boundary']==bp,'boundary enrolment')
        a=BoundAdapter(rest,r);g=acquire_graph(a,s['start'],expected_tip=core['scopes'][r]['commit']['head'])
        require(len(g.rows)<=GRAPH_CAP,'prospective graph cap')
        require_marker_descendants(g);q={}
        for merge in sorted(sha for sha in g.first if len(g.rows[sha])==2):
            prior=by_merge.get((r,merge))
            if prior:
                key,o=prior;receipt_matches(o,retained)
                observed=dict(o['proof'],graph=pin(g.doc))
                found=replay_origin('pr',o,key,e,ep,at,observed_proof=observed,observed_pin=pin(observed),accepted=core['credits']['COMMITS'],graph=g)
            else:
                p=a.lookup(g,merge);base,head=g.rows[merge]
                with rest.binding(r,p['number'],base,head,merge):
                    route=acquire_des_pr if r==DES else acquire_crossrepo_pr
                    found,o=route(a,g,p['number'],provers[r],e,ep,at)
                receipt_matches(o,capture.rows);key=pin(o)
            require(not set(q)&set(found),'overlapping PR inventory');q.update(found);origins[key]=o
        for sha in sorted(set(g.rows)-set(q)):
            require(sha in g.first and len(g.rows[sha])==1,'unresolved commit')
            prior=by_personal.get((r,sha))
            if prior:
                key,o=prior;p=o['proof']
                found=replay_origin('personal',o,key,e,ep,at,observed_proof=p,observed_pin=pin(p),accepted=core['credits']['COMMITS'],graph=g)
            else:
                item=(personal or {}).get(r);require(item is not None,'personal standing unavailable')
                standing,sp,lookup=item;found,o=acquire_personal(a,g,sha,e,ep,standing,sp,lookup,at);key=pin(o)
            q[sha]=found;origins[key]=o
        require(a.head()==g.tip,'source moved');coverage[(r,kind)]=commit_coverage(g,s,bp,q,{},at)
    require(all(origins.get(k)==v for k,v in old.items()),'original origin lost')
    return dict(boundary=b,boundary_pin=bp,coverage=coverage,coverage_pins={k:pin(v) for k,v in coverage.items()},origins=origins,enrollment_pins={r:ep for r,(_,ep) in enrollments.items()})
