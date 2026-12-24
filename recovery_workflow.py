"""BeerBelgio source evidence for Recovery. Observation alone grants no credit."""
import hashlib
import json
import re
import subprocess

from memory import instant, require
from operational_snapshot import ident
from snapshot_provider import encode, fields, sha

DES = '1478953693'
OWNER = 310602177
MAIN = 'refs/heads/main'
POLICY = 'SYSTEM/ATTRIBUTION/POLICY.md'
PROBE = '.github/workflows/attribution-probe.yml'
PROBE_SCRIPT = 'scripts/probe_attribution.py'
VERIFIER = 'scripts/check_attribution.py'
DOCUMENT_CI = '.github/workflows/document-validation.yml'
SOURCE_CALLER = '.github/workflows/recovery-notification.yml'
SOURCE_CODE = '.github/workflows/recovery-source.yml'
RECEIPT_KEYS = ('scope status policy policy_sha256 event workflow_sha256 repository_id '
                'pull_request base head workflow_sha schema actor_id run_id run_attempt '
                'manifest_sha256 verifier_sha256 probe_sha256 credit_authorized')
ALLOWED_OPERATIONS = {'commit', 'release', 'pr', 'run'}
HEX = re.compile(r'[0-9a-f]{40}')
ID = re.compile(r'[1-9][0-9]{0,19}')
TAG = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}')


def registry(raw):
    config = json.loads(raw, object_pairs_hook=unique)
    fields(config, 'schema activation probe sources')
    require(config['schema'] == 'des-recovery-sources/1', 'source registry schema')
    activation = config['activation']
    fields(activation, 'commit at')
    require(HEX.fullmatch(activation['commit']), 'activation commit')
    instant(activation['at'])
    require(type(config['probe']) is int and config['probe'] > 0, 'AG03 workflow identity')
    sources = {}
    for entry in config['sources']:
        fields(entry, 'id locator project kinds pages')
        rid = entry['id']
        require(ID.fullmatch(rid) and rid not in sources and
                re.fullmatch(r'BeerBelgio/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}', entry['locator']) and
                entry['locator'] not in {s['locator'] for s in sources.values()}, 'source identity')
        ident(entry['project'])
        kinds = set(entry['kinds'])
        require(kinds <= ALLOWED_OPERATIONS and len(kinds) == len(entry['kinds']) and 'commit' in kinds and
                ('run' in kinds) == (type(entry['pages']) is int and entry['pages'] > 0) and
                ('pr' not in kinds or rid == DES), 'source operation scope')
        sources[rid] = entry
    require(DES in sources and 0 < len(sources) <= 25, 'source registry size')
    return sources, activation, config['probe']


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, 'duplicate evidence field')
        result[key] = value
    return result


