"""Bounded first acquisition pilot. No automatic execution or persistent state."""
import re
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from adapters import Adapter
from evidence import Journal
from memory import Blocked, require, instant, iso, validate_scope
from transport import Rest, Wire

KINDS = ('repository', 'commit', 'pr', 'branch', 'release', 'run')


class PilotRest(Rest):
    """One repository, one credential, one preflight, one bounded session.

    Deadline checked between requests and after receipt, not a hard watchdog.
    Live caller must enforce a separate process deadline and approve execution.
    """
    def __init__(self, repository, *, budget, api_version, live=False, approved=False,
                 token=None, exchange=None, seconds=900, timeout=20):
        require(type(budget) is int and 2 <= budget <= 100, 'pilot budget')
        require(type(seconds) is int and 1 <= seconds <= 900 and 0 < timeout <= 20, 'pilot time bounds')
        require(type(live) is bool and (not live or approved is True), 'explicit live approval required')
        if live:
            require(callable(token) and exchange is None, 'explicit credential provider required')
            try:
                credential = token()
            except Exception:
                raise Blocked('credential unavailable') from None
            require(isinstance(credential, str) and re.fullmatch(r'[A-Za-z0-9_\-.]+', credential), 'invalid credential')
            token = lambda: credential
        super().__init__([repository], budget=budget, api_version=api_version,
                         live=live, token=token, exchange=exchange, timeout=timeout)
        self.repository = repository
        self.live = live
        self._last_mono = time.monotonic()
        self.deadline = self._last_mono + seconds
        self.quota = None
        self.initial_quota = None
        self._preflighting = False
        self._pending_quota = None
        self.allowance = None
        self.protected_floor = None
        self.effective_reset = None
        self.quota_deadline = None
        self.quota_reason = 'NONE'
        self.quota_drift = dict.fromkeys(('LIMIT_CHANGED', 'RESET_CHANGED', 'REMAINING_INCREASED'), 0)
        raw_exchange = self._exchange
        def guarded(target, headers):
            self._time_check()
            if not self._preflighting:
                self._window_check()
            try:
                w = raw_exchange(target, headers)
            except Exception:
                self.quota_reason = 'NO_WIRE_RESPONSE'
                raise
            self._time_check()
            if not self._preflighting:
                self._window_check()  # reject crossing the old boundary even with fresh headers
            if not isinstance(w, Wire):
                self.quota_reason = 'WIRE_INVALID'
            elif w.status != 200:
                self.quota_reason = 'HTTP_STATUS_REJECTED'
            elif any(k.lower() == 'retry-after' for k in w.headers):
                self.quota_reason = 'RETRY_AFTER'
            else:
                snapshot = self._header_quota(w)
                if self._preflighting:
                    self._pending_quota = snapshot
                else:
                    self._reconcile(snapshot)
            return w
        self._exchange = guarded

    def _guard(self, ok, reason):
        if not ok:
            self.quota_reason = reason
            raise Blocked(reason)

    def _clocks(self):
        wall, mono = time.time(), time.monotonic()
        self._guard(math.isfinite(wall) and math.isfinite(mono) and mono >= self._last_mono, 'CLOCK_INVALID')
        self._last_mono = mono
        return wall, mono

    def _time_check(self):
        _, mono = self._clocks()
        self._guard(mono < self.deadline, 'DEADLINE')

    def _window_check(self):
        wall, mono = self._clocks()
        self._guard(self.effective_reset is not None and self.quota_deadline is not None,
                    'PREFLIGHT_REQUIRED')
        self._guard(wall < self.effective_reset and mono < self.quota_deadline,
                    'QUOTA_WINDOW_EXPIRED')

    def _floor(self, limit):
        return max(1000, (limit + 4) // 5)

    def _validate_quota(self, limit, remaining, reset):
        wall, _ = self._clocks()
        self._guard(all(type(v) is int and 0 <= v < 10**20 for v in (limit, remaining, reset)),
                    'QUOTA_VALUES_INVALID')
        self._guard(limit > 0 and remaining <= limit, 'QUOTA_VALUES_INVALID')
        self._guard(reset > wall, 'QUOTA_WINDOW_EXPIRED')
        return dict(limit=limit, remaining=remaining, reset=reset)

    def _header_quota(self, wire):
        # Raw sequence is authoritative for multiplicity, including identical case.
        # Synthetic Wire fixtures may omit it; their mapping still detects case variants.
        h = {}
        mapped = {}
        for k, v in wire.headers.items():
            if k.lower().startswith('x-ratelimit-'):
                self._guard(k.lower() not in mapped, 'QUOTA_HEADERS_DUPLICATE')
                mapped[k.lower()] = v
        for k, v in (wire.raw_headers if wire.raw_headers is not None else wire.headers.items()):
            k = k.lower()
            if k.startswith('x-ratelimit-'):
                self._guard(k not in h, 'QUOTA_HEADERS_DUPLICATE')
                h[k] = v
        self._guard(h == mapped, 'QUOTA_HEADERS_INVALID')
        self._guard('x-ratelimit-resource' in h, 'QUOTA_HEADERS_INVALID')
        self._guard(h['x-ratelimit-resource'] == 'core', 'QUOTA_RESOURCE')
        values = [h.get('x-ratelimit-' + k) for k in ('limit', 'remaining', 'reset')]
        self._guard(all(isinstance(v, str) and re.fullmatch(r'[0-9]{1,20}', v) for v in values),
                    'QUOTA_HEADERS_INVALID')
        return self._validate_quota(*map(int, values))

    def _reserve_check(self, allowance, floor):
        self._guard(allowance >= floor + self.budget - self.requests, 'QUOTA_RESERVE_INSUFFICIENT')

    def _record_drift(self, old, new):
        for key, changed in (('LIMIT_CHANGED', old['limit'] != new['limit']),
                             ('RESET_CHANGED', old['reset'] != new['reset']),
                             ('REMAINING_INCREASED', new['remaining'] > old['remaining'])):
            if changed:
                self.quota_drift[key] += 1

    def _commit_quota(self, snapshot, allowance, floor, reset):
        wall, mono = self._clocks()
        projected = mono + (reset - wall)
        deadline = min(self.deadline, projected)
        if self.quota_deadline is not None:
            deadline = min(self.quota_deadline, deadline)
        self._guard(wall < reset and mono < deadline, 'QUOTA_WINDOW_EXPIRED')
        self._reserve_check(allowance, floor)
        self.quota = dict(snapshot)
        self.allowance, self.protected_floor = allowance, floor
        self.effective_reset, self.quota_deadline = reset, deadline

    def _reconcile(self, snapshot):
        self._record_drift(self.quota, snapshot)
        self._commit_quota(snapshot, min(self.allowance - 1, snapshot['remaining']),
                           max(self.protected_floor, self._floor(snapshot['limit'])),
                           min(self.effective_reset, snapshot['reset']))

    def quota_diagnostics(self):
        # Fixed vocabulary and aggregate state only, not wire headers or bodies.
        return dict(reason=self.quota_reason, drift=dict(self.quota_drift),
                    allowance=self.allowance, protected_floor=self.protected_floor,
                    effective_reset=self.effective_reset)

    def _allowed(self, path, q):
        if self._preflighting:
            require(path == '/rate_limit' and q == {}, 'invalid preflight endpoint')
        else:
            super()._allowed(path, q)

    def preflight(self):
        try:
            require(not self.stopped and self.requests == 0 and self.quota is None, 'preflight already attempted')
            self._preflighting = True
            response = super().get('/rate_limit', {}).body
            self._guard(isinstance(response, dict) and isinstance(response.get('resources'), dict), 'CORE_INVALID')
            core = response['resources'].get('core')
            self._guard(isinstance(core, dict) and all(k in core for k in ('limit', 'remaining', 'reset')), 'CORE_INVALID')
            body = self._validate_quota(*(core[k] for k in ('limit', 'remaining', 'reset')))
            header = self._pending_quota
            self._guard(header is not None, 'QUOTA_HEADERS_INVALID')
            self._record_drift(body, header)
            self._commit_quota(header, min(body['remaining'], header['remaining']),
                               max(self._floor(body['limit']), self._floor(header['limit'])),
                               min(body['reset'], header['reset']))
            self.initial_quota = dict(self.quota)
            return dict(self.quota)
        except Exception:
            if self.quota_reason == 'NONE':
                self.quota_reason = 'PREFLIGHT_REJECTED'
            self.stopped = True
            raise Blocked('pilot preflight blocked') from None
        finally:
            self._preflighting = False
            self._pending_quota = None

    def get(self, path, q):
        try:
            require(not self.stopped, 'pilot stopped')
            self._guard(self.requests < self.budget, 'REQUEST_BUDGET_EXHAUSTED')
            self._time_check()
            self._window_check()
            self._reserve_check(self.allowance, self.protected_floor)
            response = super().get(path, q)
            self._time_check()
            self._window_check()
            return response
        except Exception:
            if self.quota_reason == 'NONE':
                self.quota_reason = 'REQUEST_REJECTED'
            self.stopped = True
            raise Blocked('pilot request blocked') from None


def _semantic(journal, repo, kind):
    # Ignore physical row IDs, last_seen, transport receipts and coverage strategy.
    # Keep all current resource states, logical history and account associations.
    current = sorted((r['rid'], r['state'], r['payload'], r['source_at']) for r in journal.rows(repo, kind))
    history = sorted((r['rid'], r['action'], r['source_at'] or '', r['payload']) for r in journal.history(repo, kind))
    accounts = [tuple(r) for r in journal.db.execute("SELECT rid,observed_at,fingerprint,record FROM evidence_log WHERE repo=? AND kind=? AND channel='account_association' ORDER BY rid,observed_at", (repo,kind))]
    return current, history, accounts


def run_pilot(transport, repo_id, *, kinds=KINDS, clock=None):
    """Compare full and incremental from the same baseline; aggregate report only.

    Sequential reads are not an isolated provider snapshot. Equality is observed
    agreement, not proof of completeness; a mismatch is inconclusive. No writes
    to disk or GitHub, and no forced changes between passes.
    """
    require(isinstance(transport, PilotRest) and transport.requests == 0 and not transport.stopped, 'fresh pilot transport required')
    validate_scope(repo_id, 'repository')
    require(isinstance(kinds, (list, tuple)) and kinds and len(set(kinds)) == len(kinds) and all(k in KINDS for k in kinds), 'invalid source selection')
    require(clock is None or (not transport.live and callable(clock)), 'live uses system UTC')
    now = clock or (lambda: iso(datetime.now(timezone.utc)))
    report = {'mode': 'LIVE' if transport.live else 'SYNTHETIC', 'status': 'BLOCKED', 'passes': {}, 'comparison': {}, 'phase': 'PREFLIGHT'}
    def measure(name, callback):
        start = time.monotonic(); requests = transport.requests; offset = len(transport.receipts)
        report['phase'] = name
        try:
            callback()
        finally:
            report['passes'][name] = {'attempts': transport.requests - requests,
                'recorded_responses': len(transport.receipts) - offset,
                'recorded_body_bytes': sum(r['bytes'] for r in transport.receipts[offset:]),
                'elapsed_ms': round((time.monotonic()-start)*1000, 3)}
    try:
        measure('PREFLIGHT', transport.preflight)
        with closing(Journal(':memory:')) as delta, closing(Journal(':memory:')) as full:
            adapter = Adapter(transport, repo_id, transport.repository)
            first = now(); instant(first)
            def sync(journal, at, complete):
                for kind in kinds:
                    journal.sync(adapter, kind, at, full=complete)
            measure('BASELINE', lambda: sync(delta, first, True))
            before = {k: _semantic(delta, repo_id, k) for k in kinds}
            delta.db.backup(full.db)
            second = now(); require(instant(second) >= instant(first), 'comparison time regression')
            measure('DELTA', lambda: sync(delta, second, False))
            measure('FULL', lambda: sync(full, second, True))
            report['phase'] = 'COMPARE'
            for k in kinds:
                d = _semantic(delta, repo_id, k); f = _semantic(full, repo_id, k)
                report['comparison'][k] = {'equal': d == f and delta.checkpoint(repo_id,k) == full.checkpoint(repo_id,k),
                    'observed_change': d != before[k], 'present': len(delta.view(repo_id,k)['present_ids'])}
            transport._time_check()
            report['status'] = 'OBSERVED_EQUIVALENCE' if all(x['equal'] for x in report['comparison'].values()) else 'INCONCLUSIVE_MISMATCH'
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError, sqlite3.Error):
        transport.stopped = True  # no automatic retry or further acquisition
        report['comparison'] = {}
    finally:
        transport.stopped = True
        if report['status'] == 'BLOCKED' and transport.quota_reason == 'NONE':
            transport.quota_reason = 'APPLICATION_OR_DEADLINE_UNKNOWN'
        report.update(attempts=transport.requests, budget=transport.budget, initial_quota=transport.initial_quota, last_quota=transport.quota,
                      quota_policy='DB-QUOTA-001/v1', quota_diagnostics=transport.quota_diagnostics())
    return report
