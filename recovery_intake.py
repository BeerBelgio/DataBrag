"""GitHub-hosted entry point for the approved, initially paused route."""
import base64
import json
import os
from pathlib import Path

from fc08_github_writer import URL
from memory import Blocked, require
from operational_snapshot import catalog_from_des
from recovery_git import GitFiles, github_workspace, sealed, unseal, verify_repository
from recovery_operational import (ALLOWED, DES_REGISTRY_CANDIDATE, FC08_COMMIT, FC08_PIN, PROVIDER_ID,
                                  SNAPSHOT, STATE_PATH, STORAGE, authority, prepare, read_state)
from recovery_standing import GitHubSignatures, configured, now
from recovery_workflow import GitHubProofs, registry
from snapshot_provider import sha
from transport import Rest

WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/recovery-intake.yml@refs/heads/main'
SEED_TREE = 'c3cb128b17044eaa07874ea02782e7c0f986bbf0'
# Separately qualified catalogue reader from the owner-merged DES #37.
# This pin does not replace the authority's DES head or source registry.
CATALOG_READER_REF = '129315907a846654a97c7cba8964c34371fb0e07'
CATALOG_READER_SHA256 = 'b5d00e7f1b4e9dab726cd1448aa63063cb1a151cc04efd58c2f9ae5ac3c6e268'


def context(event, env, *, milestone_owner=False):
    mode = env.get('RECOVERY_MODE')
    require(mode in ('shadow', 'live') and (mode != 'live' or env.get('RECOVERY_ALLOW_LIVE') == 'yes') and
            env.get('GITHUB_REPOSITORY_ID') == PROVIDER_ID and
            env.get('GITHUB_REPOSITORY') == 'BeerBelgio/DataBrag' and
            env.get('GITHUB_REF') == 'refs/heads/main' and env.get('GITHUB_WORKFLOW_REF') == WORKFLOW and
            env.get('GITHUB_SHA') == env.get('GITHUB_WORKFLOW_SHA') == env.get('RECOVERY_DB_HEAD') and
            env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch' and env.get('GITHUB_RUN_ATTEMPT') == '1',
            'execution is paused or outside trusted main')
    selected = event.get('inputs')
    require(type(selected) is dict, 'notice fields')
    sender = str(event['sender']['id'])
    owner = sender == '310602177'
    # GitHub delivers both omitted inputs and three empty strings as {}.
    if not selected or selected == {'source': '', 'kind': '', 'native': ''}:
        require(owner, 'owner reconciliation required')
        return None
    require(set(selected) == {'source', 'kind', 'native'} and
            all(type(value) is str and value for value in selected.values()), 'notice fields')
    if selected['kind']=='milestone-owner':
        from mc01_milestones import REGISTRY
        from mc01_candidate import native_id,digest
        from mc01_owner_state import CONTROL_ENV
        require(milestone_owner and mode=='live' and not owner
                and sender==env.get('RECOVERY_INTAKE_SENDER_ID')
                and selected['source'] in REGISTRY and native_id(selected['native'])
                and digest(env.get(CONTROL_ENV)),'untrusted owner milestone notice')
        return selected
    require(not owner and sender == env.get('RECOVERY_INTAKE_SENDER_ID') and selected['source'] in ALLOWED and
            (selected['kind'] in ALLOWED[selected['source']] or
             selected['kind'] == 'collaboration' or
             selected['kind'] == 'pages-head' and 'run' in ALLOWED[selected['source']]), 'untrusted notice')
    return selected


def load_catalog(path, expected, git, token):
    from types import ModuleType

    verify_repository('BeerBelgio/Digital-EcoSystem', token)
    git(path, 'merge-base', '--is-ancestor', expected, 'HEAD')
    # The accepted catalogue reader must descend from the authority, and
    # the current diary checkout must contain that exact accepted revision.
    # No parser or code is imported from a later mutable HEAD.
    git(path, 'merge-base', '--is-ancestor', expected, CATALOG_READER_REF)
    git(path, 'merge-base', '--is-ancestor', CATALOG_READER_REF, 'HEAD')
    head = git(path, 'rev-parse', 'HEAD').decode().strip()
    require(git(path, 'status', '--porcelain', '--untracked-files=all') == b'', 'catalog checkout drift')
    code = git(path, 'show', CATALOG_READER_REF + ':scripts/build_dashboard.py')
    require(sha(code) == CATALOG_READER_SHA256, 'catalog reader digest drift')
    module = ModuleType('_trusted_des_dashboard')
    module.__file__ = str(path / 'scripts/build_dashboard.py')
    exec(compile(code, module.__file__, 'exec'), module.__dict__)
    projects, activities = catalog_from_des(path, module)
    return head, (projects, activities)


def load_seed(work, url, git):
    reader = GitFiles(work, url, git, 'refs/heads/snapshot-output', (SNAPSHOT,))
    files = reader.read(FC08_COMMIT)
    require(sha(files[SNAPSHOT]) == FC08_PIN and
            reader.g('rev-parse', FC08_COMMIT + '^{tree}').decode().strip() == SEED_TREE, 'FC08 pin')
    return files[SNAPSHOT]


