#!/usr/bin/env python3
"""Read-only MC02 Patrimony R1 candidate. Never writes GitHub or production state."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import urllib.request

SCHEMA = 'databrag-patrimony-observation/1'
POLICY_SCHEMA = 'des-patrimony-policy/1'
CODE = set('.py .js .jsx .ts .tsx .mjs .cjs .html .htm .css .scss .sass .less .sh .bash .zsh .command .glsl .vert .frag .c .h .cpp .hpp .java .rs .go .swift .rb .php .lua .sql .r .pl .ps1 .vue .svelte .genexpr'.split())
DOC = set('.md .markdown .rst .txt .adoc'.split())
VENDOR = {'vendor','vendors','upstream','third_party','third-party','node_modules'}
DIGEST_STANDALONE = {'REVIEW.html','application/core/REVIEW.html','application/core/experiments/browser-probe/OPEN_PLAYGROUND.html','experiments/browser-probe/OPEN_PLAYGROUND.html'}
# Only these reserved report paths are excluded, not arbitrary Markdown documents.
PROFILE_REPORT = {'repository_id': '1432354652', 'path': 'ABOUT-GARDEN.md'}
REPORT_PATHS = {'PATRIMONY-REPORT.md','assets/PATRIMONY-REPORT.md'}
CLOC_PIN = '621592d34f835ef178115a1643f15ebc8e73ec1d47b5484c46376fc15b78f03e'
CLOC_SPEC = dict(tag='v2.12', asset='cloc-2.12.pl',version='2.12',sha256=CLOC_PIN)
MAX_FILES = 20000
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_BYTES = 512 * 1024 * 1024
class Hold(RuntimeError): pass

def need(ok, msg):
    if not ok: raise Hold(msg)

def sha(b): return hashlib.sha256(b).hexdigest()

def canonical(o):
    return json.dumps(o, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode() + b'\n'

def pin(o): return sha(canonical(o))

def oid(s): return isinstance(s,str) and bool(re.fullmatch(r'[0-9a-f]{40}', s))

def bounded_int(x): return type(x) is int and x >= 0

def read_policy(path, expected_pin):
    raw = Path(path).read_bytes()
    need(sha(raw)==expected_pin, 'policy byte pin mismatch')
    p=json.loads(raw)
    need(type(p) is dict and set(p)=={'schema','status','scope','excluded_repository_ids','cloc','classification','public_metrics','profile_report'},'policy fields')
    need(p['schema']==POLICY_SCHEMA and p['status']=='CANDIDATE_NO_LIVE_AUTHORITY' and p['classification']=='des-patrimony-r1','policy schema/status')
    need(p['profile_report']==PROFILE_REPORT,'exact profile report only')
    need(p['cloc']==CLOC_SPEC and p['public_metrics']==['SOURCE FILES','LOC','DOCS'],'policy tool/metric drift')
    rs=p['scope']
    need(type(rs) is list and 0<len(rs)<=100,'policy scope')
    ids=set();names=set()
    for r in rs:
        need(type(r) is dict and set(r)=={'id','repo','branch'},'scope fields')
        need(type(r['id']) is str and bool(re.fullmatch(r'[1-9][0-9]*',r['id'])),'id')
        need((r['repo'] is None and r['id']=='1420481523' or type(r['repo']) is str and bool(re.fullmatch(r'BeerBelgio/[A-Za-z0-9_.-]+',r['repo']))) and r['branch']=='main','repository locator')
        n=r['repo'].lower() if r['repo'] is not None else 'private-id:'+r['id']
        need(r['id'] not in ids and n not in names,'duplicate scope')
        ids.add(r['id']); names.add(n)
    need(type(p['excluded_repository_ids']) is list and all(type(x) is str and bool(re.fullmatch(r'[1-9][0-9]*',x)) for x in p['excluded_repository_ids']),'excluded repository IDs')
    need(not ids.intersection(p['excluded_repository_ids']),'excluded scope admitted')
    return p

def run(args, cwd=None, timeout=180, env=None):
    e=dict(os.environ) if env is None else dict(env)
    # Never inherit ambient git directory/config injection.
    for k in tuple(e):
        if k.startswith('GIT_CONFIG_') or k in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'):
            e.pop(k)
    if Path(args[0]).name not in ('git','gh'):
        for k in ('GH_TOKEN','GITHUB_TOKEN','GH_ENTERPRISE_TOKEN','GITHUB_ENTERPRISE_TOKEN'):
            e.pop(k,None)
    e.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GH_PROMPT_DISABLED='1',GIT_NO_REPLACE_OBJECTS='1',LC_ALL='C')
    try:
        p=subprocess.run(args,cwd=cwd,env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise Hold('tool not available or timed out') from None
    # Deliberately do not leak private paths, raw API errors or GitHub credentials into logs.
    need(p.returncode==0,'tool returned nonzero: '+Path(args[0]).name)
    return p.stdout

def git(root,*args):
    return run(['git','-C',str(root),*args])

def classify(repo_id,path):
    parts=PurePosixPath(path).parts
    name=parts[-1].lower()
    ext=PurePosixPath(name).suffix
    if any(x.lower() in VENDOR for x in parts[:-1]): return 'third_party'
    if repo_id == PROFILE_REPORT['repository_id'] and path == PROFILE_REPORT['path']:
        return 'generated_report'
    if path in REPORT_PATHS: return 'generated_report'
    if name in {'sha256sums','sha256sums.txt'} or name.endswith('.log.txt'): return 'machine_evidence'
    if repo_id=='1472046653' and path in DIGEST_STANDALONE: return 'standalone_review_probe'
    if ext in CODE or name in {'makefile','dockerfile','gnumakefile'}: return 'source'
    if ext in DOC or name.startswith(('license','readme','changelog','copying')): return 'documentation'
    return 'other'

def physical(b):
    if b'\0' in b: return None
    try: s=b.decode('utf-8-sig')
    except UnicodeError: return None
    s=s.replace('\r\n','\n').replace('\r','\n')
    ls=s.split('\n') if s else []
    if ls and ls[-1]=='': ls.pop()
    return len(ls),sum(bool(l.strip()) for l in ls)

def ordered(rs):
    return sorted(rs,key=lambda r:int(r['id']))

def git_rows(root, repo_id, head, budget):
    need(oid(head),'head SHA')
    actual=git(root,'rev-parse',head+'^{commit}').decode('ascii').strip()
    need(actual==head,'immutable head mismatch')
    tree=git(root,'ls-tree','-r','-z','--full-tree',head)
    excluded=collections.Counter(); result=[]
    for entry in tree.split(b'\0'):
        if not entry: continue
        budget['files']+=1;need(budget['files']<=MAX_FILES,'tree file budget exceeded')
        meta, name=entry.split(b'\t',1)
        mode,kind,blob=meta.decode('ascii').split()
        if mode not in ('100644','100755') or kind!='blob':
            excluded['non_regular']+=1; continue
        try: path=name.decode('utf-8')
        except UnicodeError: raise Hold('non-UTF8 tracked path') from None
        cat=classify(repo_id,path)
        if cat not in ('source','documentation'):
            excluded[cat]+=1;continue
        need(oid(blob),'blob SHA')
        size=int(git(root,'cat-file','-s',blob))
        need(size<=MAX_FILE_BYTES,'candidate blob size limit exceeded')
        budget['bytes']+=size;need(budget['bytes']<=MAX_BYTES,'candidate blob byte budget exceeded')
        raw=git(root,'cat-file','blob',blob)
        need(len(raw)==size,'blob length mismatch')
        counts=physical(raw)
        if counts is None: excluded['binary_or_non_utf8']+=1;continue
        lines,nonblank=counts
        if nonblank==0: excluded['empty_or_whitespace']+=1;continue
        result.append({'repository':repo_id,'path':path,'blob':blob,'sha256':sha(raw),'bytes':size,'class':cat,'physical':lines,'nonblank':nonblank,'raw':raw})
    return result, dict(sorted(excluded.items()))

def cloc_engine(path):
    path=Path(path).resolve()
    need(sha(path.read_bytes())==CLOC_PIN,'CLOC asset SHA-256 mismatch')
    need(run(['perl',str(path),'--version']).decode().strip()=='2.12','CLOC version mismatch')
    def measure(sources):
        if not sources: return []
        with tempfile.TemporaryDirectory(prefix='patrimony-cloc-') as tmp:
            root=Path(tmp); names={}; ordered_names=[]
            for i,r in enumerate(sources):
                p=PurePosixPath(r['path'])
                # Synthetic paths preserve only the parser-relevant suffix or known special basename.
                base=p.name.lower()
                fn=base if base in {'makefile','dockerfile','gnumakefile'} else 'source'+p.suffix.lower()
                rel=f'{i:06d}/{fn}'
                f=root/rel;f.parent.mkdir();f.write_bytes(r['raw'])
                names[rel]=i;ordered_names.append('./'+rel)
            (root/'list.txt').write_text('\n'.join(ordered_names)+'\n',encoding='utf-8')
            raw=run(['perl',str(path),'--by-file','--json','--quiet','--skip-uniqueness','--list-file=list.txt'],cwd=root)
            data=json.loads(raw);need(type(data) is dict,'CLOC response')
            found={}
            for key,v in data.items():
                if key in ('header','SUM'): continue
                need(type(v) is dict and 'language' in v,'CLOC row format')
                normalized=key.removeprefix('./')
                need(normalized in names and names[normalized] not in found,'unexpected/duplicate CLOC result')
                vals={k:v.get(k) for k in ('code','comment','blank')}
                need(all(bounded_int(x) for x in vals.values()) and isinstance(v['language'],str),'CLOC counts')
                found[names[normalized]]=dict(vals,language=v['language'])
            need(set(found)==set(range(len(sources))),'CLOC incomplete; no fallback')
            return [found[i] for i in range(len(sources))]
    return measure

def stats(rows):
    byclass={}; counts={}
    for cat in ('source','documentation'):
        group=[r for r in rows if r['class']==cat]
        unique={}
        for r in sorted(group,key=lambda r:(int(r['repository']),r['path'])):
            old=unique.setdefault(r['sha256'],r)
            if cat=='source':
                need(old['code']==r['code'],'same source bytes with conflicting CLOC counts')
        distinct=list(unique.values())
        s={'files':len(group),'unique_files':len(distinct),'physical':sum(r['physical'] for r in group),'nonblank':sum(r['nonblank'] for r in group)}
        if cat=='source':
            s.update(loc_total=sum(r['code'] for r in group),loc_unique=sum(r['code'] for r in distinct))
            counts.update({'SOURCE FILES':s['unique_files'],'LOC':s['loc_unique']})
        else: counts['DOCS']=s['unique_files']
        byclass[cat]=s
    return counts,byclass

def scan(policy,policy_pin,heads,roots,measure,fixture=False):
    expected={r['id'] for r in policy['scope']}
    need(set(heads)==set(roots)==expected,'incomplete scope')
    rows=[]; excluded={}
    budget={'files':0,'bytes':0}
    for r in ordered(policy['scope']):
        rid=r['id']
        a,e=git_rows(roots[rid],rid,heads[rid],budget);rows.extend(a);excluded[rid]=e
    sources=[r for r in rows if r['class']=='source']
    measured=measure(sources)
    need(type(measured) is list and len(measured)==len(sources),'CLOC row coverage')
    for r,c in zip(sources, measured):
        need(type(c) is dict and set(c)=={'code','comment','blank','language'} and all(bounded_int(c[x]) for x in ('code','comment','blank')) and type(c['language']) is str,'invalid measurement')
        r.update(c)
    for r in rows: del r['raw']
    counts,detail=stats(rows)
    evidence={'schema':SCHEMA,'status':'FIXTURE_NO_AUTHORITY' if fixture else 'SHADOW_NO_AUTHORITY',
              'policy_sha256':policy_pin,'provider_sha256':sha(Path(__file__).read_bytes()),'cloc':policy['cloc'],
              'head_vector':heads,'rows':rows,'excluded':excluded,'metrics':counts,'detail':detail}
    # The private evidence includes repository IDs, heads and paths; never publish it from public Actions.
    return evidence

def api(path, public=False):
    if not public:
        return json.loads(run(['gh','api','--method','GET',path]))
    # No credential exposure to public sources: only fixed GitHub API URLs.
    request=urllib.request.Request('https://api.github.com/'+path,
        headers={'Accept':'application/vnd.github+json','User-Agent':'DES-Patrimony-Shadow'})
    with urllib.request.urlopen(request,timeout=30) as response:
        need(response.status==200 and response.url.startswith('https://api.github.com/'),'public API response')
        raw=response.read(2*1024*1024+1)
        need(len(raw)<=2*1024*1024,'public API response budget')
    return json.loads(raw)

def live_vector(policy, private_host=False):
    heads={};locators={}
    for r in ordered(policy['scope']):
        name=r['repo']; b=r['branch']; public=private_host and r['id']!='1420481523'
        if name is None:
            need(private_host and r['id']=='1420481523','private source policy')
            m=api('repositories/'+r['id'])
            name=m.get('full_name','')
            need(bool(re.fullmatch(r'BeerBelgio/[A-Za-z0-9_.-]+',name,re.I)),'private locator drift')
        else:
            m=api('repos/'+name,public=public)
        if private_host: need(m.get('private') is (not public),'visibility drift')
        need(str(m.get('id'))==r['id'] and str(m.get('full_name')).lower()==name.lower() and m.get('default_branch')==b,'repository identity/default branch drift')
        z=api('repos/'+name+'/git/ref/heads/'+b,public=public)
        need(z.get('ref')=='refs/heads/'+b and z.get('object',{}).get('type')=='commit' and oid(z['object'].get('sha')),'branch anchor')
        heads[r['id']]=z['object']['sha'];locators[r['id']]=name
    return heads,locators

def acquire(policy, policy_pin, measure, private_host=False):
    # Explicit read-only token supplied through protected environment. No ambient account fallback.
    need(bool(os.environ.get('GH_TOKEN')),'source reader missing')
    heads,locators=live_vector(policy,private_host)
    with tempfile.TemporaryDirectory(prefix='patrimony-git-') as tmp:
        roots={}
        for r in ordered(policy['scope']):
            rid=r['id']; dest=Path(tmp)/rid
            args=['git','-c','credential.helper=']
            if private_host and rid!='1420481523':
                env={k:v for k,v in os.environ.items() if k not in ('GH_TOKEN','GITHUB_TOKEN','GH_ENTERPRISE_TOKEN','GITHUB_ENTERPRISE_TOKEN')}
            else:
                args+=['-c','credential.helper=!gh auth git-credential'];env=None
            run(args+['clone','--bare','--depth=1','--no-tags','--single-branch','--branch',r['branch'],
                '--','https://github.com/'+locators[rid]+'.git',str(dest)],env=env)
            need(git(dest,'rev-parse','refs/heads/'+r['branch']).decode().strip()==heads[rid],'source moved during clone')
            roots[rid]=dest
        observation=scan(policy,policy_pin,heads,roots,measure)
        if private_host:
            replay=scan(policy,policy_pin,heads,roots,measure)
            need(canonical(observation)==canonical(replay),'real pinned-vector replay differs')
        need(live_vector(policy,private_host)==(heads,locators),'source vector changed during scan')
    return observation

def write_private(path, evidence):
    path=Path(path)
    # Exclusive creation, owner-only mode. Caller must choose a private location outside a public repository.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f: f.write(canonical(evidence))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True,type=Path)
    parser.add_argument('--policy-sha256',required=True)
    parser.add_argument('--cloc',required=True,type=Path)
    parser.add_argument('--private-output',required=True,type=Path)
    parser.add_argument('--public-aggregate-shadow',action='store_true')
    a=parser.parse_args()
    try:
        p=read_policy(a.policy,a.policy_sha256)
        measure=cloc_engine(a.cloc)
        if a.public_aggregate_shadow:
            need(os.environ.get('GITHUB_REPOSITORY_ID')=='1471968926' and os.environ.get('GITHUB_REF')=='refs/heads/echo/mc02-patrimony-shadow-r3' and os.environ.get('GITHUB_RUN_ATTEMPT')=='1','public aggregate workflow identity')
        observation=acquire(p,a.policy_sha256,measure,private_host=a.public_aggregate_shadow)
        write_private(a.private_output,observation)
        print('PATRIMONY_SHADOW_PASS_NO_AUTHORITY')
        if a.public_aggregate_shadow:
            print('PATRIMONY_PUBLIC_AGGREGATE '+canonical({'status':observation['status'],'metrics':observation['metrics'],'detail':observation['detail'],'coverage':len(observation['head_vector']),'evidence_sha256':pin(observation),'policy_sha256':a.policy_sha256,'provider_sha256':observation['provider_sha256'],'replay':'MATCH'}).decode().strip())
        return 0
    except Exception as exc:
        # Aggregate-only runner: bounded reason categories, raw API/tool stderr never printed.
        if a.public_aggregate_shadow:
            print('PATRIMONY_SHADOW_REASON '+(str(exc) if isinstance(exc,Hold) else type(exc).__name__))
        print('PATRIMONY_SHADOW_HOLD_NO_AUTHORITY')
        return 1

if __name__=='__main__':
    raise SystemExit(main())
