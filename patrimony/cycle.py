"""One isolated census per authorized Garden Intake. Disabled without an exact pin."""
import json
import os
import re
import sys
import time
from pathlib import Path

from .projection import PROVIDER, acquire_aggregate, current_aggregate, encode, fields, need, sha
MAX_AGE = 900  # maximum runner queue and processing delay

SCHEMA = 'databrag-patrimony-intake/1'
WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/recovery-intake.yml@refs/heads/main'
ROOT = Path(__file__).parent


def origin(e, job):
    head = e['GITHUB_SHA']
    need(re.fullmatch('[a-f0-9]{40}', head) and head == e['GITHUB_WORKFLOW_SHA']
         == e['PATRIMONY_DB_HEAD'] == e['RECOVERY_DB_HEAD']
         and e['GITHUB_REPOSITORY_ID'] == '1471968926'
         and e['GITHUB_REPOSITORY'] == 'BeerBelgio/DataBrag'
         and e['GITHUB_JOB'] == job and e['GITHUB_EVENT_NAME'] == 'workflow_dispatch'
         and e['GITHUB_REF'] == 'refs/heads/main' and e['GITHUB_WORKFLOW_REF'] == WORKFLOW
         and e['GITHUB_RUN_ATTEMPT'] == '1' and re.fullmatch('[1-9][0-9]*', e['GITHUB_RUN_ID'])
         and e['RECOVERY_MODE'] == 'live' and e['RECOVERY_ALLOW_LIVE'] == 'yes',
         'inactive census')
    return dict(revision=head, run=e['GITHUB_RUN_ID'])


def collect(e, tool):
    from recovery_intake import context
    source = origin(e, 'patrimony')
    event = json.loads(Path(e['GITHUB_EVENT_PATH']).read_bytes())
    context(event, e, milestone_owner=True)
    need(str(event['sender']['id']) == e['GITHUB_ACTOR_ID']
         and str(event['repository']['id']) == e['GITHUB_REPOSITORY_ID'], 'dispatch identity')
    need(e.get('GH_TOKEN') and not any(e.get(k) for k in (
        'GITHUB_TOKEN', 'MC01_CONTROL_READ_TOKEN', 'MC01_RELEASES_SOURCE_READ_TOKEN')),
        'isolated reader only')
    need(sha((ROOT / 'patrimony_provider.py').read_bytes()) == PROVIDER, 'provider pin')
    data = acquire_aggregate(ROOT / 'policy.json', tool)
    return encode(dict(schema=SCHEMA, origin=source, issued=int(time.time()),
                       observation=current_aggregate(data)))


class CycleReader:
    """Only direct job outputs. Never read a dispatch payload, artifact or old run."""
    def __init__(self, env, clock=time.time):
        self.env = env
        self.clock = clock

    def acquire(self):
        e = self.env
        source = origin(e, 'intake')
        need(e.get('PATRIMONY_RESULT') == 'success' and not e.get('PATRIMONY_SOURCE_READ_TOKEN'),
             'reader unavailable')
        raw = e['PATRIMONY_RECEIPT']
        need(0 < len(raw) <= 4096, 'bounded receipt')
        blob = (raw + '\n').encode()
        need(sha(blob) == e['PATRIMONY_PIN'], 'receipt digest')
        doc = json.loads(blob)
        fields(doc, 'schema origin issued observation')
        need(blob == encode(doc) and doc['schema'] == SCHEMA and doc['origin'] == source,
             'wrong Intake')
        need(type(doc['issued']) is int and 0 <= self.clock()-doc['issued'] <= MAX_AGE,
             'expired receipt')
        return current_aggregate(doc['observation'])

    def fresh(self, expected):
        return sha(encode(self.acquire())) == expected


def reader(e):
    if not e.get('PATRIMONY_DB_HEAD'):
        return None
    # Keep writer and MC01 credentials outside the reader object.
    return CycleReader({k: e[k] for k in (
        'GITHUB_SHA', 'GITHUB_WORKFLOW_SHA', 'GITHUB_REPOSITORY_ID', 'GITHUB_REPOSITORY',
        'GITHUB_JOB', 'GITHUB_EVENT_NAME', 'GITHUB_REF', 'GITHUB_WORKFLOW_REF', 'GITHUB_RUN_ID',
        'GITHUB_RUN_ATTEMPT', 'RECOVERY_DB_HEAD', 'RECOVERY_MODE', 'RECOVERY_ALLOW_LIVE',
        'PATRIMONY_DB_HEAD', 'PATRIMONY_RESULT', 'PATRIMONY_RECEIPT', 'PATRIMONY_PIN') if k in e})


if __name__ == '__main__':
    try:
        blob = collect(os.environ, Path(sys.argv[1]))
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as out:
            print('receipt=' + blob.decode().strip(), 'pin=' + sha(blob), sep='\n', file=out)
    except Exception:
        raise SystemExit('PATRIMONY_ACQUISITION_HELD') from None
