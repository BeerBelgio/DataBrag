"""Last complete R3 aggregate in the existing R2 checkpoint.

Only an injected, trusted reader can supply a new observation. Its fresh()
method must explicitly confirm the observation immediately before the CAS.
No workflow inputs, credentials, private evidence or additional writer here.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from memory import instant
from .projection import POLICY, aggregate, encode, fields, need, project, sha

KEY = 'mc02_patrimony'
SCHEMA = 'databrag-patrimony-checkpoint/1'


def _observation(value):
    # Reuse R3's closed aggregate allowlist. Reject inconsistent empty groups
    # and impossible CLOC sums even if detail and headline values agree.
    data = aggregate(value)
    for group in data['detail'].values():
        n = group['files']
        unique = group['unique_files']
        need((n == 0) == (unique == 0) and n <= group['nonblank'],
             'invalid file coverage')
        need(n or group['physical'] == 0, 'nonempty statistics without files')
    source = data['detail']['source']
    need((source['loc_unique'] == 0) == (source['loc_total'] == 0),
         'inconsistent zero LOC')
    if source['files'] == source['unique_files']:
        need(source['loc_total'] == source['loc_unique'], 'unexpected duplicate LOC')
    return data


def validate(record):
    fields(record, 'schema observed_at observation observation_sha256')
    need(record['schema'] == SCHEMA, 'unknown Patrimony checkpoint')
    instant(record['observed_at'])
    data = _observation(record['observation'])
    need(record['observation_sha256'] == sha(encode(data)), 'aggregate digest')
    return record


def select(previous, observation, at):
    """Observation time is the Intake clock, never a caller-supplied event date."""
    data = _observation(observation)
    now = instant(at)
    if previous is not None:
        validate(previous)
        prior = previous['observation']
        need(prior['policy_sha256'] != POLICY or data['policy_sha256'] == POLICY, 'policy downgrade')
        if data['evidence_sha256'] == prior['evidence_sha256']:
            need(data == prior, 'conflicting evidence replay')
            return deepcopy(previous)
        need(now > instant(previous['observed_at']), 'stale or conflicting census')
    return validate(dict(schema=SCHEMA, observed_at=at, observation=data,
                         observation_sha256=sha(encode(data))))


@dataclass
class Pending:
    reader: object
    record: dict | None
    status: str

    def before_push(self):
        """Return False once to rebuild with the old trio on late reader drift."""
        if self.record is None:
            return True
        try:
            if self.reader.fresh(self.record['observation_sha256']) is True:
                return True
        except Exception:
            # The reader is an external boundary. Never relay its diagnostics.
            pass
        self.record = None
        self.status = 'HOLD_DRIFT'
        return False

    def attach(self, state):
        if self.record is not None:
            state[KEY] = deepcopy(self.record)


def prepare(state, reader, at):
    # Never bootstrap alongside the R2 zero seal. No reader is installed by
    # default. Invalid persisted state must fail closed, outside the fallback.
    if state is None:
        return Pending(None, None, '')
    previous = validate(state[KEY]) if KEY in state else None
    if reader is None:
        return Pending(None, None, 'HELD' if previous is not None else '')
    try:
        observation = reader.acquire()
    except Exception:
        return Pending(None, None, 'HOLD_ACQUISITION')
    try:
        record = select(previous, observation, at)
    except (ValueError, KeyError, TypeError, OverflowError):
        return Pending(None, None, 'HOLD_INVALID')
    if previous == record:
        return Pending(None, None, 'REPLAY')
    return Pending(reader, record, 'STORED')


def review_projection(files):
    """Reconstruct only from a published MC01 base and the sealed aggregate."""
    from mc01_prod_milestone import compatibility
    from mc01_prod_runtime import consumer_state
    from mc01_recovery import SNAPSHOT
    core = consumer_state(files)
    _, state = compatibility(files)
    need(state is not None and KEY in state, 'no complete census')
    record = validate(state[KEY])
    return project(files[SNAPSHOT], core['public_pin'], record['observation'])
