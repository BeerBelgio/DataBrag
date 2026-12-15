"""One-shot isolated hosted constructor diagnostic; no productive entrypoint.
Only fixed labels, booleans and HTTP status are emitted. No response persistence.
"""
import ast
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

HEAD = '8e66cbf01d06360bf3a287e42e761098d02e65cd'
TREE = '1eb16faa0ab917f06c8441326fa48ccc776f95e9'
MANIFEST_BLOB = 'e4ba90e51d086ada38c27a4d5e1e007a5ed5cd9f'
PIN = '6ac1331656d6576a99a17a92b97a9801189fdbf013a7e546ebfde9694e591b56'
CONTROL_PATH = '/repos/BeerBelgio/DataBrag/environments/recovery-databrag/variables/MC01_MILESTONE_CONTROL'
WORKFLOW = '.github/workflows/recovery-intake.yml'
SECRETS = ('GH_TOKEN', 'MC01_CONTROL_READ_TOKEN', 'MC01_RELEASES_SOURCE_READ_TOKEN')
ENV = (*SECRETS, 'MC01_MILESTONE_CONTROL_SHA256', 'MC01_RELEASES_CONTROL_SHA256', 'RECOVERY_DB_HEAD', 'RECOVERY_RUNTIME_WORKFLOW_SHA256', 'RECOVERY_RUNTIME_VERSION', 'RECOVERY_MODE')


def require(ok):
    if not ok:
        raise ValueError('diagnostic guard')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(root, *args):
    return subprocess.check_output(['/usr/bin/git', '-C', str(root), *args], stderr=subprocess.DEVNULL, timeout=20)


def verify_manifest(root):
    root = root.resolve()
    raw = (root / 'SHA256SUMS.txt').read_bytes()
    require(hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == MANIFEST_BLOB)
    seen = set()
    for line in raw.decode().splitlines():
        digest, name = line.split('  ', 1)
        p = root / name
        require(root in p.resolve().parents and p.resolve() not in seen and p.is_file() and not p.is_symlink())
        require(sha(p.read_bytes()) == digest)
        seen.add(p.resolve())
    require(len(seen) == 145)
    return 145


def verify_provider(root):
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == HEAD)
    require(git(root, 'rev-parse', 'HEAD^{tree}').decode().strip() == TREE)
    require(git(root, 'status', '--porcelain', '--untracked-files=all', '--ignored') == b'')
    return verify_manifest(root)


def binding_checks(root, e):
    return {'provider_pin': e.get('RECOVERY_DB_HEAD') == HEAD,
            'workflow_pin': e.get('RECOVERY_RUNTIME_WORKFLOW_SHA256') == sha((root / WORKFLOW).read_bytes()),
            'milestone_pin': e.get('MC01_MILESTONE_CONTROL_SHA256') == PIN,
            'legacy_release_pin_empty': e.get('MC01_RELEASES_CONTROL_SHA256') == '',
            'runtime_version': e.get('RECOVERY_RUNTIME_VERSION') == 'MC01-PROD-R2',
            'runtime_mode': e.get('RECOVERY_MODE') == 'live'}


def exact_services(root, rt, token, get):
    tree = ast.parse((root / 'mc01_prod_runtime.py').read_text())
    hosted = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'hosted')
    cls = next(n for n in ast.walk(hosted) if isinstance(n, ast.ClassDef) and n.name == 'Services')
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {'native', 'milestones', 'clock'}]
    require({n.name for n in methods} == {'native', 'milestones', 'clock'})
    node = ast.ClassDef(name='DiagnosticServices', bases=[], keywords=[], body=methods, decorator_list=[])
    namespace = dict(vars(rt), token=token, get_json=get)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(root / 'mc01_prod_runtime.py'), 'exec'), namespace)
    return namespace['DiagnosticServices']()


