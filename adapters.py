"""Read-only REST-shaped adapters; transport injected explicitly."""
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, parse_qs
import re
from memory import require, instant, validate_resource, canonical, digest, Blocked

@dataclass
class Response:
    status: int
    body: object
    link: str = ""  # raw Link header, synthetic transport

def next_page(link,path,params,repo):
    """Validate the documented next relation; never follow a supplied URL blindly."""
    require(isinstance(link,str),"invalid Link header")
    if not link:return False
    links=[]
    for part in link.split(","):
        m=re.fullmatch(r'\s*<([^>]+)>\s*;\s*rel="([a-z]+)"\s*',part)
        require(m is not None,"unsupported Link format")
        if m[2]=="next":links.append(m[1])
    require(len(links)<=1,"duplicate next relation")
    if not links:return False
    u=urlsplit(links[0]);suffix="/".join(path.split("/")[4:]);alias="/repositories/"+repo+("/"+suffix if suffix else "")
    require(u.scheme=="https" and u.netloc=="api.github.com" and not u.fragment and u.path in (path,alias),"unsafe Link target")
    q=parse_qs(u.query,keep_blank_values=True,strict_parsing=True);expected={k:[str(v)] for k,v in params.items()};expected["page"]=[str(int(params["page"])+1)]
    require(q==expected,"Link query drift")
    return True

