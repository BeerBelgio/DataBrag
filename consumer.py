"""Standalone reader of minimized Chronicle snapshots; standard library only."""
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone

SCHEMA = 'chronicle-projection/0.2'
KINDS = {'commit', 'pr', 'branch', 'release', 'run', 'repository'}
ACTIONS = {'FIRST_OBSERVED', 'UPDATED', 'REAPPEARED', 'REMOVED', 'UNREACHABLE', 'REVIEW_REQUIRED', 'REMOVAL_WITHOUT_PRIOR_OBSERVATION'}
GAPS = {'BETWEEN_POLLS', 'ACCESS_VISIBILITY', 'API_NOT_SNAPSHOT_ISOLATED', 'LATE_OUTSIDE_WINDOW'}
LIMITS = ['NOT_LOSSLESS', 'NOT_AN_IMPORT_FORMAT', 'NO_RAW_EVIDENCE', 'NOT_EXHAUSTIVE_HISTORY', 'NOT_ANONYMOUS']
MAX_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 100_000


def require(ok):
    if not ok:
        raise ValueError('Invalid or unsupported Chronicle snapshot')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def matches(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def fields(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()))


def timestamp(value):
    require(matches(value, r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'))
    d = datetime.fromisoformat(value[:-1] + '+00:00')
    require(d.tzinfo == timezone.utc)
    return value


def decode(line):
    def pairs(items):
        obj = dict(items)
        require(len(obj) == len(items))
        return obj
    obj = json.loads(line, object_pairs_hook=pairs)
    require(json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8') == line)
    return obj


def load_snapshot(data, manifest, *, trusted_manifest_sha256):
    """Validate complete snapshot, then return (manifest dict, tuple of records).

    No DB, network, file write, metrics or source authentication. The caller
    supplies a trusted digest independently and replaces its view only on success.
    Local identifiers and correction ordinals are not portable merge keys.
    """
    try:
        return _load(data, manifest, trusted_manifest_sha256)
    except (ValueError, TypeError, KeyError, UnicodeError, OverflowError, RecursionError):
        raise ValueError('Invalid or unsupported Chronicle snapshot') from None


def _load(data, manifest, trusted):
    require(type(data) is bytes and type(manifest) is bytes and len(data) + len(manifest) <= MAX_BYTES)
    require(matches(trusted, r'[0-9a-f]{64}') and hmac.compare_digest(digest(manifest), trusted))
    require(manifest.endswith(b'\n') and (not data or data.endswith(b'\n')))
    m = decode(manifest[:-1])
    fields(m, 'schema mode lineage record_count data_sha256 coverage limitations')
    require(m['schema'] == SCHEMA and m['mode'] in ('local', 'pseudonymous'))
    pseudo = m['mode'] == 'pseudonymous'
    hexid = r'[0-9a-f]{64}'
    num = r'[1-9][0-9]{0,19}'
    require(matches(m['lineage'], hexid) if pseudo else m['lineage'] is None)
    require(m['limitations'] == LIMITS + (['PSEUDONYMOUS_NOT_ANONYMOUS'] if pseudo else ['LOCAL_REFERENCES_ONLY']))
    require(m['data_sha256'] == digest(data))
    require(type(m['record_count']) is int and 0 <= m['record_count'] <= MAX_RECORDS)
    require(type(m['coverage']) is list and 0 < len(m['coverage']) <= 1000)
    scopes = {}; windows = 0
    for c in m['coverage']:
        fields(c, 'scope kind revision cutoff windows')
        require(type(c['kind']) is str and c['kind'] in KINDS)
        scope = c['scope']
        require(matches(scope, hexid if pseudo else 'repo:' + num + ':' + c['kind']))
        require(scope not in scopes)
        timestamp(c['cutoff'])
        require(type(c['revision']) is int and 0 < c['revision'] <= MAX_RECORDS - windows)
        require(type(c['windows']) is list and len(c['windows']) == c['revision'])
        previous = None
        for i, w in enumerate(c['windows'], 1):
            fields(w, 'revision scope quality gaps since until')
            require(type(w['revision']) is int and w['revision'] == i)
            require(w['scope'] in ('ENUMERATION', 'PINNED_MAIN_ANCESTRY', 'UPDATED_WINDOW') and w['quality'] == 'OBSERVED_NOT_EXHAUSTIVE_HISTORY')
            require(type(w['gaps']) is list and all(type(g) is str and g in GAPS for g in w['gaps']) and w['gaps'] == sorted(set(w['gaps'])))
            until = timestamp(w['until'])
            require(w['since'] is None or timestamp(w['since']) <= until)
            require(previous is None or previous <= until)
            previous = until
        require(previous == c['cutoff'])
        windows += c['revision']; scopes[scope] = c
    lines = data[:-1].split(b'\n') if data else []
    require(len(lines) == m['record_count'])
    records = []; ids = set(); observations = {}; latest = {}; ordinals = {}
    for line in lines:
        r = decode(line)
        require(type(r) is dict and r.get('type') in ('observation', 'correction'))
        obs = r['type'] == 'observation'
        fields(r, 'type scope kind id resource action observed_at source_at previous' if obs else 'type scope kind id target recorded_at')
        scope = r['scope']; ident = r['id']
        require(type(scope) is str and scope in scopes and r['kind'] == scopes[scope]['kind'])
        if pseudo:
            require(matches(ident, hexid))
        elif obs:
            require(matches(ident, 'observation:' + num))
        else:
            ordinal = ordinals.get(scope, 0) + 1
            require(ident == scope + ':correction:' + str(ordinal))
            ordinals[scope] = ordinal
        require(ident not in ids); ids.add(ident)
        if obs:
            require(matches(r['resource'], hexid if pseudo else 'resource:' + num))
            require(type(r['action']) is str and r['action'] in ACTIONS)
            at = timestamp(r['observed_at']); require(at <= scopes[scope]['cutoff'])
            require(r['source_at'] is None or timestamp(r['source_at']) <= at)
            key = (scope, r['resource']); prev = latest.get(key)
            require(r['previous'] == prev)
            if prev is None and not pseudo:
                require(r['resource'] == 'resource:' + ident.split(':')[1])
            if prev is not None:
                require(observations[prev]['observed_at'] <= at)
            latest[key] = ident; observations[ident] = r
        else:
            timestamp(r['recorded_at'])
            require(type(r['target']) is str and r['target'] in observations and observations[r['target']]['scope'] == scope)
        records.append(r)
    return m, tuple(records)
