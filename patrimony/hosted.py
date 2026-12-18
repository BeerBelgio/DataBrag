"""Aggregate-only handoff for two jobs of the same isolated R3 Actions run.

The trust boundary is the pinned workflow and its direct needs dependency.
A checksum detects changes, it does not authorize an external receipt.
No artifact, workflow input or credential is a source of census values.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from .projection import aggregate, encode, fields, need, sha

REF = 'refs/heads/echo/mc02-patrimony-shadow-r3'
WORKFLOW = 'BeerBelgio/DataBrag/.github/workflows/patrimony-public-shadow.yml@' + REF
SCHEMA = 'databrag-patrimony-shadow-transfer/1'
MAX_AGE = 900  # maximum runner queue and processing delay, shadow only


def context(env):
    need(env['GITHUB_REPOSITORY_ID'] == '1471968926'
         and env['GITHUB_REPOSITORY'] == 'BeerBelgio/DataBrag'
         and env['GITHUB_EVENT_NAME'] == 'push' and env['GITHUB_REF'] == REF
         and env['GITHUB_WORKFLOW_REF'] == WORKFLOW
         and env['GITHUB_RUN_ATTEMPT'] == '1'
         and env['GITHUB_WORKFLOW_SHA'] == env['GITHUB_SHA']
         and re.fullmatch('[a-f0-9]{40}', env['GITHUB_SHA'])
         and re.fullmatch('[1-9][0-9]*', env['GITHUB_RUN_ID']), 'shadow context')
    return dict(run=env['GITHUB_RUN_ID'], revision=env['GITHUB_SHA'])


def clean(env):
    need(not any(env.get(k) for k in ('GH_TOKEN', 'GITHUB_TOKEN',
             'PATRIMONY_SOURCE_READ_TOKEN', 'MC01_CONTROL_READ_TOKEN')),
         'unexpected credential')


def issue(data, env, now):
    clean(env)
    need(env['GITHUB_JOB'] == 'qualification', 'shadow producer')
    blob = encode(dict(schema=SCHEMA, origin=context(env), issued=now,
                       observation=aggregate(data)))
    return blob.decode().rstrip('\n'), sha(blob)


class HostedReader:
    """Recheck the same run, digest and expiration at acquisition and CAS."""
    def __init__(self, env, clock=time.time):
        self.env = env
        self.clock = clock

    def acquire(self):
        env = self.env
        clean(env)
        need(env['GITHUB_JOB'] == 'integration', 'shadow consumer')
        raw = env['PATRIMONY_RECEIPT']
        need(0 < len(raw) <= 4096, 'receipt size')
        blob = (raw + '\n').encode()
        need(sha(blob) == env['PATRIMONY_PIN'], 'receipt digest')
        doc = json.loads(blob)
        fields(doc, 'schema origin issued observation')
        need(doc['schema'] == SCHEMA and doc['origin'] == context(env)
             and blob == encode(doc), 'receipt provenance')
        need(type(doc['issued']) is int and 0 <= self.clock() - doc['issued'] <= MAX_AGE,
             'receipt window')
        return aggregate(doc['observation'])

    def fresh(self, expected):
        return sha(encode(self.acquire())) == expected


def main():
    # Separate step after the token-bearing CLI exits. Never forward diagnostics.
    raw = Path(sys.argv[1]).read_bytes()
    prefix = b'PATRIMONY_SHADOW_PASS_NO_AUTHORITY\nPATRIMONY_PUBLIC_AGGREGATE '
    need(len(raw) <= 4096 and raw.startswith(prefix), 'R3 success required')
    data = json.loads(raw[len(prefix):])
    need(raw == prefix + encode(data), 'R3 canonical output')
    payload, pin = issue(data, os.environ, int(time.time()))
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as out:
        print('receipt=' + payload, 'pin=' + pin, sep='\n', file=out)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        raise SystemExit('PATRIMONY_TRANSFER_HOLD') from None
