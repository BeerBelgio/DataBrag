"""Bounded first acquisition pilot. No automatic execution or persistent state."""
import re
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
        self.deadline = time.monotonic() + seconds
        self.quota = None
        self.initial_quota = None
        self._preflighting = False
        raw_exchange = self._exchange
        def guarded(target, headers):
            self._time_check()
            w = raw_exchange(target, headers)
            self._time_check()
            if not self._preflighting and isinstance(w, Wire) and w.status == 200:
                h = {k.lower(): v for k, v in w.headers.items()}
                require(h.get('x-ratelimit-resource') == 'core', 'unexpected quota resource')
                values = [h.get('x-ratelimit-' + k) for k in ('limit', 'remaining', 'reset')]
                require(all(isinstance(v, str) and re.fullmatch(r'[0-9]{1,20}', v) for v in values), 'missing or invalid quota headers')
                limit, remaining, reset = map(int, values)
                require(limit == self.quota['limit'] and reset == self.quota['reset'] and 0 <= remaining <= self.quota['remaining'], 'quota window drift')
                self.quota = dict(limit=limit, remaining=remaining, reset=reset)
                require(remaining >= self._floor(limit), 'quota floor reached')
            return w
        self._exchange = guarded

    def _time_check(self):
        require(time.monotonic() < self.deadline, 'pilot deadline reached')

    def _floor(self, limit):
        return max(1000, (limit + 4) // 5)

    def _allowed(self, path, q):
        if self._preflighting:
            require(path == '/rate_limit' and q == {}, 'invalid preflight endpoint')
        else:
            super()._allowed(path, q)

    def preflight(self):
        try:
            require(not self.stopped and self.requests == 0 and self.quota is None, 'preflight already attempted')
            self._preflighting = True
            core = super().get('/rate_limit', {}).body['resources']['core']
            limit, remaining, reset = (core[k] for k in ('limit', 'remaining', 'reset'))
            require(all(type(v) is int for v in (limit, remaining, reset)), 'invalid core quota')
            require(0 <= remaining <= limit and reset > time.time(), 'invalid quota window')
            require(remaining >= self._floor(limit) + self.budget - 1, 'insufficient quota reserve')
            self.quota = dict(limit=limit, remaining=remaining, reset=reset)
            self.initial_quota = dict(self.quota)
            return dict(self.quota)
        except Exception:
            self.stopped = True
            raise Blocked('pilot preflight blocked') from None
        finally:
            self._preflighting = False

    def get(self, path, q):
        try:
            self._time_check()
            require(self.quota is not None and self.quota['remaining'] > self._floor(self.quota['limit']) and self.quota['reset'] > time.time(), 'quota preflight required or reserve exhausted')
            return super().get(path, q)
        except Exception:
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
        report.update(attempts=transport.requests, budget=transport.budget, initial_quota=transport.initial_quota, last_quota=transport.quota)
    return report
