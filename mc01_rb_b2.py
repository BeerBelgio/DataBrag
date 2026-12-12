"""B2 scope: observed alternative publications are not credits or faults.
Only interference with a reserved identity or controlled origin holds the lane.
The archive is cumulative, minimized and non-universal.
"""
from copy import deepcopy
from mc01_candidate import SOURCES,checked,pin,require,utc,native_id
from mc01_adapters import guard
from mc01_prospective import release_coverage

def observation(r,row,config=None):
    from mc01_rb_pilot_scope import source_locator
    require((r in SOURCES or (config is not None and config['repository']==r and bool(source_locator(config)))) and native_id(str(row['id'])) and isinstance(row['tag_name'],str) and
            0<len(row['tag_name'])<=1024 and row['draft'] is False and row['prerelease'] is False and row['published_at'],'alternative observation')
    utc(row['published_at'])
    return dict(repository=r,id=str(row['id']),tag=row['tag_name'],at=row['published_at'],
                author=(row.get('author') or {}).get('id'),target_commitish=row.get('target_commitish'))

def validate_alternatives(rows):
    require(isinstance(rows,dict),'alternative archive')
    for k,v in rows.items():
        checked(v,k)
        require(set(v)=={'repository','id','tag','at','author','target_commitish'} and
                v['repository'] in SOURCES and native_id(v['id']) and isinstance(v['tag'],str) and
                0<len(v['tag'])<=1024 and (v['author'] is None or type(v['author']) is int) and
                (v['target_commitish'] is None or isinstance(v['target_commitish'],str)),'alternative shape')
        utc(v['at'])
    return rows

def reserved(j,r):
    return [i['origin']['authorization'] for i in j['intents'].values() if i['origin']['authorization']['repository']==r]

def no_overlap(j,r):
    for v in j['alternatives'].values():
        if v['repository']==r:
            require(all(v['id']!=a['draft'] and v['tag']!=a['tag'] for a in reserved(j,r)),'alternative interference')
    return True

def observe(adapter,j,bootstrap,denied):
    r=adapter.repo;before=guard(adapter);head=adapter.head()
    rows=adapter.stable(lambda:adapter.pages(adapter.base+'/releases',key='id')[0])
    old=set(denied)|{x['id'] for x in bootstrap['releases']};owned={a['draft'] for a in reserved(j,r)}
    out=deepcopy(j)
    tags={a['tag'] for a in reserved(j,r)}
    for row in rows:
        if row['draft'] or row['prerelease'] or not row['published_at'] or str(row['id']) in owned:continue
        if str(row['id']) in old and row['tag_name'] not in tags:continue
        v=observation(r,row);out['alternatives'][pin(v)]=v
    require(adapter.head()==head and guard(adapter)==before,'alternative scan drift')
    return out

class ControlledView:
    """Only filter independently observed, noninterfering alternate IDs from
    the existing I4 coverage listing. All other adapter reads unchanged.
    Newly observed/mutated alternate rows require a fresh archival scan.
    """
    def __init__(self,a,j,bootstrap,denied):
        self.a=a;self.j=j;self.old=set(denied)|{x['id'] for x in bootstrap['releases']}
        self.owned={x['draft'] for x in reserved(j,a.repo)}
    def __getattr__(self,k):return getattr(self.a,k)
    def pages(self,path,**kw):
        rows,meta=self.a.pages(path,**kw)
        if path!=self.a.base+'/releases':return rows,meta
        out=[]
        reserved_tags={x['tag']:x['draft'] for x in reserved(self.j,self.a.repo)}
        for row in rows:
            require(row['tag_name'] not in reserved_tags or str(row['id'])==reserved_tags[row['tag_name']],'current tag interference')
            if row['draft'] or row['prerelease'] or not row['published_at'] or str(row['id']) in self.old|self.owned:
                out.append(row);continue
            v=observation(self.a.repo,row)
            require(self.j['alternatives'].get(pin(v))==v,'unarchived alternative')
        return out,meta

def coverage(adapter,graph,scope,boundary,b,bp,denied,archive,ap,q,at,j):
    no_overlap(j,adapter.repo)
    return release_coverage(ControlledView(adapter,j,b,denied),graph,scope,boundary,b,bp,denied,archive,ap,q,at)
