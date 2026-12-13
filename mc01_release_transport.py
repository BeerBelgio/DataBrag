"""MC01-R bounded GET transport; never broadens the legacy allowlist."""
import re
from transport import Rest
from mc01_candidate import utc, require

class ReleaseRest(Rest):
    def _allowed(self,path,q):
        if 'created' not in q:return super()._allowed(path,q)
        query=dict(q);value=query.pop('created')
        require(isinstance(path,str) and re.fullmatch(r'/repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/workflows/[1-9][0-9]*/runs',path) and
                query.get('event')=='release','release interval endpoint')
        require(isinstance(value,str) and len(value)==42 and value.count('..')==1,'release interval shape')
        start,end=value.split('..')
        require(utc(start)<=utc(end),'release interval order')
        return super()._allowed(path,query)
