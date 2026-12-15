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
def guarded_http(reader, report, *, allowed=None, limit=1, key='request_count'):
    """Patch methods IN PLACE: keep the real HTTPSConnection class identity.

    No alternate host, proxy tunnel, request body, redirect or write. Each
    phase has its own token, explicit path allowlist and request budget.
    """
    cls = http.client.HTTPSConnection
    init, request, response = cls.__init__, cls.request, cls.getresponse
    allowed = allowed or (lambda path: path == CONTROL_PATH)
    def checked_init(self, host, port=None, *args, **kwargs):
        require(host == 'api.github.com' and port in (None, 443))
        init(self, host, port, *args, **kwargs)
    def checked_request(self, method, url, body=None, headers=None, *, encode_chunked=False):
        require(self.host == 'api.github.com' and self.port == 443 and not self._tunnel_host)
        require(report[key] < limit and method == 'GET' and allowed(url) and body is None and not encode_chunked)
        require(headers is not None and headers.get('Authorization') == 'Bearer ' + reader)
        report[key] += 1
        return request(self, method, url, body, headers, encode_chunked=encode_chunked)
    def checked_response(self, *args, **kwargs):
        r = response(self, *args, **kwargs)
        if key == 'request_count':
            report['http_status'] = int(r.status)
            report['retry_after_present'] = bool(r.getheader('Retry-After'))
        else:
            report['source_last_http_status'] = int(r.status)
            require(not r.getheader('Retry-After'))
        return r
    with contextlib.ExitStack() as stack:
        for name, fn in [('__init__', checked_init), ('request', checked_request), ('getresponse', checked_response)]:
            stack.enter_context(patch.object(cls, name, fn))
        yield


SOURCE_LIMIT = 1500


def source_allowed(path, registry, configs):
    if path == '/user':
        return True
    for rid, name in registry.items():
        base = '/repos/' + name
        if path == base:
            return True
        if not path.startswith(base + '/'):
            continue
        tail = path[len(base):]
        if tail == '/git/ref/heads/main':
            return True
        if re.fullmatch(r'/(?:releases|git/matching-refs/tags|tags)\?per_page=100&page=(?:[1-9]|1[0-9]|20)', tail):
            return True
        if re.fullmatch(r'/git/tags/[a-f0-9]{40}', tail):
            return True
        if configs is not None:
            c = configs[rid]
            if tail in ('/actions/workflows/' + str(c['receipt_workflow']),
                        '/actions/workflows/' + str(c['receipt_workflow']) + '/runs?per_page=1&page=1&status=success'):
                return True
            if re.fullmatch(re.escape('/contents/' + c['receipt_caller'] + '?ref=') + r'[a-f0-9]{40}', tail):
                return True
    return False