def preserved_receipt(adapter, job, label='AG03_PREMERGE_RECEIPT', *, job_token=None):
    """Retrieve original log through gh; retain the receipt record only."""
    address = adapter.name
    require(re.fullmatch(r'BeerBelgio/[A-Za-z0-9_.-]+', address) and
            type(job) is int and job > 0, 'job locator')
    # The CLI inherits the pre-existing scoped GH_TOKEN. Keep diagnostics and
    # raw log bytes out of workflow output, durable state and handoff.
    command = ['gh', 'run', 'view', '--repo', address, '--job', str(job), '--log']
    child_env = None
    if job_token is not None:
        import os
        require(isinstance(job_token,str) and job_token, 'explicit original-job reader')
        command = ['gh','api','--allow-escape-sequences','--hostname','github.com','--method','GET',
                   f'repos/{address}/actions/jobs/{job}/logs']
        child_env = {'PATH':os.environ['PATH'],'GH_TOKEN':job_token,'GH_PROMPT_DISABLED':'1'}
    with subprocess.Popen(command, env=child_env,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        from threading import Timer
        timer = Timer(20, process.kill)
        timer.start()
        try:
            raw = process.stdout.read(384 * 1024 + 1)
            if len(raw) > 384 * 1024:
                process.kill()
                process.wait()
                return None
            if process.wait():
                return None
        finally:
            timer.cancel()
    prefix = label.encode('ascii') + b' '
    records = [line.partition(prefix)[2] for line in raw.splitlines() if prefix in line
               and line.partition(prefix)[2].startswith(b'{')]
    if len(records) != 1 or len(records[0]) > 4096:
        return None
    return records[0].decode('ascii')


def release_publication(adapter, row, main, events, source_record=None):
    """Independent event actor, native ID and immutable tag target, or review."""
    tag = row['tag_name']
    if not TAG.fullmatch(tag) or row['draft'] or row['prerelease'] or not row['published_at']:
        return None
    matches = []
    for event in events:
        payload = event.get('payload', {})
        pub = payload.get('release') or {}
        if event.get('type') == 'ReleaseEvent' and payload.get('action') == 'published' and pub.get('id') == row['id']:
            matches.append((event, pub))
    if len(matches) > 1:
        return None
    if matches:
        event, pub = matches[0]
        if (str(event.get('repo', {}).get('id')) != adapter.repo or event.get('actor', {}).get('id') != OWNER or
                not ID.fullmatch(str(event['id'])) or
                any(pub.get(key) != row.get(key) for key in ('tag_name', 'published_at', 'draft', 'prerelease'))):
            return None
        original = pub.get('target_commitish')
    else:
        original = None
    ref = adapter.get(adapter.base + '/git/ref/tags/' + tag).body
    if ref.get('ref') != 'refs/tags/' + tag:
        return None
    obj = ref['object']
    if obj['type'] == 'tag' and HEX.fullmatch(obj['sha']):
        annotated = adapter.get(adapter.base + '/git/tags/' + obj['sha']).body
        if annotated.get('sha') != obj['sha'] or annotated.get('tag') != tag:
            return None
        obj = annotated['object']
    target = obj['sha']
    if obj['type'] != 'commit' or not HEX.fullmatch(target) or not reaches(adapter, target, main):
        return None
    proof = dict(repository=adapter.repo, actor=OWNER, release=row['id'],
                 tag=tag, target=target, at=row['published_at'])
    if original and HEX.fullmatch(original) and original != target:
        return None
    # GitHub can ignore target_commitish if a tag already exists. The native
    # release run's head SHA and receipt bind the tag as it was at publication.
    observed = source_record(row, target) if source_record else None
    if not observed:
        return None
    if matches:
        proof['event'] = str(event['id'])
    return dict(proof, source=observed)


def reaches(adapter, expected, main):
    if expected == main:
        return True
    details = adapter.get(adapter.base + '/compare/' + expected + '...' + main, per_page=1, page=1).body
    return (details.get('base_commit', {}).get('sha') == expected and
            details.get('merge_base_commit', {}).get('sha') == expected and
            details.get('status') == 'ahead' and details.get('behind_by') == 0)


def collaboration(pr, declared=None):
    """Describe provenance independently from the decision to adopt a metric."""
    author = (pr.get('user') or {}).get('id')
    merger = (pr.get('merged_by') or {}).get('id')
    home = (pr.get('base', {}).get('repo') or {}).get('id')
    fork = (pr.get('head', {}).get('repo') or {}).get('id')
    integrated = merger == OWNER and pr.get('merged') is True
    if not author or not home or not fork:
        execution = 'AMBIGUOUS'
    elif declared == 'OWNER_DELEGATED' and author == OWNER and home == fork:
        execution = 'DELEGATED'
    elif declared == 'OWNER' and author == OWNER and home == fork:
        execution = 'OWNER'
    elif author != OWNER and home != fork:
        # A PR identifies the external contributor, not every executor.
        execution = 'EXTERNAL'
    else:
        execution = 'AMBIGUOUS'
    return dict(execution=execution, accepted_by_owner=integrated)


def observed_job(run, job):
    """Keep the qualified GitHub fields even after run and job retention."""
    return dict(run=run['id'], workflow=run['path'], event=run['event'],
                attempt=run['run_attempt'], head=run['head_sha'],
                job=job['id'], result=job['conclusion'],
                started_at=job['started_at'], completed_at=job['completed_at'])


def merge_qualification(pr, commit, receipt, run, job, ci, *, activation, main, reaches_main, read_blob):
    """Reconcile original AG03 evidence against independent REST and Git objects."""
    fields(receipt, RECEIPT_KEYS)
    native, number = pr['id'], pr['number']
    base, head, merged = receipt['base'], receipt['head'], pr['merge_commit_sha']
    if not all(HEX.fullmatch(value) for value in (base, head, merged, main)):
        return None
    merge_time = instant(pr['merged_at'])
    verified = commit.get('commit', {}).get('verification', {})
    if not (
        activation['commit'] != merged and reaches_main(activation['commit'], base) and
        reaches_main(merged, main) and pr['merged'] is True and pr['draft'] is False
        and pr['base']['ref'] == 'main' and pr['head']['sha'] == head
        and pr['base']['repo']['id'] == pr['head']['repo']['id'] == int(DES)
        and pr['merged_by']['id'] == pr['user']['id'] == OWNER
        and commit['sha'] == merged and [p['sha'] for p in commit['parents']] == [base, head]
        and verified.get('verified') is True and verified.get('reason') == 'valid'
        and (commit.get('committer') or {}).get('login') == 'web-flow'
        and receipt['repository_id'] == int(DES) and receipt['pull_request'] == number
        and receipt['scope'] == 'AG03_PREMERGE_EVIDENCE_V1'
        and receipt['status'] == 'PASS' and receipt['policy'] == 'DES_ATTRIBUTION_1_0'
        and receipt['schema'] == 'DES_ATTRIBUTION_V1'
        and receipt['actor_id'] == OWNER and receipt['credit_authorized'] is False
        and receipt['workflow_sha'] == base
        and run['id'] == receipt['run_id'] == job['run_id']
        and receipt['run_attempt'] == run['run_attempt'] == 1
        and run['path'] == PROBE and run['event'] == receipt['event']
        and run['event'] in ('pull_request_target', 'workflow_dispatch')
        and run['head_sha'] == job['head_sha'] == (head if run['event'] == 'pull_request_target' else base)
        and run['actor']['id'] == run['triggering_actor']['id'] == OWNER
        and run['conclusion'] == job['conclusion'] == 'success' and job['name'] == 'probe'
        and instant(activation['at']) < instant(run['run_started_at']) <= instant(job['started_at'])
        <= instant(job['completed_at']) < merge_time
    ):
        return None
    document_jobs = [(c, j) for c in ci
                     if c['path'] == DOCUMENT_CI and c['head_sha'] == head
                     and c['event'] == 'pull_request' and c['conclusion'] == 'success' and c['run_attempt'] == 1
                     for j in c['jobs']
                     if instant(activation['at']) < instant(j['started_at']) <= instant(j['completed_at']) < merge_time
                     and j['name'] == 'validate' and j['conclusion'] == 'success' and j['head_sha'] == head
                     and j['run_id'] == c['id']]
    if not document_jobs:
        return None
    document_run, document_job = min(document_jobs, key=lambda pair: (pair[0]['id'], pair[1]['id']))
    files = {'policy': (base, POLICY), 'workflow': (base, PROBE), 'probe': (base, PROBE_SCRIPT),
             'verifier': (base, VERIFIER),
             'manifest': (head, f'SYSTEM/ATTRIBUTION/mandates/pr-{number}.json')}
    material = {key: read_blob(*path) for key, path in files.items()}
    if any(v is None or hashlib.sha256(v).hexdigest() != receipt[key + '_sha256'] for key, v in material.items()):
        return None
    declaration = json.loads(material['manifest'], object_pairs_hook=unique)
    role = declaration.get('executor_role')
    legal = {('OWNER', ('BeerBelgio',), 'NONE_DECLARED'),
             ('OWNER_DELEGATED', ('Codex',), 'NONE_DECLARED'),
             ('OWNER_DELEGATED', ('Echo',), 'NONE_DECLARED'),
             ('OWNER_DELEGATED', ('Codex', 'Echo'), 'INTERNAL')}
    if (declaration.get('repository_id') != int(DES) or declaration.get('pull_request') != number or
            (role, tuple(declaration.get('executors', [])), declaration.get('collaboration')) not in legal):
        return None
    return dict(repository=DES, pr=native, number=number, merge=merged, base=base, head=head,
                actor=OWNER, execution=role, run=run['id'], job=job['id'], at=pr['merged_at'],
                probe=dict(observed_job(run, job), run_started_at=run['run_started_at']),
                document_ci=observed_job(document_run, document_job))


def provenance_record(repo, row, pr, merge):
    """Stable public-minimal signal. No contributor accounts, messages or counts."""
    if (str((pr.get('base', {}).get('repo') or {}).get('id')) != repo or
            pr.get('base', {}).get('ref') != 'main' or pr.get('id') != row.get('id') or
            pr.get('number') != row.get('number') or not pr.get('merged_at') or
            pr['merged_at'] != row.get('merged_at') or pr['head']['sha'] != row['head']['sha'] or
            pr.get('merge_commit_sha') != merge):
        return None
    provenance = collaboration(pr)
    return dict(repository=repo, pr=str(pr['id']), number=pr['number'], head=pr['head']['sha'],
                merge=merge, **provenance)


def qualitative_projects(projects, records, sources):
    """Use the already supported project signal. Ambiguity never lights a nucleus."""
    active = {sources[r['repository']]['project'] for r in records
              if r['execution'] in ('EXTERNAL', 'MIXED') and r['accepted_by_owner']}
    return [dict(p, collaboration=True) if p['id'] in active else p for p in projects]


class GitHubProofs:
    """Bounded independent reads. The notice is only a locator."""
    def __init__(self, sources, activation, probe_id, read_blob, *, pin=None, read_receipt=preserved_receipt, merge_pin=None, merge_exclusions=None, merge_boundary_pin=None):
        self.sources = sources
        self.activation = activation
        self.probe_id = probe_id
        self.read_blob = read_blob
        self.pin = pin
        # Separate DES-only trust from the older central publication and X2
        # pins. No change to release_run or the historical verifier.
        self.merge_pin = merge_pin
        self.merge_exclusions = merge_exclusions or {}
        self.merge_boundary_pin = merge_boundary_pin
        self.read_receipt = read_receipt
        self._events = {}

    def publication(self, adapter, row, main):
        if adapter.repo not in self._events:
            # GitHub keeps a bounded activity feed. Missing evidence is review.
            self._events[adapter.repo] = adapter.pages(adapter.base + '/events')[0]
        return release_publication(adapter, row, main, self._events[adapter.repo],
                                   lambda row, target: self.release_run(adapter, row, target))

    def release_run(self, adapter, row, target):
        if not self.pin:
            return None
        rows = adapter.get(adapter.base + '/actions/runs', head_sha=target, event='release',
                           per_page=20, page=1).body
        if rows['total_count'] != len(rows['workflow_runs']):
            return None
        candidates = rows['workflow_runs']
        matches = []
        prefix = 'BeerBelgio/Digital-EcoSystem/' + SOURCE_CODE + '@'
        for run in candidates:
            refs = run.get('referenced_workflows') or []
            if not (run['path'] == SOURCE_CALLER and run['event'] == 'release' and
                    run['head_sha'] == target and run['run_attempt'] == 1 and
                    run['repository']['id'] == run['head_repository']['id'] == int(adapter.repo) and
                    run['actor']['id'] == run['triggering_actor']['id'] == OWNER and
                    instant(run['created_at']) >= instant(row['published_at']) and
                    len(refs) == 1 and refs[0]['path'].startswith(prefix) and
                    HEX.fullmatch(refs[0]['sha'])):
                continue
            if refs[0]['sha'] != self.pin and (
                    adapter.repo != DES or not self.read_blob(refs[0]['sha'], SOURCE_CODE) or
                    self.read_blob(refs[0]['sha'], SOURCE_CODE) != self.read_blob(self.pin, SOURCE_CODE)):
                continue
            jobs = [job for job in self.jobs(adapter, run)
                    if job['head_sha'] == target and job['run_id'] == run['id'] and
                    job['conclusion'] == 'success' and job['name'].endswith('Record original release event')]
            if len(jobs) != 1:
                continue
            original = self.read_receipt(adapter, jobs[0]['id'], 'DES_RECOVERY_RELEASE')
            if original is None:
                continue
            receipt = json.loads(original, object_pairs_hook=unique)
            expected = dict(repository=adapter.repo, actor=OWNER, release=row['id'], tag=row['tag_name'],
                            target=target, at=row['published_at'], run=run['id'])
            if receipt == expected:
                matches.append(dict(run=run['id'], job=jobs[0]['id'], receipt=original,
                                    github=observed_job(run, jobs[0]),
                                    run_created_at=run['created_at'], reusable_sha=refs[0]['sha']))
        return matches[0] if len(matches) == 1 else None

    def pull(self, adapter, row, main, *, personal=None):
        pr = adapter.get(adapter.base + '/pulls/' + str(row['number'])).body
        merged = row['merge_commit_sha']
        if not isinstance(merged, str) or not HEX.fullmatch(merged):
            return None, None
        record = provenance_record(adapter.repo, row, pr, merged)
        if not record or not reaches(adapter, merged, main):
            return None, None
        if personal and record['execution'] == 'EXTERNAL':
            commits = adapter.pages(adapter.base + '/pulls/' + str(row['number']) + '/commits',
                                   key='sha')[0]
            if (len(commits) == pr.get('commits') and commits and commits[-1]['sha'] == record['head']
                    and any(personal(commit) for commit in commits)):
                record['execution'] = 'MIXED'
        return pr, record

    @staticmethod
    def jobs(adapter, run):
        return adapter.pages(adapter.base + f"/actions/runs/{run['id']}/attempts/1/jobs",
                             envelope='jobs')[0]

    def merge(self, adapter, pr, main):
        if adapter.repo != DES or not pr.get('merged_by') or pr['merged_by']['id'] != OWNER:
            return None
        merged = pr['merge_commit_sha']
        commit = adapter.get(adapter.base + '/commits/' + merged).body
        parents = [p['sha'] for p in commit['parents']]
        if len(parents) != 2 or parents[1] != pr['head']['sha']:
            return None
        base, head = parents
        if self.merge_pin and pr['base']['sha'] != base:
            return None
        route = adapter.base + f'/actions/workflows/{self.probe_id}/runs'
        if self.merge_boundary_pin:
            # Productive ordinary MERGES: stable complete inventory for the
            # two exact native heads, never "latest 30" across the repository.
            def runs():
                result = {}
                for ref in (head, base):
                    values, _ = adapter.pages(route, envelope='workflow_runs', head_sha=ref)
                    require(all(x['head_sha']==ref and x['id'] not in result for x in values),
                            'DES probe inventory drift')
                    result.update({x['id']:x for x in values})
                return [result[k] for k in sorted(result)]
            selected = adapter.stable(runs)
        else:
            # BoundAdapter already supplies the exact inventory for COMMITS.
            selected = adapter.get(route, per_page=30, page=1).body['workflow_runs']
        probes = [r for r in selected if
                  r['event'] in ('pull_request_target', 'workflow_dispatch') and
                  r['head_sha'] == (head if r['event'] == 'pull_request_target' else base) and
                  r['run_attempt'] == 1 and r['conclusion'] == 'success' and
                  (r.get('repository') or {}).get('id') == int(DES) and
                  instant(self.activation['at']) < instant(r['run_started_at']) < instant(pr['merged_at'])]
        if len(probes) > 4:
            return None
        cis = None
        for run in probes:
            jobs = [j for j in self.jobs(adapter, run) if j['name'] == 'probe' and j['conclusion'] == 'success']
            if len(jobs) != 1:
                continue
            original = self.read_receipt(adapter, jobs[0]['id'])
            if original is None:
                continue
            receipt = json.loads(original, object_pairs_hook=unique)
            if receipt.get('pull_request') != pr['number'] or receipt.get('head') != head:
                continue
            if cis is None:
                route = adapter.base + '/actions/runs'
                if self.merge_boundary_pin:
                    runs = adapter.stable(lambda:adapter.pages(route,envelope='workflow_runs',head_sha=head)[0])
                    require(all(x['head_sha']==head for x in runs),'DES CI inventory drift')
                else:
                    runs = adapter.get(route, head_sha=head, per_page=30, page=1).body['workflow_runs']
                cis = [dict(r, jobs=self.jobs(adapter, r)) for r in runs if
                       r['path'] == DOCUMENT_CI and r['head_sha'] == head and r['run_attempt'] == 1 and
                       r['conclusion'] == 'success' and (r.get('repository') or {}).get('id') == int(DES)]
            trusted = self.merge_pin or self.pin
            if trusted:
                for path in (POLICY, PROBE, PROBE_SCRIPT, VERIFIER, DOCUMENT_CI):
                    raw = self.read_blob(trusted, path)
                    if raw is None or self.read_blob(base, path) != raw:
                        return None
                    if (self.merge_pin or path == DOCUMENT_CI) and self.read_blob(head, path) != raw:
                        return None
            decision = merge_qualification(pr, commit, receipt, run, jobs[0], cis,
                                           activation=self.activation, main=main, read_blob=self.read_blob,
                                           reaches_main=lambda sha, tip: reaches(adapter, sha, tip))
            if decision:
                # The receipt line is the original from the verified job, not a
                # self-issued replacement. Other raw log lines are discarded.
                return dict(merge=decision, receipt=original)
        return None
