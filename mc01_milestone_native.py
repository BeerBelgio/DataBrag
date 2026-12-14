"""R2 read-only native inventory and source receipt adapters.

Use the R1 bounded Api and original-proof readers. The complete draft inventory
requires independently demonstrated draft visibility; read-only transport alone
cannot prove that GitHub has returned private drafts. Missing evidence HOLDs zero.
"""
from copy import deepcopy
from urllib.parse import quote
from adapters import next_page
from mc01_candidate import oid,require,utc,pin
from mc01_milestones import REGISTRY,INVENTORY,inventory_checked,stable_inventory
from mc01_prod_source import Api


def pages(api,base,path,key,repo):
    out=[];seen=set()
    for p in range(1,21):
        q={'per_page':100,'page':p};rows,headers=api.request('GET',base+path+'?per_page=100&page='+str(p))
        require(type(rows) is list and len(rows)<=100,'native inventory page')
        for row in rows:
            k=row[key];require(type(k) in (str,int) and k not in seen,'native inventory duplicate');seen.add(k);out.append(row)
        link=next((v for k,v in headers.items() if k.lower()=='link'),'')
        if not next_page(link,base+path,q,repo):return out
    raise ValueError('native inventory pagination bound')


def scan(api,*,draft_visibility=False):
    require(isinstance(api,Api) and api.read_only,'native inventory reader only')
    result={}
    for r,name in sorted(REGISTRY.items()):
        base='/repos/'+name
        def get(path):return api.request('GET',base+path)[0]
        def guard():
            v=get('');require(str(v['id'])==r and v['full_name']==name and v['private'] is False and v['archived'] is False and v['default_branch']=='main','native repository identity')
            # This is deliberately strict at initial seal. A token with only
            # public read visibility is not evidence that no drafts exist.
            if draft_visibility:require(v.get('permissions',{}).get('push') is True or v.get('permissions',{}).get('admin') is True,'authenticated draft visibility required')
            return {k:v[k] for k in ('id','full_name','private','archived','default_branch')}
        def head():
            x=get('/git/ref/heads/main');require(x['ref']=='refs/heads/main' and x['object']['type']=='commit' and oid(x['object']['sha']),'native head');return x['object']['sha']
        before=guard();h=head();releases=pages(api,base,'/releases','id',r);refs=pages(api,base,'/git/matching-refs/tags','ref',r);tags={}
        for v in refs:
            require(v['ref'].startswith('refs/tags/'),'native tag ref');tag=v['ref'][10:];o=v['object'];initial=deepcopy(o);seen=set()
            require(tag not in tags,'duplicate tag')
            while o['type']=='tag':
                k=o['sha'];require(oid(k) and k not in seen and len(seen)<8,'annotated tag chain');seen.add(k)
                obj=get('/git/tags/'+k);require(obj['sha']==k,'annotated tag object');o=obj['object']
            require(o['type']=='commit' and oid(o['sha']),'tag commit target')
            tags[tag]={'type':initial['type'],'sha':initial['sha'],'target':o['sha']}
        listed=pages(api,base,'/tags','name',r)
        require(len(listed)==len(tags) and all(x['name'] in tags and tags[x['name']]['target']==x['commit']['sha'] for x in listed),'native tag inventory mismatch')
        require(head()==h and guard()==before,'source inventory drift')
        result[r]={'locator':name,'head':h,'releases':sorted([dict(id=str(x['id']),tag=x['tag_name'],draft=x['draft'],prerelease=x['prerelease'],published_at=x['published_at']) for x in releases],key=lambda x:int(x['id'])),'tags':tags}
    return inventory_checked({'schema':INVENTORY,'sources':result})


def stable_scan(api,*,draft_visibility=False):
    return stable_inventory(scan(api,draft_visibility=draft_visibility),scan(api,draft_visibility=draft_visibility))
