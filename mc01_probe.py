#!/usr/bin/env python3
"""Candidate shared cross-repo premerge probe. NOT an active authority.
Run trusted base-side code only. Only read fixed GitHub API endpoints.
No checkout/execution of PR contents, no dispatch or credential persistence.
"""
import base64, hashlib, json, os, re, sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
OWNER=310602177
SOURCES={1383674086:'BeerBelgio/index-html',1366402920:'BeerBelgio/beerbelgio.github.io',1427040556:'BeerBelgio/b4-m4l'}
MANIFEST='.des/attribution/mandates/pr-{number}.json'
CALLER='.github/workflows/mc01-attribution.yml'
ROLES={('OWNER',('BeerBelgio',),'NONE_DECLARED'),('OWNER_DELEGATED',('Echo',),'NONE_DECLARED'),('OWNER_DELEGATED',('Codex',),'NONE_DECLARED'),('OWNER_DELEGATED',('Codex','Echo'),'INTERNAL')}
FIELDS={'schema','repository_id','pull_request','mandate_ref','executor_role','executors','collaboration','acceptance','scope'}
class Blocked(ValueError):pass

def need(ok,reason):
    if not ok:raise Blocked(reason)
def encode(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def pin(v):return sha(encode(v))
def oid(v):return isinstance(v,str) and re.fullmatch('[a-f0-9]{40}',v) is not None
def unique(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate JSON field');out[k]=v
    return out

def parse(raw):return json.loads(raw,object_pairs_hook=unique)
def manifest(raw,rid,number):
    need(type(raw) is bytes and 0<len(raw)<=16384,'manifest size');d=parse(raw)
    need(set(d)==FIELDS and d['schema']=='MC01_ATTRIBUTION_V1' and type(d['repository_id']) is int and d['repository_id']==rid and type(d['pull_request']) is int and d['pull_request']==number,'manifest scope')
    need(isinstance(d['mandate_ref'],str) and re.fullmatch('[A-Za-z0-9_.:/-]{1,160}',d['mandate_ref']) and type(d['executors']) is list and (d['executor_role'],tuple(d['executors']),d['collaboration']) in ROLES and d['acceptance']=='OWNER_AUTHENTICATED_MERGE' and d['scope']=='EXACT_PR_HEAD','attribution declaration')
    return d

def object_metadata(c):
    a,b=c.get('author') or {},c.get('committer') or {};v=c['commit']['verification'];msg=c['commit']['message']
    need(isinstance(msg,str) and a.get('type')==b.get('type')=='User' and a.get('id')==b.get('id')==OWNER,'account provenance')
    need(not re.search(r'co[ -]authored[ -]by',msg,re.I) and not re.search(r'\[bot\]',str(a.get('login',''))+' '+str(b.get('login',''))+' '+str(c['commit']['author'].get('name','')),re.I),'mixed or bot')
    sig='valid' if v.get('verified') is True and v.get('reason')=='valid' else 'unsigned' if v.get('verified') is False and v.get('reason')=='unsigned' and v.get('signature') is None else None
    need(sig is not None and oid(c['sha']) and len(c['parents'])==1 and oid(c['parents'][0]['sha']),'commit metadata')
    return dict(sha=c['sha'],parent=c['parents'][0]['sha'],author=OWNER,committer=OWNER,signature=sig)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise Blocked('unexpected redirect')
class GitHub:
    def __init__(self,rid,token):
        need(rid in SOURCES and token and not any(c.isspace() for c in token),'credential or scope')
        self.base='/repos/'+SOURCES[rid];self.rid=rid;self.token=token;self.opener=build_opener(ProxyHandler({}),NoRedirect());self.calls=0
    def get(self,path,**query):
        need(path==self.base or path.startswith(self.base+'/'),'endpoint scope')
        self.calls+=1;need(self.calls<=600,'request budget')
        url='https://api.github.com'+path+('?' + urlencode(query) if query else '')
        request=Request(url,headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','Authorization':'Bearer '+self.token,'User-Agent':'MC01-crossrepo-candidate'})
        with self.opener.open(request,timeout=20) as res:
            need(res.status==200 and res.geturl()==url and not res.headers.get('Retry-After'),'HTTP response')
            raw=res.read(4*1024*1024+1);need(len(raw)<=4*1024*1024,'response bound')
            return parse(raw),res.headers.get('Link','')
    def pages(self,path,envelope=None,key='sha'):
        rows=[];seen=set();meta=None
        for page in range(1,21):
            obj,link=self.get(path,per_page=100,page=page)
            if envelope:
                current={k:obj[k] for k in ('base_commit','merge_base_commit','status','ahead_by','behind_by','total_commits')}
                if meta is None:meta=current
                else:need(meta==current,'compare metadata drift')
                part=obj[envelope]
            else:part=obj
            need(type(part) is list and len(part)<=100,'page shape')
            for row in part:
                need(row[key] not in seen,'duplicate page identity');seen.add(row[key]);rows.append(row)
            nexts=re.findall(r'<([^>]+)>;\s*rel="next"',link)
            need(len(nexts)<=1,'ambiguous pagination')
            if not nexts:
                if envelope:need(len(rows)==meta['total_commits'],'truncated compare')
                return rows,meta
            n=urlsplit(nexts[0]);need(n.scheme=='https' and n.netloc=='api.github.com' and n.path in (path, '/repositories/'+str(self.rid)+path[len(self.base):]) and parse_qs(n.query)=={'per_page':['100'],'page':[str(page+1)]} and not n.fragment and part,'unsafe pagination')
        raise Blocked('page cap')
    def tree_entries(self,ref,directory):
        need(oid(ref),'tree ref')
        c,_=self.get(self.base+'/git/commits/'+ref)
        need(c['sha']==ref and oid(c['tree']['sha']),'commit tree')
        tree=c['tree']['sha']
        for part in directory.split('/') if directory else []:
            d,_=self.get(self.base+'/git/trees/'+tree)
            need(d['sha']==tree and d['truncated'] is False,'tree completeness')
            entries={e['path']:e for e in d['tree']}
            need(len(entries)==len(d['tree']),'tree duplicate')
            if part not in entries:return {}
            e=entries[part];need(e['type']=='tree' and e['mode']=='040000' and oid(e['sha']),'tree directory type');tree=e['sha']
        d,_=self.get(self.base+'/git/trees/'+tree)
        need(d['sha']==tree and d['truncated'] is False,'tree completeness')
        entries={e['path']:e for e in d['tree']};need(len(entries)==len(d['tree']),'tree duplicate')
        return entries
    def blob(self,ref,path):
        need(oid(ref) and (path==CALLER or re.fullmatch(r'\.des/attribution/mandates/pr-[1-9][0-9]*\.json',path)),'blob path')
        directory,name=path.rsplit('/',1);e=self.tree_entries(ref,directory).get(name)
        need(e is not None and e['type']=='blob' and e['mode']=='100644' and oid(e['sha']),'regular non-executable blob')
        d,_=self.get(self.base+'/contents/'+path,ref=ref)
        need(d['sha']==e['sha'] and d['type']=='file' and d['path']==path and d['encoding']=='base64' and 0<d['size']<=16384,'blob shape')
        raw=base64.b64decode(''.join(d['content'].split()),validate=True)
        need(len(raw)==d['size'] and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==d['sha'],'blob identity')
        return raw

def manifest_transition(api,base,head,number):
    directory='.des/attribution/mandates';name=f'pr-{number}.json'
    old=api.tree_entries(base,directory);new=api.tree_entries(head,directory)
    for entries in (old,new):
        need(all(re.fullmatch(r'pr-[1-9][0-9]*\.json',k) and v['type']=='blob' and v['mode']=='100644' and oid(v['sha']) for k,v in entries.items()),'manifest tree shape')
    need(name not in old and set(new)==set(old)|{name} and all(new[k]==v for k,v in old.items()),'manifest append-only')
    return pin(sorted((k,v['sha']) for k,v in old.items()))

def inventory(api,number,base,head,*,postmerge=False):
    need(oid(base) and oid(head) and base!=head and type(number) is int and number>0,'PR identity')
    path=api.base+'/pulls/'+str(number)
    repo,_=api.get(api.base);p,_=api.get(path)
    need(repo['id']==api.rid and repo['full_name']==SOURCES[api.rid] and repo['private'] is False and repo['archived'] is False and repo['default_branch']=='main','repository guard')
    need(p['number']==number and p['state']==('closed' if postmerge else 'open') and p['draft'] is False and p['user']['id']==OWNER and p['base']['ref']=='main' and p['base']['repo']['id']==p['head']['repo']['id']==api.rid and (postmerge or p['base']['sha']==base) and p['head']['sha']==head,'PR guard')
    ref,_=api.get(api.base+'/git/ref/heads/main');need(postmerge or ref['object']['sha']==base,'base advanced')
    previous=manifest_transition(api,base,head,number)
    raw=api.blob(head,MANIFEST.format(number=number));m=manifest(raw,api.rid,number)
    branch,meta=api.pages(api.base+'/compare/'+base+'...'+head,'commits')
    listed,_=api.pages(path+'/commits')
    need(meta['base_commit']['sha']==meta['merge_base_commit']['sha']==base and meta['status']=='ahead' and meta['behind_by']==0 and meta['ahead_by']==meta['total_commits']==len(branch)==len(listed)==p['commits'] and 0<len(branch)<=250,'exact inventory')
    graph={c['sha']:object_metadata(c) for c in branch};other={c['sha']:object_metadata(c) for c in listed};need(graph==other and len(graph)==len(branch),'inventory mismatch')
    cursor=head;seen=set()
    while cursor!=base:
        need(cursor in graph and cursor not in seen,'ambiguous lineage');seen.add(cursor)
        actual,_=api.get(api.base+'/commits/'+cursor);need(object_metadata(actual)==graph[cursor],'object drift');cursor=graph[cursor]['parent']
    need(seen==set(graph),'disconnected inventory')
    after,_=api.get(path);ref2,_=api.get(api.base+'/git/ref/heads/main');need(after==p and ref2==ref,'PR or base moved')
    return dict(repository_id=api.rid,pr_id=p['id'],pull_request=number,base=base,head=head,manifest_sha256=sha(raw),inventory_sha256=pin(sorted(graph)),lineage_sha256=pin([graph[k] for k in sorted(graph)]),commit_count=len(graph),executor_role=m['executor_role'],previous_manifests_sha256=previous)

def premerge(api,number,base,head):
    return inventory(api,number,base,head)

def main():
    # The source caller is trusted only after DES independently enrolls its
    # exact bytes and the central workflow+verifier+policy revision. No GO here.
    e=parse(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());p=e['pull_request'];rid=int(os.environ['GITHUB_REPOSITORY_ID']);actor=int(os.environ['GITHUB_ACTOR_ID'])
    need(os.environ['GITHUB_EVENT_NAME']=='pull_request_target' and actor==OWNER and os.environ['GITHUB_RUN_ATTEMPT']=='1' and os.environ['GITHUB_REPOSITORY']==SOURCES[rid],'workflow scope')
    base,head=p['base']['sha'],p['head']['sha'];need(os.environ['GITHUB_SHA']==base and p['draft'] is False,'trusted base SHA')
    trusted=os.environ['EXPECTED_TRUSTED_REF'];need(oid(trusted),'trusted reusable ref')
    api=GitHub(rid,os.environ['GH_TOKEN']);proof=premerge(api,p['number'],base,head)
    caller=api.blob(base,CALLER);need(api.blob(head,CALLER)==caller,'caller changed in PR')
    require_ref=(f'uses: BeerBelgio/Digital-EcoSystem/.github/workflows/mc01-attribution-v1.yml@{trusted}').encode()
    need(caller.count(require_ref)==1 and caller.count(('trusted_ref: '+trusted).encode())==1,'caller reusable binding')
    receipt=dict(proof,trusted_ref=trusted,reusable_sha256=sha(Path(__file__).parents[4].joinpath('.github/workflows/mc01-attribution-v1.yml').read_bytes()),schema='MC01_CROSS_REPO_RECEIPT_V1',scope='PREMERGE_EXACT_INVENTORY',status='PASS',credit_authorized=False,actor_id=actor,run_id=int(os.environ['GITHUB_RUN_ID']),run_attempt=1,caller_sha256=sha(api.blob(base,CALLER)),verifier_sha256=sha(Path(__file__).read_bytes()),policy_sha256=sha(Path(__file__).with_name('MC01-POLICY.md').read_bytes()))
    print('MC01_CROSS_REPO_RECEIPT '+json.dumps(receipt,sort_keys=True,separators=(',',':')))
if __name__=='__main__':
    try:main()
    except Exception:
        print('MC01_CROSS_REPO_BLOCKED');sys.exit(2)
