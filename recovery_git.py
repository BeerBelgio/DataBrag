"""Exact-ref Git storage for the BeerBelgio recovery deployment."""
from contextlib import contextmanager
import base64
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from memory import require
from operational_snapshot import parse
from snapshot_output import _Writer
from snapshot_provider import encode, fields, sha


REPOSITORIES = {
    'BeerBelgio/DataBrag': 1471968926,
    'BeerBelgio/DiGEST': 1472046653,
    'BeerBelgio/BeerBelgio': 1432354652,
    'BeerBelgio/Digital-EcoSystem': 1478953693,
}


def verify_repository(locator, token):
    require(locator in REPOSITORIES, 'unapproved Git repository')
    headers = {'Accept':'application/vnd.github+json', 'User-Agent':'beerbelgio-recovery'}
    if token is not None:
        require(type(token) is str and re.fullmatch(r'[!-~]+', token), 'repository credential')
        headers['Authorization'] = 'Bearer ' + token
    connection = http.client.HTTPSConnection('api.github.com', timeout=20)
    try:
        connection.request('GET', '/repos/' + locator, headers=headers)
        response = connection.getresponse()
        require(response.status == 200, 'repository identity lookup failed: HTTP ' + str(response.status))
        raw = response.read(64 * 1024 + 1)
        require(len(raw) <= 64 * 1024, 'repository metadata bound')
        data = json.loads(raw)
        require(data.get('id') == REPOSITORIES[locator] and data.get('private') is False and
                data.get('default_branch') == 'main' and
                data.get('full_name', '').lower() == locator.lower(), 'repository identity drift')
    finally:
        connection.close()


@contextmanager
def github_workspace(locator, token=None, *, metadata_token=None):
    # A runner may authenticate public REST metadata without giving its
    # credential to Git for cross-repository reads. Keep writer scope separate.
    verify_repository(locator, token if metadata_token is None else metadata_token)
    url = 'https://github.com/' + locator + '.git'
    with tempfile.TemporaryDirectory(prefix='recovery-git-') as tmp:
        work = Path(tmp)
        env = dict(HOME=tmp, PATH='/usr/bin:/bin', GIT_CONFIG_NOSYSTEM='1',
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='https',
                   GIT_AUTHOR_NAME='BeerBelgio Recovery', GIT_AUTHOR_EMAIL='recovery@example.invalid',
                   GIT_COMMITTER_NAME='BeerBelgio Recovery', GIT_COMMITTER_EMAIL='recovery@example.invalid')
        if token is not None:
            require(type(token) is str and re.fullmatch(r'[!-~]+', token), 'Git credential')
            header = base64.b64encode(('x-access-token:' + token).encode()).decode()
            env.update(GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='http.' + url + '.extraHeader',
                       GIT_CONFIG_VALUE_0='Authorization: Basic ' + header)

        def git(cwd, *args, data=None):
            p = subprocess.run(['/usr/bin/git', '-C', str(cwd), '-c', 'http.followRedirects=false',
                                '-c', 'core.hooksPath=/dev/null', '-c', 'credential.helper=',
                                '-c', 'fetch.fsckObjects=true', *args], env=env, input=data,
                               capture_output=True, timeout=60)
            require(p.returncode == 0, 'Git failed or outcome uncertain; inspect ref')
            return p.stdout

        git(work, 'init', '--bare', '--template=')
        yield work, url, git


class GitFiles:
    """Compare exact tip, write a sole direct child and verify via readback."""
    def __init__(self, work, address, run, ref, paths):
        self.work, self.address, self.run = work, address, run
        self.ref = ref
        self.paths = frozenset(paths)

    def g(self, *args, data=None):
        return self.run(self.work, *args, data=data)

    def head(self):
        return _Writer(self.ref, self.run).ref(self.work, self.address)

    def read(self, commit):
        require(type(commit) is str and re.fullmatch('[a-f0-9]{40}', commit), 'exact Git commit')
        self.g('fetch', '--depth=1', '--no-tags', self.address, commit)
        rows = self.g('ls-tree', '-r', '-z', commit).split(b'\0')
        actual = set()
        for row in filter(None, rows):
            meta, path = row.decode().split('\t', 1)
            require(meta.startswith('100644 blob '), 'state file kind')
            actual.add(path)
        require(actual == self.paths, 'state file allowlist')
        out = {}
        for path in sorted(actual):
            selector = commit + ':' + path
            size = int(self.g('cat-file', '-s', selector))
            require(0 < size <= 4 * 1024 * 1024, 'state file bound')
            raw = self.g('show', selector)
            require(len(raw) == size, 'state file size')
            out[path] = raw
        return out

    def current(self):
        tip = self.head()
        if tip is None:
            return None, None
        files = self.read(tip)
        require(self.head() == tip, 'state changed during read')
        return tip, files

    def save(self, expected, files, *, before_push=None):
        tip, old = self.current()
        require(tip == expected and set(files) == self.paths, 'stale state or invalid file inventory')
        if files == old:
            if before_push:before_push()
            return tip
        self.g('read-tree', '--empty')
        for path in sorted(files):
            raw = files[path]
            require(type(raw) is bytes and 0 < len(raw) <= 4 * 1024 * 1024, 'state file bound')
            blob = self.g('hash-object', '-w', '--stdin', data=raw).decode().strip()
            self.g('update-index', '--add', '--cacheinfo', '100644,' + blob + ',' + path)
        tree = self.g('write-tree').decode().strip()
        parents = ['-p', expected] if expected else []
        child = self.g('commit-tree', tree, *parents, data=b'Operational Recovery\n').decode().strip()
        require(self.head() == expected, 'state advanced before push')
        if before_push:before_push()
        self.g('push', '--porcelain', self.address, child + ':' + self.ref)
        require(self.head() == child and self.read(child) == files and self.head() == child,
                'uncertain state update; reconcile ref')
        return child


def sealed(payload):
    return encode(dict(payload=payload, sha256=sha(encode(payload))))


def unseal(raw):
    record = parse(raw, sha(raw), limit=4 * 1024 * 1024)
    fields(record, 'payload sha256')
    require(sha(encode(record['payload'])) == record['sha256'], 'state digest')
    return record['payload']
