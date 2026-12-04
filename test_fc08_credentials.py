"""Synthetic credential transport checks. No real token or network."""
import base64
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fc08_github_writer as gh
import fc08_writer_trial as recipe
import test_fc08_binding as binding
from memory import Blocked
from snapshot_output import git
from snapshot_provider import encode, sha
from fc08_admission import admission

LEGACY = 'fictional_legacy-123'
STATELESS = 'fictional.segment.signature'
LONG = 'fictional.' + 'x'*4096 + '.signature'
OPAQUE = ''.join(chr(i) for i in range(33,127))


def trusted(workflow):
    return dict(GITHUB_REPOSITORY='BeerBelgio/DataBrag', GITHUB_EVENT_NAME='workflow_dispatch',
                GITHUB_REF='refs/heads/main', GITHUB_RUN_ATTEMPT='1', GITHUB_WORKFLOW_REF=workflow,
                GITHUB_SHA='a'*40, GITHUB_WORKFLOW_SHA='a'*40, GITHUB_RUN_ID='12')


class Credentials(unittest.TestCase):
    def check_transport(self, token, cmd, kw):
        env=kw['env']
        self.assertTrue(env['GIT_CONFIG_VALUE_0']=='Authorization: Basic '+
                        base64.b64encode(('x-access-token:'+token).encode('ascii')).decode('ascii'))
        self.assertEqual(env['GIT_CONFIG_KEY_0'],'http.'+gh.URL+'.extraHeader')
        self.assertEqual(env['GIT_ALLOW_PROTOCOL'],'https')
        self.assertEqual(env['GIT_CONFIG_COUNT'],'1')
        self.assertEqual(env['GIT_TERMINAL_PROMPT'],'0')
        self.assertEqual(env['GIT_CONFIG_GLOBAL'],'/dev/null')
        self.assertIn('http.followRedirects=false',cmd)
        self.assertIn('credential.helper=',cmd)
        self.assertIn('core.hooksPath=/dev/null',cmd)
        self.assertTrue(kw['capture_output'])
        self.assertFalse(any(token in arg or env['GIT_CONFIG_VALUE_0'] in arg for arg in cmd))
        self.assertNotIn('FC08_JOB_TOKEN',env)
        self.assertNotIn('GITHUB_TOKEN',env)

    def accepted(self, token):
        calls=[]
        def wire(cmd,**kw):
            self.check_transport(token,cmd,kw)
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd,0,b'',b'')
        out,err=io.StringIO(),io.StringIO()
        with patch.object(subprocess,'run',side_effect=wire),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            with gh.workspace(lambda:token) as (cwd,run):
                run(cwd,'ls-remote','--refs',gh.URL,gh.REF)
        self.assertEqual(len(calls),2)
        self.assertIn(gh.URL,calls[1]);self.assertIn(gh.REF,calls[1])
        self.assertEqual(out.getvalue()+err.getvalue(),'')

    def test_legacy(self): self.accepted(LEGACY)
    def test_stateless(self): self.accepted(STATELESS)
    def test_long(self): self.accepted(LONG)
    def test_opaque_no_format_assumptions(self): self.accepted(OPAQUE)

    def test_invalid_before_git(self):
        for token in ('',None,False,123,b'fictional',[],{},' a','a ','a b','a\t','a\r','a\n',
                      'a\v','a\f','a\0','a\x1f','a\x7f','a\x80','aé','a\u200b','a\u00a0'):
            with patch.object(subprocess,'run') as proc, self.assertRaisesRegex(Blocked,'^test credential$'):
                with gh.workspace(lambda:token): self.fail('invalid token admitted')
            proc.assert_not_called()

    def test_transport_failure_redacted(self):
        for fail in ('return','timeout'):
            out,err=io.StringIO(),io.StringIO()
            def wire(cmd,**kw):
                self.check_transport(STATELESS,cmd,kw)
                if 'init' in cmd: return subprocess.CompletedProcess(cmd,0,b'',b'')
                if fail=='timeout': raise subprocess.TimeoutExpired(cmd,30)
                leaked=kw['env']['GIT_CONFIG_VALUE_0'].encode()+STATELESS.encode()
                return subprocess.CompletedProcess(cmd,1,leaked,leaked)
            with patch.object(subprocess,'run',side_effect=wire),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                with self.assertRaises((Blocked,subprocess.TimeoutExpired)) as caught:
                    with gh.workspace(lambda:STATELESS) as (cwd,run):
                        run(cwd,'ls-remote','--refs',gh.URL,gh.REF)
            self.assertNotIn(STATELESS,str(caught.exception))
            self.assertNotIn(base64.b64encode(('x-access-token:'+STATELESS).encode()).decode(),str(caught.exception))
            self.assertEqual(out.getvalue()+err.getvalue(),'')

    def test_authority_precedes_credential(self):
        env=trusted(recipe.WORKFLOW)
        with patch.dict('os.environ',dict(env,FC08_OWNER_GO_SHA256='0'*64),clear=True),patch.object(recipe,'workspace') as ws:
            with self.assertRaisesRegex(Blocked,'owner approval for this exact run required'):recipe.main('execute')
            ws.assert_not_called()
        for fn,operation,ref,workflow in self.routes():
            raw=encode(dict(operation=operation,ref=ref,workflow_sha='a'*40,run_id='12',transitions=[]))
            for e in ({},trusted(workflow)):
                with patch.dict('os.environ',e,clear=True),self.assertRaises(Blocked):
                    fn(raw,sha(raw),b'','b'*64,None,None,token_provider=lambda:self.fail('credential access'))

    def routes(self):
        return [(gh.trial,'FC08-SYNTHETIC-WRITER-TRIAL',gh.REF,gh.WORKFLOW),
                (gh.publish_approved,'FC08-APPROVED-PUBLICATION',gh.PRODUCTION_REF,
                 'BeerBelgio/DataBrag/.github/workflows/fc08-publish.yml@refs/heads/main')]

    def test_both_authorized_routes_isolated(self):
        case=binding.BindingTest();case.setUp()
        informational=admission(case.raw,case.pin,case.f,case.c)
        synthetic=recipe.fixtures()['seed']
        for (fn,operation,ref,workflow),raw in zip(self.routes(),(synthetic,informational)):
            pin=sha(raw);env=trusted(workflow)
            with tempfile.TemporaryDirectory() as d:
                root=Path(d);remote=root/'sink.git';git(root,'init','--bare',str(remote))
                native=subprocess.run;pushes=[]
                def wire(cmd,**kw):
                    self.check_transport(LONG,cmd,kw)
                    if gh.URL in cmd:
                        if 'push' in cmd:
                            self.assertEqual(cmd[-2],gh.URL);self.assertTrue(cmd[-1].endswith(':'+ref))
                            self.assertFalse(any(x in cmd for x in ('--force','-f','--delete')))
                            pushes.append(1)
                        elif 'ls-remote' in cmd:self.assertEqual(cmd[-1],ref)
                        else:self.assertIn('fetch',cmd)
                        cmd=[str(remote) if x==gh.URL else x for x in cmd]
                    kw['env']=dict(kw['env'],GIT_ALLOW_PROTOCOL='file',GIT_CONFIG_COUNT='0')
                    kw['env'].pop('GIT_CONFIG_KEY_0');kw['env'].pop('GIT_CONFIG_VALUE_0')
                    return native(cmd,**kw)
                def attempt(parent=None,previous=None):
                    go=encode(dict(operation=operation,ref=ref,workflow_sha='a'*40,run_id='12',transitions=[[parent,previous,pin]]))
                    with patch.dict('os.environ',env,clear=True),patch.object(subprocess,'run',side_effect=wire):
                        return fn(go,sha(go),raw,pin,parent,previous,token_provider=lambda:LONG)
                self.assertEqual(attempt(),'UPDATED')
                tip=git(remote,'rev-parse',ref).decode().strip()
                self.assertEqual(attempt(tip,pin),'NOOP')
                self.assertEqual(git(remote,'show',tip+':snapshots/current.json'),raw)
                self.assertEqual(git(remote,'for-each-ref','--format=%(refname)').decode().splitlines(),[ref])
                self.assertEqual(len(pushes),1)


if __name__=='__main__':unittest.main()
