"""Read-only qualification helpers. Evidence only: no activation interface."""
import hashlib,json,re
from datetime import datetime,timezone

REGISTRY={'1383674086':'BeerBelgio/index-html','1478953693':'BeerBelgio/Digital-EcoSystem','1471968926':'BeerBelgio/DataBrag','1472046653':'BeerBelgio/DiGEST','1366402920':'BeerBelgio/beerbelgio.github.io','1427040556':'BeerBelgio/b4-m4l','1456893713':'BeerBelgio/email-signatures','1432354652':'BeerBelgio/beerbelgio'}
OWNER=310602177
HEAD='380add9175bc0eb5e3729d92decb31fd536d2e64'
TREE='ecbf1c27ba9f4c80d185b148ebbf6397ec920bd6'
R1='73155d314053fe4e2c8117ecaff5470895242cc2'
PARENT='9f5690e92260b750a7539affbb6957a78ccdd6e8'
MAIN='3c2548f4999162a580fd83fd5d20e6c29e67380d'
INTAKE='8c986c4897e66dde49fc996694624be6ab8d71161b2d4e58cd04969e3c04b545'
PUBLISHER='227eb1370a80a2c02e09e7cf15c620176832281e1ba5d104ca0be79869bea63b'
def require(v,msg):
    if not v:raise ValueError(msg)
def canonical(v):return (json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(v):return hashlib.sha256(v).hexdigest()
def pin(v):return sha(canonical(v))
def oid(v):return isinstance(v,str) and re.fullmatch('[a-f0-9]{40}',v) is not None
def digest(v):return isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) is not None
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def utc(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'));require(d.isoformat(timespec='seconds').replace('+00:00','Z')==s,'UTC');return d

def repo_role(row,r):
    require(str(row['id'])==r and row['full_name']==REGISTRY[r] and row['private'] is False and row['archived'] is False and row['default_branch']=='main','native repository identity')
    p=row.get('permissions') or {};return {k:p.get(k) is True for k in ('pull','push','admin')}

def assess(owner_id,reader_id,owner_rows,reader_rows,owner_stable,reader_stable,reader_role,witnesses):
    """No empty-list inference; even a witness is not full credential-scope proof."""
    if owner_id!=OWNER or reader_id!=OWNER:return 'BLOCKED_OWNER_IDENTITY'
    if not owner_stable or not reader_stable:return 'BLOCKED_DRIFT'
    if owner_rows!=reader_rows:return 'BLOCKED_VISIBILITY_MISMATCH'
    if not (reader_role.get('push') or reader_role.get('admin')):return 'BLOCKED_CURRENT_RUNTIME_ROLE_GATE'
    drafts={x['id'] for x in owner_rows if x['draft']}
    if not drafts:return 'BLOCKED_NO_NATURAL_DRAFT_WITNESS'
    if set(witnesses)!=drafts:return 'BLOCKED_DIRECT_DRAFT_READBACK'
    return 'OBSERVED_DRAFT_VISIBILITY_SCOPE_REVIEW_REQUIRED'

def minimal_rows(rows):
    out=[];seen=set()
    for x in rows:
        k=str(x['id']);require(k.isdigit() and k not in seen and type(x['draft']) is bool and type(x['prerelease']) is bool,'native release row');seen.add(k)
        out.append(dict(id=k,tag=x['tag_name'],draft=x['draft'],prerelease=x['prerelease'],published_at=x['published_at'],target=x['target_commitish']))
    return sorted(out,key=lambda x:int(x['id']))

def private_draft_digest(x):
    # Use only for in-memory comparison of the two direct native reads.
    require(x['draft'] is True,'not draft')
    return pin({k:x.get(k) for k in ('id','tag_name','draft','prerelease','target_commitish','name','body','published_at','assets')})

def caller(template,ref,repo):
    require(oid(ref),'exact reusable commit required')
    r=next((k for k,v in REGISTRY.items() if v==repo),None);require(r is not None,'registered source only')
    marker='<REVIEWED_EXACT_COMMIT_REQUIRED>'
    require(template.count(marker)==1 and "github.repository_id == '"+r+"'" in template and "github.repository == '"+repo+"'" in template,'caller scope')
    require('types: [published]' in template and 'contents: read' in template and 'actions: read' in template and 'workflow_dispatch:' not in template and 'write' not in template,'source caller read-only publication event')
    return template.replace(marker,ref)
