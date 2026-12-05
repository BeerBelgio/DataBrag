"""First approved FC08 publication only. No acquisition or scheduler."""
import base64
import binascii
from contextlib import contextmanager
import hmac
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from fc08_github_writer import URL, REF as SYNTHETIC_REF, _informational, publish_approved
from memory import require
from operational_snapshot import _semantic
from snapshot_output import REF, _Writer
from snapshot_provider import encode, sha

WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/fc08-publish.yml@refs/heads/main'
CANDIDATE_PIN = 'c03474f2111219fc9a6cf46559047a09f50aaaf38af7ad8b8638cfa70c5ef079'
CANDIDATE_SIZE = 5786
SYNTHETIC_TIP = '7d74dc52edd7c5c5719ee624316127914845bb0d'


def decision(env):
    head = env.get('GITHUB_SHA', '')
    run = env.get('GITHUB_RUN_ID', '')
    require(env.get('GITHUB_REPOSITORY') == 'BeerBelgio/DataBrag'
            and env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and env.get('GITHUB_REF') == 'refs/heads/main'
            and env.get('GITHUB_RUN_ATTEMPT') == '1'
            and env.get('GITHUB_WORKFLOW_REF') == WORKFLOW
            and env.get('GITHUB_WORKFLOW_SHA') == head
            and env.get('GITHUB_ACTOR') == 'BeerBelgio'
            and env.get('GITHUB_TRIGGERING_ACTOR') == 'BeerBelgio'
            and re.fullmatch('[a-f0-9]{40}', head)
            and re.fullmatch('[1-9][0-9]*', run), 'trusted owner main dispatch required')
    return encode(dict(operation='FC08-APPROVED-PUBLICATION', workflow_sha=head,
                       run_id=run, ref=REF, transitions=[[None, None, CANDIDATE_PIN]]))


def candidate(payload):
    require(type(payload) is str and len(payload) == 4*((CANDIDATE_SIZE+2)//3),
            'candidate transport size')
    try:
        raw = base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('candidate transport rejected') from None
    require(base64.b64encode(raw).decode('ascii') == payload
            and len(raw) == CANDIDATE_SIZE and sha(raw) == CANDIDATE_PIN, 'exact candidate required')
    _informational(raw, CANDIDATE_PIN)
    return raw


@contextmanager
def public_workspace():
    """Unauthenticated, read-only remote inspection; no inherited secret or Git config."""
    with tempfile.TemporaryDirectory(prefix='fc08-public-check-') as td:
        work = Path(td)
        env = {'HOME': td, 'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_TERMINAL_PROMPT': '0',
               'GIT_ALLOW_PROTOCOL': 'https'}
        def run(cwd, *args, data=None):
            require(args[0] in ('init', 'ls-remote', 'fetch', 'ls-tree', 'show', 'rev-list'),
                    'read-only inspection')
            cmd = ['/usr/bin/git', '-c', 'http.followRedirects=false',
                   '-c', 'core.hooksPath=/dev/null', '-c', 'credential.helper=',
                   '-C', str(cwd), *args]
            p = subprocess.run(cmd, input=data, env=env, capture_output=True, timeout=30)
            require(p.returncode == 0, 'public inspection failed')
            return p.stdout
        run(work, 'init', '--bare', '--template=')
        yield work, run


def inspect(head, *, published=False):
    with public_workspace() as (work, run):
        require(_Writer('refs/heads/main', run).ref(work, URL) == head, 'main drift')
        require(_Writer(SYNTHETIC_REF, run).ref(work, URL) == SYNTHETIC_TIP, 'synthetic ref drift')
        writer = _Writer(REF, run, _informational, _semantic)
        tip = writer.ref(work, URL)
        if not published:
            require(tip is None, 'production ref already exists')
            return
        require(type(tip) is str and re.fullmatch('[a-f0-9]{40}', tip), 'missing production ref')
        raw, _ = writer.read(work, URL, tip, CANDIDATE_PIN)
        require(len(raw) == CANDIDATE_SIZE, 'readback size')
        require(run(work, 'rev-list', '--parents', '-n', '1', tip).decode().split() == [tip],
                'not a root commit')
        # The existing writer checks the leaf allowlist; additionally reject empty extra trees.
        root = run(work, 'ls-tree', tip).decode().splitlines()
        require(len(root) == 1 and re.fullmatch(r'040000 tree [a-f0-9]{40}\tsnapshots', root[0]),
                'root tree allowlist')
        subtree = run(work, 'ls-tree', tip + ':snapshots').decode().splitlines()
        require(len(subtree) == 1 and re.fullmatch(r'100644 blob [a-f0-9]{40}\tcurrent.json', subtree[0]),
                'snapshot tree allowlist')
        require(writer.ref(work, URL) == tip, 'postcheck ref drift')
        return dict(commit=tip, ref=REF, sha256=CANDIDATE_PIN, size=CANDIDATE_SIZE,
                    parent_count=0, tree='snapshots/current.json', main=head,
                    synthetic_tip=SYNTHETIC_TIP)


def execute(env, token_provider):
    raw = decision(env)
    owner_pin = env.get('FC08_PUBLICATION_GO_SHA256', '')
    require(hmac.compare_digest(owner_pin, sha(raw)), 'independent owner pin required')
    payload = candidate(env.get('FC08_PUBLICATION_PAYLOAD_B64', ''))
    inspect(env['GITHUB_SHA'])
    result = publish_approved(raw, owner_pin, payload, CANDIDATE_PIN, None, None,
                              token_provider=token_provider)
    require(result == 'UPDATED', 'first publication not updated')
    return result


def main(mode):
    raw = decision(os.environ)
    if mode == 'plan':
        inspect(os.environ['GITHUB_SHA'])
        print(raw.decode().strip())
        print('SHA-256', sha(raw))
    elif mode == 'execute':
        print(execute(os.environ, lambda: os.environ['FC08_JOB_TOKEN']))
    elif mode == 'postcheck':
        print(encode(inspect(os.environ['GITHUB_SHA'], published=True)).decode().strip())
    else:
        raise ValueError('unknown mode')


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception:
        # Never render an exception, candidate, credential, or subprocess output.
        print('FC08 STOP: inspect state read-only; do not retry.', file=sys.stderr)
        raise SystemExit(1) from None
