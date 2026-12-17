"""Native owner milestone proof: isolated candidate, not an Intake entrypoint.

Inputs to verify_original MUST come from independently authenticated GETs and
the original successful job log. A digest or an event supplied by a caller is
not itself proof. No writer, token mint, dispatch, or production adoption.
"""
from copy import deepcopy
from hashlib import sha256
import json

from mc01_candidate import OWNER, native_id, oid, pin, require, utc
from mc01_milestones import REGISTRY, identity, tag_identity
from mc01_rb_intents import milestone_config, productive_config
from mc01_release_custody import TAG

LABEL = 'DES_RECOVERY_MILESTONE_OWNER_V1'
FIELDS = {'schema', 'repository', 'release', 'tag', 'target', 'prerelease',
          'published_at', 'actor', 'run', 'provider'}

def _id(x):
    require(type(x) is int and native_id(str(x)), 'native integer identity')
    return str(x)

def _unique(items):
    result = {}
    for key, value in items:
        require(key not in result, 'duplicate receipt field')
        result[key] = value
    return result

def _config(c, start, at):
    require(milestone_config(c) and productive_config(c) and
            utc(c['start']) <= utc(start) <= utc(at) < utc(c['expires']),
            'prospective owner qualification window')

def _receipt(d, c, start, at):
    _config(c, start, at)
    require(set(d) == FIELDS and d['schema'] == LABEL and
            d['repository'] == c['repository'] and type(d['actor']) is int and
            d['actor'] == OWNER and native_id(d['release']) and
            native_id(d['run']) and isinstance(d['tag'], str) and
            TAG.fullmatch(d['tag']) and oid(d['target']) and
            type(d['prerelease']) is bool and d['provider'] == c['workflow_sha'] and
            utc(start) < utc(d['published_at']) <= utc(at), 'owner original receipt')
    return d

def raw_event_receipt(event, context, provider_head):
    """Native observation only: the source cannot grant credit or read control.
    The central independent verifier checks the original log and authority.
    """
    r = context['GITHUB_REPOSITORY_ID']
    require(r in REGISTRY and oid(provider_head), 'registered source/provider')
    require(event['action'] == 'published' and context['GITHUB_EVENT_NAME'] == 'release' and
            context['GITHUB_RUN_ATTEMPT'] == '1' and context['GITHUB_ACTOR_ID'] == str(OWNER) and
            _id(event['sender']['id']) == str(OWNER) and
            _id(event['repository']['id']) == context['GITHUB_REPOSITORY_ID'] == r and
            event['repository']['full_name'] == context['GITHUB_REPOSITORY'] == REGISTRY[r], 'original owner event context')
    row = event['release']
    require(row['draft'] is False and context['GITHUB_REF'] == 'refs/tags/' + row['tag_name'],
            'published native tag')
    d=dict(schema=LABEL, repository=r, release=_id(row['id']),
        tag=row['tag_name'], target=context['GITHUB_SHA'], prerelease=row['prerelease'],
        published_at=row['published_at'], actor=OWNER, run=context['GITHUB_RUN_ID'],
        provider=provider_head)
    require(isinstance(d['tag'],str) and TAG.fullmatch(d['tag']) and oid(d['target'])
            and type(d['prerelease']) is bool and native_id(d['run']), 'native receipt shape')
    utc(d['published_at'])
    return d

def event_receipt(event, context, c, start, at, provider_head):
    """Qualified local seam; production source only records raw native evidence."""
    return _receipt(raw_event_receipt(event,context,provider_head),c,start,at)

def verify_original(raw, run, job, row, tag, caller, reusable, c, start, at, *, reachable):
    """Verify one independently retrieved original attempt and exact native readback.

    'reachable' is an independent main ancestry result, not a receipt assertion.
    Strict first-admission readback: promotion before first adoption is held.
    Production enumeration, stable scans and final CAS are separate gates.
    """
    require(isinstance(raw, str) and 0 < len(raw) <= 8192, 'bounded receipt')
    d = _receipt(json.loads(raw, object_pairs_hook=_unique), c, start, at)
    r = c['repository']
    refs = run.get('referenced_workflows') or []
    require(_id(run['id']) == d['run'] and _id(run['workflow_id']) == c['receipt_workflow'] and
            run['path'] == c['receipt_caller'] and run['event'] == 'release' and
            type(run['run_attempt']) is int and run['run_attempt'] == 1 and
            run['status'] == 'completed' and run['conclusion'] == 'success' and
            _id(run['repository']['id']) == _id(run['head_repository']['id']) == r and
            _id(run['actor']['id']) == _id(run['triggering_actor']['id']) == str(OWNER) and
            run['head_sha'] == d['target'] and len(refs) == 1 and
            refs[0]['sha'] == c['receipt_ref'] and
            refs[0]['path'] == 'BeerBelgio/Digital-EcoSystem/' + c['receipt_reusable'] + '@' + c['receipt_ref'],
            'independent original owner run')
    require(type(caller) is bytes and sha256(caller).hexdigest() == c['receipt_caller_sha256'] and
            type(reusable) is bytes and sha256(reusable).hexdigest() == c['receipt_verifier'],
            'pinned caller and reusable bytes')
    require(_id(job['run_id']) == d['run'] and job['name'] == c['receipt_job'] and
            job['head_sha'] == d['target'] and job['conclusion'] == 'success' and
            utc(d['published_at']) <= utc(run['created_at']) <= utc(job['started_at']) <=
            utc(job['completed_at']) <= utc(at), 'original job binding')
    require(set(row) == {'id','tag','draft','prerelease','published_at'} and
            row['id'] == d['release'] and row['tag'] == d['tag'] and row['draft'] is False and
            row['prerelease'] is d['prerelease'] and row['published_at'] == d['published_at'] and
            set(tag) == {'type','sha','target'} and tag['type'] in ('tag','commit') and
            oid(tag['sha']) and tag['target'] == d['target'] and
            (tag['type'] != 'commit' or tag['sha'] == tag['target']) and reachable is True,
            'exact published release/tag/main readback')
    return dict(receipt=deepcopy(d), receipt_pin=pin(d), job=_id(job['id']),
                config_pin=pin(c), started_at=job['started_at'], completed_at=job['completed_at'])

def preview_decision(state, verified, *, fresh):
    """Isolated classification only. Does not mutate state or create credit.

    The caller must pass the output of verify_original, not arbitrary evidence.
    Integration must introduce a versioned, independently validated durable
    owner-origin ledger before the existing alternative reservation pass.
    """
    from mc01_prod_milestone import state_checked
    state_checked(state)
    require(fresh() is True, 'prospective control drift')
    d = verified['receipt']
    require(d['schema'] == LABEL and verified['receipt_pin'] == pin(d), 'verified proof binding')
    r = d['repository']
    ik, tk = identity(r, d['release']), tag_identity(r, d['tag'])
    if ik in state['reserved']['ids'] or tk in state['reserved']['tags']:
        return 'RESERVED_NO_CREDIT'
    for i in state['journal']['intents'].values():
        a = i['origin']['authorization']
        if a['repository'] == r and (a['draft'] == d['release'] or a['tag'] == d['tag']):
            return 'CONTROLLED_PATH_ONLY'
    require(utc(d['published_at']) > utc(state['boundary']['baseline']['cutoff']), 'historical origin')
    require(fresh() is True, 'prospective control drift')
    return 'ISOLATED_CANDIDATE_NO_CREDIT'
