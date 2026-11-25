"""Explicit, bounded supplementary evidence. Observation is not authentication or policy."""
import json, re
from evidence import receipt_facts
from memory import require, instant, validate_resource, canonical, digest, Blocked

def sha(s):
    validate_resource('commit',s);return s

def account(v):
    if v is None:return None
    require(isinstance(v,dict) and type(v.get('id'))==int and v['id']>0 and isinstance(v.get('login'),str) and isinstance(v.get('type'),str),'invalid account')
    return {k:v[k] for k in ('id','login','type')}

def commit_detail(raw, expected):
    require(raw['sha']==expected,'commit identity drift');c=raw['commit'];v=c['verification'];require(type(v['verified'])==bool and isinstance(v['reason'],str),'invalid signature observation')
    require(isinstance(c['message'],str),'invalid message')
    files=raw['files'];require(isinstance(files,list) and len(files)<300,'commit file list cap; not complete')
    names=[x['filename'] for x in files];require(all(isinstance(x,str) and x for x in names) and len(set(names))==len(names),'invalid file names')
    return {'sha':expected,'parents':[sha(x['sha']) for x in raw['parents']], 'tree':sha(c['tree']['sha']), 'git_author':c['author'],'git_committer':c['committer'],'message':c['message'],'author':account(raw['author']),'committer':account(raw['committer']), 'verification':{k:v.get(k) for k in ('verified','reason','signature','payload','verified_at')},'files':[{k:x[k] for k in ('filename','status')}|({'previous_filename':x['previous_filename']} if 'previous_filename' in x else {}) for x in files], 'quality':'REST_OBSERVATION_NOT_AUTHENTICATED_ACTOR'}

class Details:
    def __init__(self,journal,adapter):self.j=journal;self.a=adapter
    def _capture(self,kind,rid,at,read,channel):
        instant(at);validate_resource(kind,rid);cp=self.j.checkpoint(self.a.repo,kind)
        require(cp['cutoff'] and instant(at)>=instant(cp['cutoff']),'no current checkpoint or stale detail')
        old=next((r for r in self.j.rows(self.a.repo,kind) if r['rid']==rid),None);require(old and old['state']=='PRESENT','resource not present in current acquisition')
        offset=len(getattr(self.a.transport,'receipts',[]));start=self.a.guard()
        try:record=self.a.stable(lambda:read(json.loads(old['payload'])));require(self.a.guard()==start,'repository drift')
        except (KeyError,TypeError,IndexError,AttributeError):raise Blocked('invalid supplementary evidence') from None
        with self.j.tx():
            require(self.j.checkpoint(self.a.repo,kind)==cp,'stale checkpoint')
            self.j.append_evidence(self.a.repo,kind,rid,channel,at,record)
            receipts=receipt_facts(getattr(self.a.transport,'receipts',[])[offset:])
            if receipts:self.j.append_evidence(self.a.repo,kind,rid,channel+'_receipts',at,{'receipts':receipts,'record_sha256':digest(record)})
        return record
    def commit(self,rid,at):
        def read(old):
            r=self.a.get(self.a.base+'/commits/'+rid);require(not r.link,'commit details paginated; review')
            d=commit_detail(r.body,rid)
            for k in ('sha','parents','tree','git_author','git_committer','message'):require(d[k]==old[k],'immutable commit drift')
            return d
        return self._capture('commit',rid,at,read,'commit_detail')
    def pull(self,rid,at):
        def read(old):
            base=self.a.base+'/pulls/'+str(old['number']);p=self.a.get(base).body
            r=self.a.row('pr',p,at);require(r['id']==rid and r['payload']==old,'PR changed since acquisition')
            require(type(p['merged'])==bool and p['merged']==bool(old['merged_at']),'PR merge status drift')
            n=p['commits'];f=p['changed_files'];require(type(n)==int and 0<=n<250 and type(f)==int and 0<=f<3000,'PR detail cap')
            cs,_=self.a.pages(base+'/commits',key='sha');fs,_=self.a.pages(base+'/files',key='filename')
            require(len(cs)==n and len(fs)==f,'incomplete PR evidence')
            return {'id':rid,'number':old['number'],'merged_by':account(p['merged_by']), 'merged':p['merged'],'head_sha':old['head_sha'],'merge_commit_sha':old['merge_commit_sha'],'base_ref':old['base_ref'],'base_sha':sha(p['base']['sha']), 'commits':[sha(x['sha']) for x in cs],'files':[{k:x[k] for k in ('filename','status')}|({'previous_filename':x['previous_filename']} if 'previous_filename' in x else {}) for x in fs], 'quality':'REST_OBSERVATION_NOT_ACCEPTANCE_PROOF'}
        return self._capture('pr',rid,at,read,'pr_detail')
    def release_tag(self,rid,at):
        def read(old):
            p=self.a.get(self.a.base+'/releases/'+rid).body;r=self.a.row('release',p,at);require(r['id']==rid and r['payload']==old,'release drift')
            name=old['tag_name'];require(isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*',name),'tag locator outside supported subset')
            ref=self.a.get(self.a.base+'/git/ref/tags/'+name).body;require(ref['ref']=='refs/tags/'+name,'tag ref mismatch');obj=ref['object'];chain=[];seen=set()
            while obj['type']=='tag':
                s=sha(obj['sha']);require(s not in seen and len(chain)<5,'tag peel cap or cycle');seen.add(s)
                t=self.a.get(self.a.base+'/git/tags/'+s).body;require(t['sha']==s,'tag object mismatch');chain.append(s);obj=t['object']
            require(obj['type']=='commit','tag does not resolve to commit')
            return {'id':rid,'tag':name,'chain':chain,'peeled_commit':sha(obj['sha']),'published_at':old['published_at'],'quality':'CURRENT_TAG_OBSERVATION_NOT_ORIGINAL_PUBLICATION_PROOF'}
        return self._capture('release',rid,at,read,'release_tag')
