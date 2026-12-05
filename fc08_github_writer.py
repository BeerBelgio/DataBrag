"""Synthetic GitHub trial only. Invoke exclusively in a reviewed main workflow after owner GO."""
from contextlib import contextmanager
import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
from operational_snapshot import parse, decode, _validate, _semantic, semantic
from fc08_admission import POLICY, KINDS, DES_REGISTRY_CANDIDATE
from memory import Blocked, require
from snapshot_output import _Writer, REF as PRODUCTION_REF

URL = 'https://github.com/BeerBelgio/DataBrag.git'
REF = 'refs/heads/fc08-test/operational-writer-20261204'
WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/fc08-writer-test.yml@refs/heads/main'


def trial(go_bytes, owner_pin, candidate, candidate_pin, previous_head, previous_pin, *, token_provider):
    return _authorized_write(go_bytes,owner_pin,candidate,candidate_pin,previous_head,previous_pin,
                             token_provider,REF,WORKFLOW,'FC08-SYNTHETIC-WRITER-TRIAL',decode,semantic)


def _informational(raw,pin):
    doc=_validate(parse(raw,pin),False,POLICY)
    require({(s['source_id'],s['kind']) for s in doc['sources']}==
            {(rid,k) for rid in DES_REGISTRY_CANDIDATE for k in KINDS},'public scope')
    return doc


def publish_approved(go_bytes,owner_pin,candidate,candidate_pin,previous_head,previous_pin,*,token_provider):
    """Future exact-content owner release only, separate from read-only acquisition and test."""
    workflow='BeerBelgio/DataBrag/.github/workflows/fc08-publish.yml@refs/heads/main'
    return _authorized_write(go_bytes,owner_pin,candidate,candidate_pin,previous_head,previous_pin,
                             token_provider,PRODUCTION_REF,workflow,'FC08-APPROVED-PUBLICATION',_informational,_semantic)


def _authorized_write(go_bytes,owner_pin,candidate,candidate_pin,previous_head,previous_pin,
                      token_provider,branch,workflow,operation,decoder,semantics):
    go=parse(go_bytes,owner_pin)
    require(set(go)=={'operation','workflow_sha','run_id','ref','transitions'},'writer decision')
    require(go['operation']==operation and go['ref']==branch,'test authority')
    require(re.fullmatch('[a-f0-9]{40}',go['workflow_sha']) and go['workflow_sha']==os.getenv('GITHUB_WORKFLOW_SHA')
            and go['workflow_sha']==os.getenv('GITHUB_SHA') and os.getenv('GITHUB_WORKFLOW_REF')==workflow
            and os.getenv('GITHUB_REF')=='refs/heads/main' and os.getenv('GITHUB_EVENT_NAME')=='workflow_dispatch'
            and os.getenv('GITHUB_REPOSITORY')=='BeerBelgio/DataBrag' and os.getenv('GITHUB_RUN_ATTEMPT')=='1'
            and go['run_id']==os.getenv('GITHUB_RUN_ID') and re.fullmatch('[1-9][0-9]*',go['run_id']),
            'trusted workflow required')
    require([previous_head,previous_pin,candidate_pin] in go['transitions'],'transition not approved')
    require(previous_head is None or re.fullmatch('[0-9a-f]{40}',previous_head),'expected head')
    decoder(candidate,candidate_pin)
    with workspace(token_provider, production=branch==PRODUCTION_REF) as (work,run):
        writer=_Writer(branch,run,decoder,semantics)
        oid=writer.prepare(work,URL,previous_head,previous_pin,candidate,candidate_pin)
        return writer.publish(work,URL,previous_head,oid,previous_pin,candidate,candidate_pin)


class RefRejected(Blocked):
    """Server reported a rejected update. Never retry."""


@contextmanager
def workspace(token_provider, before_push=None, *, production=False):
    token=token_provider()
    # Treat GitHub credentials as opaque printable ASCII, not a token format.
    require(isinstance(token,str) and bool(token) and all(33 <= ord(c) <= 126 for c in token),
            'test credential')
    name, email = (('FC08 publication', 'publication@example.invalid') if production
                   else ('FC08 synthetic', 'synthetic@example.invalid'))
    auth=base64.b64encode(('x-access-token:'+token).encode()).decode()
    with tempfile.TemporaryDirectory(prefix='fc08-writer-') as tmp:
        work=Path(tmp)
        env={'HOME':tmp,'PATH':'/usr/bin:/bin','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull,
             'GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'https','GIT_AUTHOR_NAME':name,
             'GIT_AUTHOR_EMAIL':email,'GIT_COMMITTER_NAME':name,
             'GIT_COMMITTER_EMAIL':email,'GIT_CONFIG_COUNT':'1',
             'GIT_CONFIG_KEY_0':'http.https://github.com/BeerBelgio/DataBrag.git.extraHeader',
             'GIT_CONFIG_VALUE_0':'Authorization: Basic '+auth}
        def run(cwd,*args,data=None):
            cmd=['/usr/bin/git','-c','http.followRedirects=false','-c','core.hooksPath=/dev/null',
                 '-c','credential.helper=','-C',str(cwd),*args]
            if args[0]=='push' and before_push is not None:
                before_push()
            p=subprocess.run(cmd,input=data,env=env,capture_output=True,timeout=30)
            if p.returncode and args[0]=='push':
                # Porcelain identifies rejected ref updates. Transport, permission and
                # ruleset errors are not evidence of sibling exclusion.
                report=(p.stdout+p.stderr).lower()
                if (b'non-fast-forward' in report or b'fetch first' in report or
                        (b'cannot lock ref' in report and b'expected' in report) or
                        b'failed to update ref' in report and b'[remote rejected]' in report):
                    raise RefRejected('concurrent ref update rejected')
            require(p.returncode==0,'GitHub operation rejected or uncertain; inspect ref')
            return p.stdout
        run(work,'init','--bare','--template=')
        yield work,run
