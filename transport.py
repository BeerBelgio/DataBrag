"""Bounded GET-only HTTPS transport. No automatic credentials, retries or redirects."""
import http.client, json, re, ssl, time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlencode, quote
from adapters import Response
from memory import require, Blocked
import hashlib

@dataclass
class Wire:
    status: int
    headers: dict
    body: bytes
    raw_headers: Optional[tuple] = None  # preserve multiplicity before dict conversion

class Rest:
    def __init__(self, repositories, *, budget, api_version, token=None, live=False,
                 exchange=None, timeout=20, max_bytes=16*1024*1024, min_remaining=1000):
        require(repositories and all(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', x) and all(y not in ('.','..') for y in x.split('/')) for x in repositories),'invalid repository allowlist')
        require(type(budget)==int and budget>0 and 0<timeout<=60 and max_bytes>0 and min_remaining>=0,'invalid bounds')
        require(re.fullmatch(r'\d{4}-\d{2}-\d{2}',api_version) is not None,'explicit API version required')
        require((live and exchange is None and callable(token)) or (not live and callable(exchange) and token is None),'explicit live authorization or offline exchange required')
        self.bases=tuple('/repos/'+x for x in repositories);self.budget=budget;self.version=api_version;self._token=token;self._exchange=exchange or self._https
        self.timeout=timeout;self.max_bytes=max_bytes;self.min_remaining=min_remaining;self.requests=0;self.stopped=False;self.receipts=[]
    def _https(self,target,headers):
        conn=http.client.HTTPSConnection('api.github.com',443,timeout=self.timeout,context=ssl.create_default_context())
        try:
            conn.request('GET',target,headers=headers); r=conn.getresponse(); data=r.read(self.max_bytes+1)
            raw = tuple(r.getheaders())
            return Wire(r.status,dict(raw),data,raw)
        finally:conn.close()
    def _allowed(self,path,q):
        require(isinstance(path,str) and not any(c in path for c in ('?','#','\\','%','\r','\n')),'unsafe path')
        suffix=next((path[len(b):] for b in self.bases if path==b or path.startswith(b+'/')),None)
        require(suffix is not None and all(x not in ('.','..') for x in path.split('/')),'repository not allowed')
        sha='[0-9a-f]{40}'; n='[1-9][0-9]*'
        patterns=[r'',r'/git/ref/heads/main',r'/commits',r'/compare/'+sha+r'\.\.\.'+sha,r'/pulls',r'/branches',r'/releases',r'/events',r'/actions/runs',r'/actions/workflows/'+n+r'/runs',r'/commits/'+sha,r'/pulls/'+n+r'(?:/files|/commits)?',r'/releases/'+n,r'/actions/runs/'+n+r'(?:/attempts/'+n+r'(?:/jobs)?)?',r'/git/tags/'+sha,r'/git/ref/tags/[A-Za-z0-9_-][A-Za-z0-9_.-]*']
        require(any(re.fullmatch(p,suffix) for p in patterns),'endpoint not allowed')
        require(isinstance(q,dict) and set(q)<= {'page','per_page','sha','head_sha','event','state','sort','direction'},'query not allowed')
        for k,v in q.items():
            if k in ('page','per_page'):require(type(v)==int and 1<=v<=(100 if k=='per_page' else 100000),'bad page')
            else:require(isinstance(v,str) and re.fullmatch({'sha':sha,'head_sha':sha,'event':'release','state':'all','sort':'updated','direction':'desc'}[k],v),'bad query')
    def get(self,path,q):
        require(not self.stopped and self.requests<self.budget,'transport stopped or request budget exhausted')
        self._allowed(path,q)
        headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':self.version,'User-Agent':'acquisition-engine/0.4.0','Accept-Encoding':'identity'}
        if self._token:
            try:token=self._token()
            except Exception:raise Blocked('credential unavailable') from None
            require(isinstance(token,str) and re.fullmatch(r'[A-Za-z0-9_\-.]+',token),'invalid credential');headers['Authorization']='Bearer '+token
        self.requests+=1;start=time.monotonic()
        try:
            w=self._exchange(path+('?' + urlencode(q) if q else ''),headers)
            require(isinstance(w,Wire) and isinstance(w.body,bytes),'invalid transport response')
            h={k.lower():v for k,v in w.headers.items()};rem=h.get('x-ratelimit-remaining');limit=h.get('x-ratelimit-limit')
            self.receipts.append({'request_sha256':hashlib.sha256((path+'?'+urlencode(sorted(q.items()))).encode()).hexdigest(),'status':w.status,'bytes':len(w.body),'sha256':hashlib.sha256(w.body).hexdigest(),'remaining':int(rem) if rem is not None else None,'elapsed_ms':round((time.monotonic()-start)*1000,3)})
            require(w.status==200,'HTTP status rejected; no absence inference')
            require((rem is not None and limit is not None) or self._token is None,'missing quota header')
            require(rem is None or int(rem)>=max(self.min_remaining,(int(limit)+4)//5 if limit else 0),'quota floor reached')
            require('retry-after' not in h,'server requests delay')
            require(len(w.body)<=self.max_bytes,'body cap exceeded')
            require(h.get('content-encoding','identity')=='identity','unexpected encoding')
            require(h.get('content-type','').split(';')[0].strip().lower() in ('application/json','application/vnd.github+json'),'unexpected content type')
            if 'content-length' in h:require(int(h['content-length'])==len(w.body),'truncated response')
            def pairs(xs):
                d={}
                for k,v in xs:require(k not in d,'duplicate JSON key');d[k]=v
                return d
            def bad(_):raise Blocked('invalid JSON constant')
            body=json.loads(w.body.decode('utf-8'),object_pairs_hook=pairs,parse_constant=bad)
            return Response(w.status,body,h.get('link',''))
        except Exception:
            self.stopped=True
            raise Blocked('transport rejected response; session stopped') from None
