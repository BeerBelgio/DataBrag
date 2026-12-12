"""Read-only qualification transport for X1; NOT a production transport.
Extends legacy REST allowlist only for the shared verifier's fixed paths.
"""
import re
from transport import Rest
from mc01_candidate import require, oid
from mc01_crossrepo import PROBE,POLICY,REUSABLE
from mc01_probe import CALLER
SOURCE='/repos/BeerBelgio/b4-m4l'
CENTRAL='/repos/BeerBelgio/Digital-EcoSystem'
REF='51ad223f2deb75cbf04a8c9748689980a380d621'
BASE='a9288b14219d482cf4aee8901b5b4ff756d12ea5'
HEAD='6e2eb6dfde1fd0ec4a2bc24528b9cd7e379011e4'
MERGE='19a128f98a9beef99e4c721a3093210ae9edca73'
RUN=48824039061
JOB=150120294005
WORKFLOW=450049954
class X1Rest(Rest):
    def _allowed(self,path,q):
        require(isinstance(path,str) and isinstance(q,dict) and
                not any(c in path for c in ('?','#','\\','%','\r','\n')) and
                any(path==b or path.startswith(b+'/') for b in self.bases) and
                all(x not in ('.','..') for x in path.split('/')),'X1 path guard')
        if path.startswith(CENTRAL+'/contents/'):
            require(path[len(CENTRAL+'/contents/'):] in (PROBE,POLICY,REUSABLE) and q=={'ref':REF},'X1 central bytes scope')
            return
        if path.startswith(SOURCE+'/contents/'):
            name=path[len(SOURCE+'/contents/'):]
            require(name in (CALLER,'.des/attribution/mandates/pr-11.json') and set(q)=={'ref'} and q['ref'] in (BASE,HEAD),'X1 source contents scope')
            return
        if path.startswith(SOURCE+'/git/'):
            if re.fullmatch(SOURCE+r'/git/(commits|trees)/[a-f0-9]{40}',path):
                require(not q,'X1 Git object query');return
        if q.get('event')=='pull_request_target':
            require(path==SOURCE+'/actions/workflows/'+str(WORKFLOW)+'/runs','X1 workflow scope')
            rest=dict(q);rest.pop('event')
            return super()._allowed(path,rest)
        return super()._allowed(path,q)
