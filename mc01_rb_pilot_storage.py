"""Repository-isolated pilot writer; explicit future repository identity.
No production token, repository, branch or fallback. Reuses GitFiles CAS.
"""
import base64,os,re,subprocess,tempfile
from pathlib import Path
from contextlib import contextmanager
from mc01_candidate import checked,require,oid,digest,native_id
from recovery_git import GitFiles
from mc01_rb_pilot_scope import CUSTODY,REF,LIVE_IDS
URL='https://github.com/'+CUSTODY+'.git'
PUBLISH='.github/workflows/mc01-controlled-publish.yml'
RECOVER='.github/workflows/mc01-controlled-recover.yml'

def push_guard(address,args):
    if args and args[0]=='push':
        require(len(args)==4 and args[1]=='--porcelain' and args[2]==address==URL and
                re.fullmatch('[a-f0-9]{40}:'+re.escape(REF),args[3]),'pilot push destination')
    return True

class PilotStorage(GitFiles):
    def __init__(self,work,address,run,ref,paths,*,gate,gate_pin):
        def guarded(cwd,*args,data=None):
            push_guard(address,args)
            return run(cwd,*args,data=data)
        super().__init__(work,address,guarded,ref,paths)
        self.gate=checked(gate,gate_pin);self.gate_pin=gate_pin;self.check()
    def check(self):
        g=self.gate;r=g.get('control_repository')
        require(self.ref==REF and self.address==URL and self.paths=={'checkpoint.json','snapshots/current.json'} and
                g['scope']=='AUTHENTIC_PILOT_ONLY' and g['storage_ref']==REF and g.get('control_locator')==CUSTODY and
                native_id(r) and r not in LIVE_IDS and oid(g['workflow_sha']) and digest(g['config_pin']) and
                os.environ.get('MC01_RB_PILOT_GATE_PIN')==self.gate_pin and os.environ.get('GITHUB_REPOSITORY_ID')==r and
                os.environ.get('GITHUB_REPOSITORY')==CUSTODY and os.environ.get('GITHUB_REF')=='refs/heads/main' and
                os.environ.get('GITHUB_SHA')==g['workflow_sha'] and os.environ.get('GITHUB_RUN_ATTEMPT')=='1','authentic pilot custody gate')
        event=os.environ.get('GITHUB_EVENT_NAME');workflow=os.environ.get('GITHUB_WORKFLOW_REF')
        require((event=='workflow_dispatch' and workflow==CUSTODY+'/'+PUBLISH+'@refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')=='310602177') or
                (event in ('schedule','workflow_dispatch') and workflow==CUSTODY+'/'+RECOVER+'@refs/heads/main' and
                 (event=='schedule' or os.environ.get('GITHUB_ACTOR_ID')=='310602177')),'pilot workflow identity')
        return True
    def check_publish(self):
        self.check()
        require(os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and os.environ.get('GITHUB_WORKFLOW_REF')==CUSTODY+'/'+PUBLISH+'@refs/heads/main','recovery cannot publish')
        return True
    def save(self,expected,files):
        self.check();return super().save(expected,files)

@contextmanager
def workspace(api,token,gate):
    require(isinstance(token,str) and re.fullmatch(r'[A-Za-z0-9_\-.]+',token),'explicit custody token')
    row,_=api.request('GET','/repos/'+CUSTODY)
    require(str(row['id'])==gate['control_repository'] and row['full_name']==CUSTODY and row['private'] is False and row['archived'] is False and row['default_branch']=='main','custody native identity')
    with tempfile.TemporaryDirectory(prefix='mc01-pilot-git-') as tmp:
        work=Path(tmp);header=base64.b64encode(('x-access-token:'+token).encode()).decode()
        env=dict(HOME=tmp,PATH='/usr/bin:/bin',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_ALLOW_PROTOCOL='https',
                 GIT_AUTHOR_NAME='MC01 isolated pilot',GIT_AUTHOR_EMAIL='pilot@example.invalid',GIT_COMMITTER_NAME='MC01 isolated pilot',GIT_COMMITTER_EMAIL='pilot@example.invalid',
                 GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='http.'+URL+'.extraHeader',GIT_CONFIG_VALUE_0='Authorization: Basic '+header)
        def git(cwd,*args,data=None):
            push_guard(URL,args)
            if args[0] in ('fetch','ls-remote'):require(URL in args,'pilot remote read scope')
            p=subprocess.run(['/usr/bin/git','-C',str(cwd),'-c','http.followRedirects=false','-c','core.hooksPath=/dev/null','-c','credential.helper=','-c','fetch.fsckObjects=true',*args],env=env,input=data,capture_output=True,timeout=60)
            require(p.returncode==0,'pilot Git failed or outcome uncertain');return p.stdout
        git(work,'init','--bare','--template=')
        yield work,URL,git
