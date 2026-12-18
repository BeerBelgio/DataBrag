"""One transition only. All GitHub requests use GET. No secrets or issuer."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

from mc01_candidate import encode, pin, require, utc
from mc01_recovery import STATE, SNAPSHOT
import mc01_prod_runtime as rt
import mc01_prod_milestone as ms
from patrimony import checkpoint as cp

DB, DG, DES = 'DataBrag', 'DiGEST', 'Digital-EcoSystem'
REV = {
  "DataBrag": {
    "head": "0438940614791ca45b7ca3f7fd15be1f9a8a0ddf",
    "tree": "790e98b529929c5d3ffc43e02d2395c635b935c0",
    "base": "e18ea91be5eff3f36d02e5101d0472c06cd87308",
    "pr": 40,
    "run": 50307165185
  },
  "DiGEST": {
    "head": "c0b071b86193ed6e9d844964ba1e7be8f1117d5b",
    "tree": "b70efb752d7dc8e467fdae2af140f1e42e573706",
    "base": "e5f9cff0928a41c26305ecf88bdb97c08ed06488",
    "pr": 32,
    "run": 50307601231
  },
  "Digital-EcoSystem": {
    "head": "97a27d2620bbd2f788b5ebb3044a47e7effed5fb",
    "tree": "af6625f39b1e7a2b13660a6c774268cdbeb531f9",
    "base": "7e1d5243549ae7629c84690bd4bd46b6e8260c79",
    "pr": 31,
    "run": 50309288895
  }
}
SOURCES = {
  "1366402920": "beerbelgio.github.io",
  "1383674086": "index-html",
  "1427040556": "b4-m4l",
  "1432354652": "BeerBelgio",
  "1456893713": "email-signatures",
  "1471968926": "DataBrag",
  "1472046653": "DiGEST",
  "1478953693": "Digital-EcoSystem"
}
STORAGE = '2c7daaff3496d46446d65b8d7ca102ee0ea18ba9'
OUTPUT = '0075c8253e557e985444188056eb96b403b67b0f'
RENDER = '0c12e7d5a4672607a81df1c0f86baef041929f68'
PROFILE = '5cd512ca0937b19c39e1dbd4b839d91e38e67c55'
SVG = 'fec7cbc8c95250f77ad5113bd1f1bf0e13aaf1b1cd3c336cece90c9fddf3643f'
WF = 'def15bec0f676c68db627302d8260332bd6562e029c736709893fe09d1de0898'
OLD_WF = 'ddc68a0eeb334f61bb075579e581cbeaa1e3bb312e856ad39f99c4c4d874d162'
RUNTIME, MILE = 'MC01_RUNTIME_CONTROL', 'MC01_MILESTONE_CONTROL'
OWNER_CONTROL = 'MC01_OWNER_PUBLICATION_CONTROL'
ENV = 'recovery-databrag'


def get(repo, path, raw=False):
    args = ['gh', 'api', '--hostname', 'github.com', '--method', 'GET']
    if raw:
        args += ['-H', 'Accept: application/vnd.github.raw+json']
    p = subprocess.run(args + ['repos/BeerBelgio/' + repo + '/' + path],
                       capture_output=True, timeout=40, stdin=subprocess.DEVNULL)
    require(p.returncode == 0, 'read unavailable')
    return p.stdout if raw else json.loads(p.stdout)


def ref(repo, branch='main'):
    return get(repo, 'git/ref/heads/' + branch)['object']['sha']


def blob(repo, path, sha):
    return get(repo, 'contents/' + path + '?ref=' + sha, True)


def checked_refs():
    for repo, branch, expected in ((DB, 'storage', STORAGE), (DB, 'snapshot-output', OUTPUT),
                                    (DG, 'recovery-shadow', RENDER), ('BeerBelgio', 'main', PROFILE)):
        require(ref(repo, branch) == expected, 'baseline moved')


def targets(after):
    result = {}
    for repo, rev in REV.items():
        pr = get(repo, 'pulls/' + str(rev['pr']))
        require(pr['head']['sha'] == rev['head'] and pr['base']['ref'] == 'main'
                and pr['head']['repo']['id'] == pr['base']['repo']['id'], 'unexpected head')
        ci = get(repo, 'actions/runs/' + str(rev['run']))
        require(ci['head_sha'] == rev['head'] and ci['conclusion'] == 'success'
                and ci['run_attempt'] == 1, 'candidate CI')
        merged = after and repo in (DB, DG)
        if merged:
            require(pr['merged'] and pr['merged_by']['id'] == 310602177
                    and ref(repo) == pr['merge_commit_sha'], 'owner merge required')
            commit = get(repo, 'git/commits/' + pr['merge_commit_sha'])
            require(commit['verification']['verified'] and
                    [x['sha'] for x in commit['parents']] == [rev['base'], rev['head']],
                    'merge ancestry or signature')
        else:
            require(pr['state'] == 'open' and not pr['merged'] and pr['base']['sha'] == rev['base']
                    and ref(repo) == rev['base'], 'open PR baseline')
            commit = get(repo, 'git/commits/' + rev['head'])
        require(commit['tree']['sha'] == rev['tree'], 'reviewed tree mismatch')
        result[repo] = commit['sha']
    return result


def read_public():
    files = {path: blob(DB, path, STORAGE) for path in (STATE, SNAPSHOT)}
    require(files[SNAPSHOT] == blob(DB, SNAPSHOT, OUTPUT), 'pending output')
    receipt = json.loads(blob(DG, 'processed.json', RENDER))
    garden = receipt['payload']
    require(receipt['sha256'] == pin(garden) and garden['source'] == STORAGE
            and garden['snapshot'] == rt.sha(files[SNAPSHOT])
            and garden['receipt_pin'] == pin(garden['receipt'])
            and garden['receipt']['processed']['commit'] == STORAGE
            and garden['receipt']['processed']['snapshot_sha256'] == garden['snapshot']
            and garden['svg_pin'] == garden['receipt']['svg_sha256'] == SVG
            and rt.sha(blob(DG, 'spatophillium.svg', RENDER)) == SVG
            and rt.sha(blob('BeerBelgio', 'assets/development-garden.svg', PROFILE)) == SVG,
            'Garden drift')
    return files


def baseline(files):
    core = rt.consumer_state(files)
    require(core['public_head'] == OUTPUT and rt.sha(files[STATE]) ==
            '8ef0efc08cab144fd4103711c05b9408ad17310af37308ea0f795ef2d6f6a328',
            'changed checkpoint')
    base, state = ms.compatibility(files)
    lane = rt.read_runtime(files)[3][-1]['lanes']['COMMITS']
    old = state['history'][-1]
    require(old['candidate'] == REV[DB]['base'] and old['workflow'] == OLD_WF
            and old['generation'] == lane['generation'] == 9
            and old['status'] == 'ENABLED' and not lane['revoked']
            and set(old['configs']) == set(SOURCES) and cp.KEY not in state,
            'unexpected control generation')
    journal = state['journal']
    require(not journal['conflicts'] and all(i['resolution'] and
            (i['resolution']['status'] != 'PUBLISHED' or k in state['adopted'])
            for k, i in journal['intents'].items()), 'unresolved intent')
    return core, base, state, lane


def milestone(files, target, at):
    core, base, state, _ = baseline(files)
    old = state['history'][-1]
    require(ms.active(old, at) and rt.sha(Path(rt.WF).read_bytes()) == WF, 'window or workflow')
    nxt = deepcopy(old)
    nxt.update(previous=pin(old), generation=old['generation']+1, candidate=target, workflow=WF)
    for cfg in nxt['configs'].values():
        cfg['workflow_sha'] = target
    runtime = dict(candidate_head=target, workflow_pin=WF, isolated_root=rt.ISO_ROOT)
    def admit(bundle, current):
        lane = ms.Lane(bundle, pin(bundle), lambda: pin(bundle), None, None, runtime, None)
        return lane.admit(base, current, at)
    try:
        admit(old, state)
    except ValueError:
        pass
    else:
        raise ValueError('old revision accepted')
    result = admit(nxt, state)
    require(result == dict(state, history=state['history']+[nxt])
            and admit(nxt, result) == result, 'control change or replay')
    for census in (False, True):
        if census:
            data = json.loads(Path('patrimony/r3-aggregate.json').read_bytes())
            result[cp.KEY] = cp.select(None, data, at)
        candidate = ms.pack(base, result)
        require(rt.consumer_state(candidate) == core and candidate[SNAPSHOT] == files[SNAPSHOT],
                'legacy or credit drift')
    return nxt


def runtime_control(original, lane, target):
    prev = original['enrollment']
    require(pin(prev) == lane['config'] and prev['generation'] == lane['generation']
            and prev['candidate'] == REV[DB]['base'] and prev['workflow'] == OLD_WF,
            'unrelated COMMITS control')
    nxt = dict(prev, previous=pin(prev), generation=prev['generation']+1,
               candidate=target, workflow=WF)
    rt.check_rebind(prev, nxt, lane)
    out = dict(original, schema='mc01-runtime-control/2', candidate=target, workflow=WF,
               enrollment=nxt, technical_rebind=prev)
    rt.control_checked(out, pin(out), dict(RECOVERY_DB_HEAD=target, RECOVERY_RUNTIME_WORKFLOW_SHA256=WF))
    return out


def rows(old, new, db, dg):
    result = []
    def add(repo, name, before, after, env=None):
        require(before != after, 'unchanged target')
        result.append(dict(repo=repo, name=name, environment=env, before=before, after=after))
    for name in (RUNTIME, MILE):
        add(DB, name, encode(old[name]).decode(), encode(new[name]).decode(), ENV)
        add(DB, name+'_SHA256', pin(old[name]), pin(new[name]))
    for repo in SOURCES.values():
        add(repo, 'MC01_MILESTONE_PROVIDER_HEAD', REV[DB]['base'], db)
    add(DG, 'RECOVERY_DB_HEAD', REV[DB]['base'], db)
    add(DG, 'RECOVERY_DG_HEAD', REV[DG]['base'], dg)
    add(DB, 'RECOVERY_RUNTIME_WORKFLOW_SHA256', OLD_WF, WF)
    add(DB, 'RECOVERY_DB_HEAD', REV[DB]['base'], db)
    require(len({(v['repo'], v['name']) for v in result}) == len(result) == 16,
            'rebind inventory')
    return result


def var(repo, name, environment=None):
    prefix = 'environments/'+environment if environment else 'actions'
    return get(repo, prefix+'/variables/'+name)['value']


def owner_plan(files, heads, nxt, at):
    # Never read owner controls in public Actions. No credential values requested.
    require(not os.environ.get('GITHUB_ACTIONS'), 'use a private owner workspace')
    core, _, state, lane = baseline(files)
    old = {}
    for name in (RUNTIME, MILE, OWNER_CONTROL):
        old[name] = rt.canonical(var(DB, name, ENV).encode(), var(DB, name+'_SHA256'))
    require(old[MILE] == state['history'][-1] and old[OWNER_CONTROL] ==
            state['owner_publications']['history'][-1], 'control drift')
    rt.control_checked(old[RUNTIME], pin(old[RUNTIME]), dict(
        RECOVERY_DB_HEAD=REV[DB]['base'], RECOVERY_RUNTIME_WORKFLOW_SHA256=OLD_WF))
    updated = runtime_control(old[RUNTIME], lane, heads[DB])
    cfg = updated['enrollment']
    require(utc(cfg['start']) <= utc(at) < utc(cfg['expires']), 'expired COMMITS')
    rt.enrollment(cfg, pin(cfg), core, 'COMMITS', at, lane, candidate_head=heads[DB],
                  workflow_pin=WF, trust_pin=pin(rt.x2_trust()), isolated_root=rt.ISO_ROOT)
    plan = rows(old, {RUNTIME:updated, MILE:nxt}, heads[DB], heads[DG])
    for row in plan:
        require(var(row['repo'], row['name'], row['environment']) == row['before'], 'variable drift')
    return plan


def run():
    args = sys.argv[1:]
    require(args in ([], ['--owner-check'], ['--after-owner-merges']), 'unknown mode')
    after = args == ['--after-owner-merges']
    checked_refs()
    heads = targets(after)
    files = read_public()
    at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    nxt = milestone(files, heads[DB], at)
    print('MILESTONE_REPLAY_PASS generation=9->10 sources=8 credit_delta=0 snapshot=unchanged')
    for rid, cfg in nxt['configs'].items():
        repo = SOURCES[rid]
        require(rt.sha(blob(repo, cfg['receipt_caller'], ref(repo))) == cfg['receipt_caller_sha256'],
                'caller mismatch')
        require(rt.sha(blob(DES, cfg['receipt_reusable'], cfg['receipt_ref'])) == cfg['receipt_verifier'],
                'reusable mismatch')
    print('RECEIPTS_PASS callers=8')
    if args:
        plan = owner_plan(files, heads, nxt, at)
        require(targets(after) == heads, 'heads moved')
        checked_refs()
        print('OWNER_READBACK_PASS rows=16 mode=' + ('merged' if after else 'preview'))
        print('Ordered changes, excluding relay pause and activation')
        for row in plan:
            print(row['repo'], row['name'], rt.sha(row['after'].encode()))
    else:
        require(targets(False) == heads, 'heads moved')
        checked_refs()
        print('PUBLIC_PREFLIGHT_PASS private_controls=NOT_CHECKED authority=NONE')


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        # Never disclose controls, payloads, private URLs or raw subprocess errors.
        raise SystemExit('REBIND_HOLD ' + type(exc).__name__ + ' line=' +
                         '/'.join(str(f.lineno) for f in traceback.extract_tb(exc.__traceback__) if f.filename == __file__)) from None