@contextlib.contextmanager
def guarded_http(reader, report):
    """One exact GET, with the original HTTP client and response parser."""
    original = http.client.HTTPSConnection
    class Guard(original):
        def __init__(self, host, port=None, *args, **kwargs):
            require(host == 'api.github.com' and port in (None, 443))
            super().__init__(host, port, *args, **kwargs)
        def request(self, method, url, body=None, headers=None, *, encode_chunked=False):
            require(report['request_count'] == 0 and method == 'GET' and url == CONTROL_PATH and body is None and not encode_chunked)
            require(headers is not None and headers.get('Authorization') == 'Bearer ' + reader)
            report['request_count'] += 1
            return super().request(method, url, body, headers, encode_chunked=encode_chunked)
        def getresponse(self, *args, **kwargs):
            response = super().getresponse(*args, **kwargs)
            report['http_status'] = int(response.status)
            report['retry_after_present'] = bool(response.getheader('Retry-After'))
            return response
    with patch.object(http.client, 'HTTPSConnection', Guard):
        yield


def diagnose(root, e, *, get_override=None):
    """Run exact Services.milestones and native methods with stage wrappers.
    get_override exists exclusively for local synthetic tests; CLI never uses it.
    """
    import mc01_prod_runtime as rt
    import mc01_prod_milestone as ms
    import mc01_prod_source as source
    import mc01_release_transport as release
    control, reader, central = (e.get(k, '') for k in ('MC01_CONTROL_READ_TOKEN', 'MC01_RELEASES_SOURCE_READ_TOKEN', 'GH_TOKEN'))
    report = {'status': 'FAIL_INIT', 'failure_stage': None, 'stages': {}, 'lane_constructed': False,
              'request_count': 0, 'http_status': None, 'retry_after_present': None,
              'credential_checks': {'control_present': bool(control), 'source_present': bool(reader), 'central_present': bool(central),
              'control_distinct_from_central': bool(control and central and control != central),
              'source_distinct_from_control': bool(reader and control and reader != control),
              'source_distinct_from_central': bool(reader and central and reader != central),
              'control_ascii_format': bool(re.fullmatch(r'[!-~]+', control)),
              'source_api_format': bool(re.fullmatch(r'[A-Za-z0-9_\-.]+', reader)),
              'central_api_format': bool(re.fullmatch(r'[A-Za-z0-9_\-.]+', central))}}
    active = []
    def stage(name, fn, *args, **kwargs):
        active.append(name)
        try:
            value = fn(*args, **kwargs)
        except Exception:
            report['stages'][name] = 'FAIL'
            if report['failure_stage'] is None:
                report['failure_stage'] = name
            raise
        else:
            report['stages'][name] = 'PASS'
            return value
        finally:
            active.pop()
    def wrapper(name, fn):
        return lambda *a, **k: stage(name, fn, *a, **k)
    def mapped_require(original, mapping):
        def call(ok, reason):
            if reason in mapping:
                return stage(mapping[reason], original, ok, reason)
            return original(ok, reason)
        return call
    def get(path, token):
        require(path == CONTROL_PATH and token == control)
        row = stage('CONTROL_GET', get_override or rt.get_json, path, token)
        # Fixed predicates only; raw data stays in memory. Original read_control
        # still performs its own identity, encoding, digest and schema checks.
        report['control_value_is_string'] = isinstance(row, dict) and isinstance(row.get('value'), str)
        if report['control_value_is_string']:
            report['control_digest_matches'] = sha(row['value'].encode()) == e['MC01_MILESTONE_CONTROL_SHA256']
        return row
    original_lane = ms.Lane
    original_api = source.Api
    original_schema = ms.bundle_checked
    def schema(*a, **k):
        name = 'LANE_SCHEMA' if 'LANE' in active else 'CONTROL_SCHEMA'
        return stage(name, original_schema, *a, **k)
    def api(*a, **k):
        name = 'SOURCE_API' if a and a[0] == reader else 'CENTRAL_API'
        return stage(name, original_api, *a, **k)
    try:
        with contextlib.ExitStack() as stack:
            # Guard even constructor paths: no other HTTPS requests allowed.
            stack.enter_context(guarded_http(control, report))
            for obj, name, fn in [
                (rt, 'require', mapped_require(rt.require, {'separate milestone source reader': 'SOURCE_CREDENTIAL_SEPARATION'})),
                (ms, 'require', mapped_require(ms.require, {'independent control reader': 'CONTROL_CREDENTIAL_SEPARATION', 'control identity': 'CONTROL_IDENTITY'})),
                (rt, 'canonical', wrapper('CONTROL_CANONICAL', rt.canonical)),
                (ms, 'bundle_checked', schema), (ms, 'read_control', wrapper('CONTROL_READ', ms.read_control)),
                (source, 'Api', api), (release, 'ReleaseRest', wrapper('RELEASE_REST', release.ReleaseRest)),
                (source, 'OriginalProofs', wrapper('ORIGINAL_PROOFS', source.OriginalProofs)),
                (rt, 'x2_trust', wrapper('TRUST_LOAD', rt.x2_trust)),
                (rt, 'DynamicRest', wrapper('DYNAMIC_REST', rt.DynamicRest)),
                (rt, 'runtime_args', wrapper('RUNTIME_ARGS', rt.runtime_args)),
                (ms, 'Lane', wrapper('LANE', original_lane))]:
                stack.enter_context(patch.object(obj, name, fn))
            svc = stage('EXACT_METHOD', exact_services, root, rt, central, get)
            lane = stage('MILESTONES', svc.milestones, e)
            require(isinstance(lane, original_lane))
            report['lane_constructed'] = True
        report['status'] = 'PASS_CONSTRUCTOR_ONLY'
    except Exception:
        if report['failure_stage'] is None:
            report['failure_stage'] = 'DIAGNOSTIC_GUARD'
    return report


