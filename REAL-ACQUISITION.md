# Real Acquisition — first bounded pilot

**0.7.1 CANDIDATE · B03-LIVE-02 completed · further live execution NOT_AUTHORIZED.**

`pilot.py` is an optional validation harness, not an automatic collector, a CLI or a migration. It is tested with fictional responses. The core transport and journal are unchanged. Use only `PilotRest` for this first live pilot; the low-level `Rest` remains available but is not the approved pilot path.

## Authorization and execution boundaries (each future attempt requires separate approval)

- One explicitly approved small repository, stable numeric repository ID and selected kinds. Start with repository, commit, PR, branch, release and run only if each is authorized; no supplementary detail retrieval. No changes to induce activity.
- Credential explicitly approved for read-only access to the selected repository and resources; any new temporary credential requires separate owner approval. No credential output, environment discovery or remote writes. If an appropriate credential is not available, BLOCKED. The caller provides it through a local approved provider; do not paste it into chat or source files. `approved=True` is a manual execution flag, not evidence of permission.
- Retain REST API version `2022-11-28` for comparability. Maximum 100 attempted GET requests total, including a single `/rate_limit` preflight. No retries, redirects, scheduling, Actions or parallel acquisition. The preflight counts against the harness budget even though it does not consume the REST primary quota; secondary limits can still apply.
- DB-QUOTA-001/v1: reconcile the validated core body and core headers at preflight; use header snapshot for provider telemetry and the stricter values for local authorization. Maintain a nonincreasing allowance (subtract one per attempted chargeable GET, then take the minimum with observed remaining), a nondecreasing reserve max(1,000, ceil(limit/5)) across observed limits, and coverage of the entire unused request budget. Require valid, unique core quota headers; reject non-core, missing, malformed or duplicate quota headers. Effective reset and its monotonic projection never extend; stop at expiry, including during a request. No rollover or renewed local budget. Other clients share quota; the reserve is not a guarantee against concurrent consumption. Socket timeout up to 20 seconds; check a 15-minute deadline before/after requests. A separate process watchdog is required for a strict wall-clock cutoff. No automatic retries.
- Run from a verified checkout with private local execution. Journals are temporary in memory; discard them at exit. Report only aggregate per-pass measurements and per-kind comparisons, never payloads, source identifiers, headers containing credentials or original response bodies. Do not upload the report unless owner approves. No changes to the existing production database or consumer.


DB-QUOTA-001 offline accepted in the pre-version candidate; version assignment to 0.7.1 CANDIDATE has a separate gate. The pilot report adds `quota_policy` and `quota_diagnostics` (fixed reason vocabulary, drift counters, allowance, protected floor, effective reset). `initial_quota` and `last_quota` are validated header snapshots accepted by the quota guard, not proof of body acceptance or primary-quota cost. Drift counters describe validated observations, including observations that fail reserve checks. Historical B02 kit/report remains frozen. B03 was authorized only for its individual attempts with an external reviewed launcher. Further attempts remain NOT_AUTHORIZED.

## B03 bounded live evidence — 2026-11-30

Tested source: 0.7.1 CANDIDATE, commit [`ff8c99f1d85251807b0d5cc3cd564a809a16684c`](https://github.com/BeerBelgio/DataBrag/commit/ff8c99f1d85251807b0d5cc3cd564a809a16684c), tree `19b09a29ae0c538942a0163cc4ea2fb1b9aa14ad`. Target: the public DataBrag repository itself. Evidence source: owner-operated local pilot, recovered aggregate report and supervisor receipt; the original local files were not independently inspected remotely. The external launcher, credentials and raw runtime artifacts are not distributed in this repository.

The external KIT-OFFLINE-01 passed 11/11 tests on M5 Python 3.9.6 and 3.12.14. KIT-LIVE-01 R1 subsequently passed 11/11 on each runtime after correcting a macOS environment metadata guard. The watchdog termination was tested offline using a shortened threshold; 900 seconds is the configured maximum, not a measured live expiry. B03-LIVE-01 stopped at preflight with HTTP 401 after one GET and a valid supervisor report. A separate authentication check with a new credential returned HTTP 200. The earlier 401 cause is not established.

B03-LIVE-02, separately authorized, used M5 Python 3.12.14, a read-only temporary credential, in-memory journals, one sequential session and the unchanged tested source. The owner confirmed credential revocation afterward.

| Phase | GET attempts | Recorded responses |
|---|---:|---:|
| PREFLIGHT | 1 | 1 |
| BASELINE | 23 | 23 |
| DELTA | 22 | 22 |
| FULL | 23 | 23 |
| Total | 69 | 69 |

All 69 returned HTTP 200; dispatch, wire returns and receipts each equal 69. The supervisor reported `EXITED`, `worker_exit: 0`, `coverage: COMPLETE` and `report_validation: PASS`. `OBSERVED_EQUIVALENCE` was reported for all six kinds: repository (1), commit (23), PR (9), branch (2), release (0), run (0). Every kind had `observed_change: false`. These are observed counts, not a proof of complete history; empty release/run scopes do not establish nonempty-scope behavior. The quota guard recorded one `RESET_CHANGED` (one second earlier), zero `LIMIT_CHANGED` and `REMAINING_INCREASED`, reason `NONE`, protected floor 1,000. The 100-GET ceiling was not exceeded. The preserved local reports were recovered after loss of terminal output. The first attempt remains frozen; no retry or further acquisition is authorized.

This supports the quota policy and full/delta agreement for this session only. Real changes between acquisitions, persistent journal state and restore with real data, private repositories, nonempty release/run observations, Intel, general quota-drift behavior and equivalence to a production collector remain unverified. No production certification or engine version change follows from this report.

## Method

1. Preflight and acquire full baseline for selected scopes. Copy that exact logical journal into a second in-memory database.
2. At a common second cutoff, run incremental acquisition and full reconciliation sequentially on the two copies. Compare current resources, logical observation history, account associations and checkpoints; exclude physical row IDs, last_seen, request receipts and coverage strategy. Record attempts, recorded response counts/body bytes, elapsed milliseconds and observed quota per session. Failed or rejected responses may lack body measurements; body bytes are not total wire traffic. Quota changes may include other clients.
3. `OBSERVED_EQUIVALENCE` means agreement for this run and selected sources, not source completeness or equivalence to a separate production collector. `INCONCLUSIVE_MISMATCH` means drift or mismatch needing diagnosis, not proof of a specific cause. `BLOCKED` means the run did not complete; discard partial comparisons. Both modes can miss data. Do not extend the budget or repeat without separate approval.

Synthetic first-pilot fixture (page size 100): no-change 69 attempts total (1 preflight + 23 baseline + 22 delta + 23 full); change 70 (1 + 23 + 23 + 23). Delta/full recorded response body bytes 5708/6555 and 8730/9352 respectively. Both match on six scopes. These tiny fixtures are not a forecast for real repositories, costs, traffic or latency. Same-head account changes produce INCONCLUSIVE_MISMATCH, as intended.

## Offline verification

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle test_private_archive test_consumer test_pilot`

GitHub documentation checked 2026-11-25: [API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions), [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api?apiVersion=2022-11-28), [rate limit endpoint](https://docs.github.com/en/rest/rate-limit/rate-limit). See the bounded B03 evidence above for native M5 and live scope. General live compatibility, live watchdog expiry and comparison against the actual production collector remain unverified.
