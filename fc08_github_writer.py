"""Synthetic GitHub trial only. Invoke exclusively in a reviewed main workflow after owner GO."""
import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
from operational_snapshot import parse, decode
from memory import require
from snapshot_output import _Writer

URL = 'https://github.com/BeerBelgio/DataBrag.git'
REF = 'refs/heads/fc08-test/operational-writer-20261204'
WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/fc08-writer-test.yml@refs/heads/main'


def trial(go_bytes, owner_pin, candidate, candidate_pin, previous_head, previous_pin, *, token_provider):
    go=parse(go_bytes,owner_pin)
    require(set(go)=={'operation','workflow_sha','run_id','ref','transitions'},'writer decision')
    require(go['operation']=='FC08-SYNTHETIC-WRITER-TRIAL' and go['ref']==REF,'test authority')
    require(re.fullmatch('[a-f0-9]{40}',go['workflow_sha']) and go['workflow_sha']==os.getenv('GITHUB_WORKFLOW_SHA')
            and go['workflow_sha']==os.getenv('GITHUB_SHA') and os.getenv('GITHUB_WORKFLOW_REF')==WORKFLOW
            and os.getenv('GITHUB_REF')=='refs/heads/main' and os.getenv('GITHUB_EVENT_NAME')=='workflow_dispatch'
            and os.getenv('GITHUB_REPOSITORY')=='BeerBelgio/DataBrag' and os.getenv('GITHUB_RUN_ATTEMPT')=='1'
            and go['run_id']==os.getenv('GITHUB_RUN_ID') and re.fullmatch('[1-9][0-9]*',go['run_id']),
            'trusted workflow required')
    require([previous_head,previous_pin,candidate_pin] in go['transitions'],'transition not approved')
    require(previous_head is None or re.fullmatch('[0-9a-f]{40}',previous_head),'expected head')
    decode(candidate,candidate_pin)
    token=token_provider()
    require(isinstance(token,str) and re.fullmatch('[A-Za-z0-9_-]+',token),'test credential')
    auth=base64.b64encode(('x-access-token:'+token).encode()).decode()
    with tempfile.TemporaryDirectory(prefix='fc08-writer-') as tmp:
        work=Path(tmp)
        env={'HOME':tmp,'PATH':'/usr/bin:/bin','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull,
             'GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'https','GIT_AUTHOR_NAME':'FC08 synthetic',
             'GIT_AUTHOR_EMAIL':'synthetic@example.invalid','GIT_COMMITTER_NAME':'FC08 synthetic',
             'GIT_COMMITTER_EMAIL':'synthetic@example.invalid','GIT_CONFIG_COUNT':'1',
             'GIT_CONFIG_KEY_0':'http.https://github.com/BeerBelgio/DataBrag.git.extraHeader',
             'GIT_CONFIG_VALUE_0':'Authorization: Basic '+auth}
        def run(cwd,*args,data=None):
            cmd=['/usr/bin/git','-c','http.followRedirects=false','-c','core.hooksPath=/dev/null',
                 '-c','credential.helper=','-C',str(cwd),*args]
            p=subprocess.run(cmd,input=data,env=env,capture_output=True,timeout=30)
            require(p.returncode==0,'GitHub trial rejected or uncertain; inspect ref before any decision')
            return p.stdout
        run(work,'init','--bare','--template=')
        writer=_Writer(REF,run)
        oid=writer.prepare(work,URL,previous_head,previous_pin,candidate,candidate_pin)
        return writer.publish(work,URL,previous_head,oid,previous_pin,candidate,candidate_pin)