def hosted_context(env):
    return (env.get('GITHUB_ACTIONS') == 'true' and env.get('GITHUB_REPOSITORY') == 'BeerBelgio/DataBrag'
            and env.get('GITHUB_REPOSITORY_ID') == '1471968926' and env.get('GITHUB_REF') == 'refs/heads/main'
            and env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch' and env.get('GITHUB_RUN_ATTEMPT') == '1'
            and env.get('GITHUB_ACTOR_ID') == '310602177' and env.get('GITHUB_TRIGGERING_ACTOR') == env.get('GITHUB_ACTOR')
            and bool(env.get('GITHUB_ACTOR')) and env.get('GITHUB_WORKFLOW_REF') == 'BeerBelgio/DataBrag/.github/workflows/mc01-releases-init-diagnostic.yml@refs/heads/main')


def main():
    result = {'status': 'BLOCKED', 'failure_stage': 'CLI_GUARD', 'scope': 'CONSTRUCTOR_ONLY_NO_CREDIT'}
    try:
        require(len(sys.argv) == 3 and sys.argv[1] in ('--verify', '--hosted'))
        mode, root = sys.argv[1], Path(sys.argv[2]).resolve()
        e = {k: os.environ.get(k, '') for k in ENV}
        for k in SECRETS:
            os.environ.pop(k, None)
        result['failure_stage'] = 'PROVIDER_VERIFY'
        result['provider_manifest'] = verify_provider(root)
        if mode == '--verify':
            result.update(status='PASS_PROVIDER_ONLY', failure_stage=None)
        else:
            result['failure_stage'] = 'HOSTED_CONTEXT'
            require(hosted_context(os.environ))
            result['failure_stage'] = 'INSTALLED_BINDINGS'
            result['binding_checks'] = binding_checks(root, e)
            require(all(result['binding_checks'].values()))
            result['failure_stage'] = 'DIAGNOSTIC_INTERNAL'
            sys.path.insert(0, str(root)); os.chdir(root)
            # No provider stdout/stderr can enter the job log.
            with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                result.update(diagnose(root, e))
            result['historical_secret_equivalence'] = 'NOT_PROVEN'
            result['source_api_scope'] = 'NOT_TESTED_BY_CONSTRUCTOR'
    except Exception:
        pass
    print('MC01_RELEASES_INIT_DIAGNOSTIC ' + json.dumps(result, sort_keys=True, separators=(',', ':')))
    return 0 if result['status'].startswith('PASS_') else 1


if __name__ == '__main__':
    sys.exit(main())
