"""Synthetic GitHub-shaped responses; no real network."""
from copy import deepcopy
from urllib.parse import urlencode
from adapters import Response
from memory import require
T0='2026-11-24T10:00:00Z';T1='2026-11-24T11:00:00Z';T2='2026-11-24T12:00:00Z';OLD='2026-11-23T10:00:00Z'
A='a'*40;B='b'*40;C='c'*40;D='d'*40;BASE='/repos/demo/project'
USER={'id':17,'login':'demo','type':'User'}
def commit(s,parents=(),date=OLD):return {'sha':s,'parents':[{'sha':p} for p in parents],'commit':{'author':{'name':'demo','date':date},'committer':{'name':'demo','date':date},'message':'work '+s[:1],'tree':{'sha':'e'*40}},'author':USER,'committer':USER}
def pr(i,t=OLD,**kw):return dict({'id':i,'number':i,'state':'open','title':'PR '+str(i),'created_at':OLD,'updated_at':t,'closed_at':None,'merged_at':None,'merge_commit_sha':None,'draft':False,'user':USER,'head':{'sha':B},'base':{'ref':'main'}},**kw)
def branch(n,s):return {'name':n,'commit':{'sha':s},'protected':False}
def release(i,**kw):return dict({'id':i,'tag_name':'v'+str(i),'target_commitish':'main','name':'release','body':'initial','draft':False,'prerelease':False,'created_at':OLD,'published_at':OLD,'author':USER},**kw)
def run(i,t=OLD,**kw):return dict({'id':i,'name':'pages build and deployment','head_branch':'main','head_sha':A,'status':'completed','conclusion':'success','created_at':OLD,'updated_at':t,'run_started_at':OLD,'run_attempt':1,'event':'push','workflow_id':8,'actor':USER,'triggering_actor':USER},**kw)
class Mock:
    def __init__(self):
        self.repo={'id':101,'full_name':'demo/project','default_branch':'main','archived':False,'private':True};self.head=B;self.commits=[commit(B,[A]),commit(A)];self.prs=[pr(1),pr(2)];self.branches=[branch('main',B),branch('topic',A)];self.releases=[release(1)];self.runs=[run(1),run(2,status='queued',conclusion=None)];self.compare=None;self.calls=[];self.hook=None
    def get(self,path,q):
        self.calls.append((path,dict(q)))
        if self.hook:
            override=self.hook(self,path,q)
            if override is not None:return override
        env=None;meta={}
        if path==BASE:return Response(200,deepcopy(self.repo))
        if path==BASE+'/git/ref/heads/main':return Response(200,{'ref':'refs/heads/main','object':{'sha':self.head,'type':'commit'}})
        if path==BASE+'/commits':require(q['sha']==self.head,'unpinned commits');rows=self.commits
        elif path.startswith(BASE+'/compare/'):
            require(self.compare is not None,'unexpected compare');meta,rows=self.compare;env='commits'
        elif path==BASE+'/pulls':
            require(q['state']=='all' and q['sort']=='updated' and q['direction']=='desc','PR query');rows=sorted(self.prs,key=lambda r:r['updated_at'],reverse=True)
        elif path==BASE+'/branches':rows=self.branches
        elif path==BASE+'/releases':rows=self.releases
        elif path==BASE+'/actions/runs':rows=self.runs;env='workflow_runs';meta={'total_count':len(rows)}
        else:raise AssertionError(path)
        size=q['per_page'];start=(q['page']-1)*size;part=deepcopy(rows[start:start+size]);return Response(200,{**deepcopy(meta),env:part} if env else part,
            '<https://api.github.com'+path+'?'+urlencode({**q,"page":q["page"]+1})+'>; rel="next"' if start+size<len(rows) else "")
    def advance(self):
        self.head=C; self.commits=[commit(C,[B]),*self.commits];self.compare=({'status':'ahead','ahead_by':1,'behind_by':0,'total_commits':1,'base_commit':{'sha':B},'merge_base_commit':{'sha':B}},[self.commits[0]])
        self.prs=[pr(1,T1,state='closed',closed_at=T1,merged_at=T1,merge_commit_sha=C),pr(2),pr(3,T1,created_at=T1)]
        self.branches=[branch('main',C),branch('new',C)];self.releases=[release(1,body='edited old release'),release(2,published_at=T1)];self.runs=[run(1,T1,run_attempt=2,status='in_progress',conclusion=None),run(2,T1),run(3,T1,created_at=T1)]