def source_probe(reader, report, configs=None):
    """Strict R2 scan twice, no seal/admission, no private payload output.

    configs=None is reserved for independent owner inventory comparison.
    Successful public GETs do NOT prove token grant scope or draft visibility.
    """
    from mc01_milestones import REGISTRY
    from mc01_milestone_native import stable_scan
    from mc01_prod_source import Api, OriginalProofs
    from mc01_candidate import pin
    report.update(source_request_count=0, source_last_http_status=None,
                  source_stage='IDENTITY', source_identity=False,
                  source_inventory_stable=False, source_workflows_checked=0,
                  source_zero_drafts=None, source_inventory_digest=None,
                  source_receipt_runs_checked=0, source_log_redirects_checked=0,
                  source_no_successful_receipt=0, source_log_probe_unavailable=0)
    derived = set()  # only exact run/job paths derived from validated native metadata
    with guarded_http(reader, report, allowed=lambda p: p in derived or source_allowed(p, REGISTRY, configs),
                      limit=SOURCE_LIMIT, key='source_request_count'):
        api = Api(reader, read_only=True, budget=SOURCE_LIMIT)
        who, _ = api.request('GET', '/user')
        require(who.get('id') == 310602177 and who.get('login', '').lower() == 'beerbelgio')
        report['source_identity'] = True
        report['source_stage'] = 'STRICT_INVENTORY'
        inv = stable_scan(api, draft_visibility=True)
        report['source_inventory_stable'] = True
        report['source_zero_drafts'] = not any(r['draft'] for v in inv['sources'].values() for r in v['releases'])
        require(report['source_zero_drafts'])  # zero window only; do not emit draft-derived digest
        if configs is not None:
            require(set(configs) == set(REGISTRY))
            report['source_stage'] = 'WORKFLOW_READBACK'
            for rid, name in sorted(REGISTRY.items()):
                c = configs[rid]; base = '/repos/' + name
                w, _ = api.request('GET', base + '/actions/workflows/' + str(c['receipt_workflow']))
                require(str(w['id']) == str(c['receipt_workflow']) and w['state'] == 'active' and w['path'] == c['receipt_caller'])
                head = inv['sources'][rid]['head']
                require(sha(OriginalProofs._blob(api, name, head, c['receipt_caller'])) == c['receipt_caller_sha256'])
                current, _ = api.request('GET', base + '/git/ref/heads/main')
                require(current['ref'] == 'refs/heads/main' and current['object']['type'] == 'commit' and current['object']['sha'] == head)
                report['source_workflows_checked'] += 1
                report['source_stage'] = 'RECEIPT_LOG_ACCESS'
                # Probe an existing successful original receipt if available.
                # Do not follow the signed log redirect or inspect log contents.
                runs, _ = api.request('GET', base + '/actions/workflows/' + str(c['receipt_workflow']) + '/runs?per_page=1&page=1&status=success')
                require(type(runs['total_count']) is int and runs['total_count'] >= 0 and type(runs['workflow_runs']) is list and len(runs['workflow_runs']) <= 1)
                report['source_receipt_runs_checked'] += 1
                if runs['total_count'] == 0:
                    require(not runs['workflow_runs'])
                    report['source_no_successful_receipt'] += 1
                else:
                    require(len(runs['workflow_runs']) == 1)
                    run = runs['workflow_runs'][0]
                    require(type(run['id']) is int and run['id'] > 0 and str(run['workflow_id']) == str(c['receipt_workflow']) and run['event'] == 'release' and run['status'] == 'completed' and run['conclusion'] == 'success' and str(run['repository']['id']) == rid)
                    jp = base + '/actions/runs/' + str(run['id']) + '/jobs?per_page=100&page=1'
                    derived.add(jp)
                    try:
                        jobs, _ = api.request('GET', jp)
                    finally:
                        derived.remove(jp)
                    require(type(jobs['total_count']) is int and 0 <= jobs['total_count'] <= 100 and len(jobs['jobs']) == jobs['total_count'])
                    selected = [j for j in jobs['jobs'] if j['name'] == c['receipt_job'] and j['conclusion'] == 'success']
                    require(len(selected) == 1 and type(selected[0]['id']) is int and selected[0]['id'] > 0 and selected[0]['run_id'] == run['id'])
                    lp = base + '/actions/jobs/' + str(selected[0]['id']) + '/logs'
                    derived.add(lp)
                    try:
                        conn = http.client.HTTPSConnection('api.github.com', timeout=20)
                        try:
                            conn.request('GET', lp, headers={'Authorization':'Bearer '+reader,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'DataBrag-FIX01'})
                            reply = conn.getresponse()
                            if reply.status in (404,410):
                                # Retention/visibility ambiguity is NOT a successful grant proof.
                                report['source_log_probe_unavailable'] += 1
                            else:
                                require(reply.status == 302 and isinstance(reply.getheader('Location'),str) and reply.getheader('Location').startswith('https://'))
                                report['source_log_redirects_checked'] += 1
                        finally:
                            conn.close()
                    finally:
                        derived.remove(lp)
                report['source_stage'] = 'WORKFLOW_READBACK'
        report['source_inventory_digest'] = pin(inv)
        report['source_stage'] = 'PASS'
    return report


def diagnose(root, e, *, get_override=None, check_source=False):
    """Run exact Services.milestones and native methods with stage wrappers.
    get_override exists exclusively for local synthetic tests; CLI never uses it.
    """
    import mc01_prod_runtime as rt
    import mc01_prod_milestone as ms
    import mc01_prod_source as source
    import mc01_release_transport as release
    import mc01_milestone_native  # preload original Api class before constructor instrumentation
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
        if check_source:
            report['status'] = 'FAIL_SOURCE_PROBE'
            stage('SOURCE_PROBE', source_probe, reader, report, lane.b['configs'])
            report['status'] = ('HOLD_SOURCE_LOG_UNAVAILABLE' if report['source_log_probe_unavailable'] else 'PASS_CONSTRUCTOR_SOURCE_READBACK')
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
    result = {'status': 'BLOCKED', 'failure_stage': 'CLI_GUARD', 'scope': 'FIX01_READ_ONLY_NO_CREDIT'}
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
                result.update(diagnose(root, e, check_source=True))
            result['historical_secret_equivalence'] = 'NOT_PROVEN'
            result['source_api_scope'] = 'READBACK_ONLY_GRANTS_OWNER_ATTESTATION_REQUIRED'
            result['positive_draft_visibility'] = 'NOT_PROVEN_ZERO_WINDOW'
    except Exception:
        pass
    print('MC01_RELEASES_INIT_DIAGNOSTIC ' + json.dumps(result, sort_keys=True, separators=(',', ':')))
    return 0 if result['status'].startswith('PASS_') else 1


if __name__ == '__main__':
    sys.exit(main())