class Adapter:
    def __init__(self, transport, repo_id, full_name, page_size=100, max_pages=30):
        require(str(repo_id).isdecimal() and int(repo_id)>0,'repo ID')
        require(len(full_name.split('/'))==2 and all(full_name.split('/')),'repo path')
        require(1<=page_size<=100 and max_pages>=1,'page bounds')
        self.transport=transport; self.repo=str(repo_id); self.name=full_name
        self.size=page_size; self.cap=max_pages; self.base='/repos/'+ '/'.join(quote(p,safe='') for p in full_name.split('/'))
        self.stats={'requests':0,'bytes':0}; self.accounts={}
    def get(self,path,**params):
        require(path.startswith(self.base+'/') or path==self.base,'out of scope')
        self.stats['requests']+=1
        try:r=self.transport.get(path,params)
        except (OSError,TimeoutError) as e:raise Blocked('transport unavailable') from e
        self.stats['bytes']+=len(canonical(r.body).encode())
        require(r.status==200,f'HTTP {r.status}: stop; no absence inference')
        return r
    def pages(self,path, *, envelope=None, key='id', stop=None, **params):
        rows=[];seen=set(); meta=None; total=None
        for p in range(1,self.cap+1):
            query={**params,'per_page':self.size,'page':p};r=self.get(path,**query); b=r.body;more=next_page(r.link,path,query,self.repo)
            if envelope:
                require(isinstance(b,dict) and isinstance(b.get(envelope),list),'invalid envelope')
                m={k:v for k,v in b.items() if k!=envelope}; current=m.get('total_count',m.get('total_commits'))
                require(type(current)==int and current>=0,'missing total')
                if meta is None:meta=m;total=current
                else:
                    for k in ('total_count','total_commits','status','ahead_by','behind_by','base_commit','merge_base_commit'):
                        if k in meta: require(m.get(k)==meta[k],'page metadata drift')
                b=b[envelope]
            require(isinstance(b,list) and len(b)<=self.size,'invalid page')
            require(not more or len(b)>0,'empty intermediate page')
            for x in b:
                require(isinstance(x,dict) and key in x,'missing page identity')
                k=x[key];require(isinstance(k,(str,int)) and k not in seen,'duplicate page identity / drift');seen.add(k)
                rows.append(x)
            if stop and stop(rows): return rows,meta
            if not more:
                if total is not None:require(len(rows)==total,'truncated or capped enumeration')
                return rows,meta
        raise Blocked('pagination cap reached')
    def stable(self,read):
        a=read(); b=read(); require(canonical(a)==canonical(b),'mutable enumeration drift');return a
    def repo_record(self):
        b=self.get(self.base).body
        require(isinstance(b,dict) and str(b.get('id'))==self.repo,'repository identity mismatch')
        require(isinstance(b.get('full_name'),str) and b.get('default_branch'),'missing repo metadata')
        # Request locator is explicit; caller must approve new locator after rename.
        return {'id':self.repo,'payload':{k:b[k] for k in ('full_name','default_branch','archived','private')},'source_at':None,'evidence':{'ref':self.base,'quality':'REST_OBSERVATION'}}
    def guard(self):return self.repo_record()
    def head(self):
        b=self.get(self.base+'/git/ref/heads/main').body
        require(b.get('ref')=='refs/heads/main' and b.get('object',{}).get('type')=='commit','invalid main ref')
        s=b['object']['sha'];validate_resource('commit',s);return s
    def row(self,kind,x,until):
        def numeric(v):
            require(type(v)==int and v>0,'invalid numeric ID');return str(v)
        def fields(*names):
            require(all(n in x for n in names),'missing source field');return {k:x[k] for k in names}
        def account(v):
            if v is None:return None
            require(isinstance(v,dict) and type(v.get('id'))==int and v['id']>0 and isinstance(v.get('login'),str) and isinstance(v.get('type'),str),'invalid account')
            return {k:v[k] for k in ('id','login','type')}
        if kind=='commit':
            rid=x['sha'];validate_resource(kind,rid);c=x['commit']; parents=[p['sha'] for p in x['parents']]
            for p in parents:validate_resource(kind,p)
            require(isinstance(c['message'],str),'commit message')
            payload={'sha':rid,'parents':parents,'git_author':c['author'],'git_committer':c['committer'],'message':c['message'],'tree':c['tree']['sha']}
            validate_resource(kind,payload['tree']); at=None
            self.accounts[rid]={'author':account(x['author']),'committer':account(x['committer']),'quality':'GITHUB_ACCOUNT_ASSOCIATION_NOT_AUTHENTICATED_ACTOR'}
        elif kind=='branch':
            rid='refs/heads/'+x['name'];payload={'sha':x['commit']['sha'],'protected':x['protected']};validate_resource('commit',payload['sha']);at=None
        elif kind=='pr':
            rid=numeric(x['id']);payload=fields('number','state','title','created_at','updated_at','closed_at','merged_at','merge_commit_sha','draft');payload.update(user=account(x['user']),head_sha=x['head']['sha'],base_ref=x['base']['ref']);at=x['updated_at']
            require(type(payload['number'])==int and payload['number']>0 and payload['state'] in ('open','closed'),'invalid PR')
            require(not payload['merged_at'] or (payload['state']=='closed' and payload['merge_commit_sha'] and payload['closed_at']),'invalid merge evidence')
            validate_resource('commit',payload['head_sha'])
            if payload['merge_commit_sha']:validate_resource('commit',payload['merge_commit_sha'])
            require(instant(payload['created_at'])<=instant(at),'PR timestamp regression')
            for field in ('closed_at','merged_at'):
                if payload[field]:require(instant(payload['created_at'])<=instant(payload[field])<=instant(at),'PR event timestamp invalid')
        elif kind=='release':
            rid=numeric(x['id']);payload=fields('tag_name','target_commitish','name','body','draft','prerelease','created_at','published_at');payload['author']=account(x['author']);at=None # published_at is not edit timestamp
        elif kind=='run':
            rid=numeric(x['id']);payload=fields('name','head_branch','head_sha','status','conclusion','created_at','updated_at','run_started_at','run_attempt','event','workflow_id');payload['actor']=account(x['actor']);payload['triggering_actor']=account(x['triggering_actor']);at=x['updated_at']
            require(type(x['run_attempt'])==int and x['run_attempt']>=1,'invalid attempt')
            require(x['status'] in ('queued','in_progress','completed','requested','waiting','pending'),'invalid run status')
            require((x['status']=='completed')==(x['conclusion'] is not None),'inconsistent conclusion')
            require(instant(x['created_at'])<=instant(at),'run timestamp regression')
            validate_resource('commit',x['head_sha'])
        else:raise Blocked('unsupported source')
        validate_resource(kind,rid)
        if at is not None:require(instant(at)<=instant(until),'future source observation; retry bounded acquisition')
        evidence={'ref':self.base+{'commit':'/commits/'+rid,'branch':'/branches/'+quote(x.get('name',''),safe=''),'pr':'/pulls/'+str(x.get('number','')),'release':'/releases/'+rid,'run':'/actions/runs/'+rid}[kind],'quality':'REST_OBSERVATION'}
        if kind=='commit':evidence['account_association']=self.accounts[rid]
        return {'id':rid,'payload':payload,'source_at':at,'evidence':evidence}
    def collect(self,m,kind,until,*,full=False):
        w=m.window(self.repo,kind,until);self.accounts={};start=self.guard();anchor=None; complete=True
        if kind=='repository':rows=[start]
        elif kind=='commit':
            anchor=self.head();old=w['anchor']; known={r['rid'] for r in m.rows(self.repo,kind) if r['state']=='PRESENT'}
            if old and not full and old==anchor: raw=[];complete=False
            elif old and not full:
                raw,meta=self.pages(self.base+'/compare/'+old+'...'+anchor,envelope='commits',key='sha')
                require(meta['base_commit']['sha']==old,'compare base mismatch')
                if meta['status']=='ahead' and meta['behind_by']==0 and meta['merge_base_commit']['sha']==old:
                    require(meta['ahead_by']==len(raw) and anchor in {x['sha'] for x in raw},'incomplete compare');complete=False
                else:raw,_=self.pages(self.base+'/commits',key='sha',sha=anchor)
            else:raw,_=self.pages(self.base+'/commits',key='sha',sha=anchor)
            rows=[self.row(kind,x,until) for x in raw]; ids={r['id'] for r in rows}
            require(complete or not(ids&known),'delta contains known commit')
            # Reachability closure: verify all returned nodes are reachable from pinned head.
            graph={r['id']:r['payload']['parents'] for r in rows};walk=[anchor];visited=set()
            while walk:
                s=walk.pop()
                if s in visited:continue
                if not complete and s in known:continue
                require(s in graph,'missing reachable parent');visited.add(s);walk.extend(graph[s])
            require(visited==ids,'unreachable extras in commit response')
            if complete:require(anchor in ids,'missing pinned head')
            require(self.head()==anchor,'main moved during acquisition')
        elif kind=='pr':
            complete=full or not w['since']; lower=None if complete else w['since']
            def read():
                def boundary(rs):
                    times=[instant(x['updated_at']) for x in rs];require(all(a>=b for a,b in zip(times,times[1:])),'PR order drift')
                    return bool(lower and times and times[-1]<instant(lower))
                raw,_=self.pages(self.base+'/pulls',state='all',sort='updated',direction='desc',stop=boundary)
                boundary(raw)
                return [self.row(kind,x,until) for x in raw if not lower or instant(x['updated_at'])>=instant(lower)]
            rows=self.stable(read)
            numbers=[r['payload']['number'] for r in rows];require(len(numbers)==len(set(numbers)),'duplicate PR number')
        elif kind in ('branch','release','run'):
            path={'branch':'/branches','release':'/releases','run':'/actions/runs'}[kind]
            def read():
                raw,_=self.pages(self.base+path,key='name' if kind=='branch' else 'id',envelope='workflow_runs' if kind=='run' else None)
                return sorted((self.row(kind,x,until) for x in raw),key=lambda x:x['id'])
            rows=self.stable(read)
        else:raise Blocked('unsupported source')
        require(self.guard()==start,'repository metadata drift')
        return {'expected':w['expected'],'until':until,'rows':rows,'complete':complete,'enumeration_verified':complete,'anchor':anchor}
    def sync(self,m,kind,until,**kw):
        try:batch=self.collect(m,kind,until,**kw)
        except (KeyError,TypeError,AttributeError,IndexError) as e:raise Blocked('invalid/partial response') from e
        # P02 memory has no attempt-level guard. Enforce it before apply; CAS protects races.
        if kind=='run':
            import json
            prior={r['rid']:json.loads(r['payload']) for r in m.rows(self.repo,kind)}
            for r in batch['rows']:
                old=prior.get(r['id']); require(not old or r['payload']['run_attempt']>=old['run_attempt'],'run attempt regression')
        return m.apply(self.repo,kind,**batch)