def shadow_cycle(storage, seed, a, pin, transport, notice, catalog, at, *,
                 standing=None, signatures=None, before_save=None, workflow=None):
    tip, files = storage.current()
    candidate = prepare(files, seed, a, pin, transport, notice, catalog, at,
                        standing=standing, signatures=signatures, workflow=workflow)
    state = read_state(candidate)
    if before_save is not None:
        before_save()
    head = storage.save(tip, candidate)
    return head, candidate[SNAPSHOT], state


def publish_successor(storage, output, storage_head, raw, state):
    expected = state['public_head']
    tip, files = output.current()
    require(tip is not None, 'FC08 output ref missing')
    if tip != expected:
        # A previous attempt may have completed the push but not the receipt.
        parents = [line.split()[1].decode() for line in
                   output.g('cat-file', 'commit', tip).split(b'\n\n', 1)[0].splitlines()
                   if line.startswith(b'parent ')]
        require(files[SNAPSHOT] == raw and parents == [expected], 'snapshot head requires review')
    else:
        require(sha(files[SNAPSHOT]) == state['public_pin'], 'public last-good drift')
        if files[SNAPSHOT] != raw:
            require(storage.head() == storage_head, 'storage advanced before publication')
            tip = output.save(expected, {SNAPSHOT: raw})
    require(output.head() == tip, 'snapshot advanced before receipt')
    recorded = dict(state, public_head=tip, public_pin=sha(raw))
    result = {STATE_PATH: sealed(recorded), SNAPSHOT: raw}
    return storage.save(storage_head, result)

def main():
    e = os.environ
    notice = context(json.loads(Path(e['GITHUB_EVENT_PATH']).read_bytes()), e)
    pin = e['RECOVERY_AUTHORITY_SHA256']
    a = authority(base64.b64decode(e['RECOVERY_AUTHORITY_B64'], validate=True), pin)
    at = now()
    standing = configured(e, pin, at)
    signatures = GitHubSignatures(e['GH_TOKEN']) if standing else None

    def before_save():
        require(configured(e, pin, now()) == standing, 'standing authority changed')

    with github_workspace('BeerBelgio/DataBrag', e['GH_TOKEN']) as (work, url, git):
        require(url == URL, 'provider locator')
        storage = GitFiles(work, url, git, STORAGE, (STATE_PATH, SNAPSHOT))
        transport = Rest([locator for locator, _ in DES_REGISTRY_CANDIDATE.values()],
                         budget=180, api_version='2022-11-28', live=True, token=lambda: e['GH_TOKEN'],
                         max_bytes=8 * 1024 * 1024, min_remaining=100)
        directory = Path(e['RECOVERY_DES_DIRECTORY']).resolve()
        catalog_head, catalog = load_catalog(directory, a['des_head'], git, e['GH_TOKEN'])
        workflow = None
        if standing and e.get('RECOVERY_WORKFLOW_EVIDENCE') == 'yes':
            from recovery_operational import PAGES_WORKFLOWS
            source_file = git(directory, 'show', a['des_head'] + ':SYSTEM/RECOVERY-SOURCES.json')
            sources, activation, probe_id = registry(source_file)
            require({rid: (source['locator'], tuple(source['kinds']), source['pages'])
                     for rid, source in sources.items()} ==
                    {rid: (locator, ALLOWED[rid], PAGES_WORKFLOWS.get(rid))
                     for rid, (locator, _) in DES_REGISTRY_CANDIDATE.items()}, 'recovery source pin drift')
            def blob(oid, path):
                try:
                    return git(directory, 'show', oid + ':' + path)
                except Blocked:
                    return None

            workflow = GitHubProofs(sources, activation, probe_id, blob, pin=a['des_head'])
        from adapters import Adapter
        des = Adapter(transport, '1478953693', 'BeerBelgio/Digital-EcoSystem')
        require(des.head() == catalog_head, 'catalog is no longer current')
        seed = load_seed(work, url, git)
        head, raw, state = shadow_cycle(storage, seed, a, pin, transport, notice, catalog, at,
                                        standing=standing, signatures=signatures, before_save=before_save, workflow=workflow)
        if e['RECOVERY_MODE'] == 'live':
            output = GitFiles(work, url, git, 'refs/heads/snapshot-output', (SNAPSHOT,))
            before_save()
            head = publish_successor(storage, output, head, raw, state)
        with github_workspace('BeerBelgio/DiGEST', metadata_token=e['GH_TOKEN']) as (rw, ru, rg):
            renderer = GitFiles(rw, ru, rg, 'refs/heads/recovery-shadow',
                                ('processed.json', 'spatophillium.svg'))
            _, rendered = renderer.current()
        observed = unseal(rendered['processed.json']) if rendered else {}
        standing_pin = state.get('standing', '')
        needs_dispatch = (observed.get('snapshot'), observed.get('authority'), observed.get('standing', '')) != (
            state['snapshot'], pin, standing_pin)
        # In live mode the profile job might need to resume after a completed render.
        needs_dispatch = needs_dispatch or e['RECOVERY_MODE'] == 'live'
        with open(e['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
            print('notify=' + ('yes' if needs_dispatch else 'no'), file=stream)
            print('commit=' + head, file=stream)
            print('pin=' + state['snapshot'], file=stream)
            print('authority=' + pin, file=stream)
            print('standing=' + standing_pin, file=stream)
        print('Storage readback; REST requests:', transport.requests,
              'signature queries:', signatures.requests if signatures else 0)


if __name__ == '__main__':
    main()
