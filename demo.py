"""Offline example, fictional source and in-memory database."""
import json
from urllib.parse import urlsplit,parse_qs
from adapters import Adapter
from evidence import Journal
from fixture import Mock,T0,T1
from transport import Rest,Wire

def main():
    f=Mock()
    def exchange(target,headers):
        u=urlsplit(target);q={k:int(v[0]) if k in ('page','per_page') else v[0] for k,v in parse_qs(u.query).items()};r=f.get(u.path,q)
        return Wire(r.status,{'Content-Type':'application/json','Link':r.link},json.dumps(r.body).encode())
    t=Rest(['demo/project'],budget=100,api_version='2022-11-28',exchange=exchange)
    a=Adapter(t,101,'demo/project',page_size=2);j=Journal(':memory:')
    try:
        for k in ('repository','commit','pr','branch','release','run'):j.sync(a,k,T0)
        f.advance()
        for k in ('repository','commit','pr','branch','release','run'):j.sync(a,k,T1)
        print(json.dumps({'mode':'OFFLINE_SYNTHETIC','requests_simulated':t.requests,'checkpoint':j.checkpoint('101','commit'),'present_commits':len(j.view('101','commit')['present_ids']),'coverage_quality':j.coverage('101','commit')[-1]['quality']},indent=2))
    finally:j.close()
if __name__=='__main__':main()
