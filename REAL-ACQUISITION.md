# Real Acquisition — first bounded pilot

**0.6.0 CANDIDATE · preparation only · live NOT_RUN / NOT_AUTHORIZED.**

The new `pilot.py` is an optional validation harness, not an automatic collector, a CLI or a migration. It is tested with fictional responses. The core transport and journal are unchanged. Use only `PilotRest` for this first live pilot; the low-level `Rest` remains available but is not the approved pilot path.

## Proposed authorization and execution

- One explicitly approved small repository, stable numeric repository ID and selected kinds. Start with repository, commit, PR, branch, release and run only if each is authorized; no supplementary detail retrieval. No changes to induce activity.
- Existing credential explicitly approved for read-only access to the selected repository and resources. No new credentials, credential output, environment discovery or remote writes. If an appropriate credential is not available, BLOCKED. The caller provides it through a local approved provider; do not paste it into chat or source files. `approved=True` is a manual execution flag, not evidence of permission.
- Retain REST API version `2022-11-28` for comparability. Maximum 100 attempted GET requests total, including a single `/rate_limit` preflight. No retries, redirects, scheduling, Actions or parallel acquisition. The preflight counts against the harness budget even though it does not consume the REST primary quota; secondary limits can still apply.
- DB-QUOTA-001/v1: reconcile the validated core body and core headers at preflight; use header snapshot for provider telemetry and the stricter values for local authorization. Maintain a nonincreasing allowance (subtract one per attempted chargeable GET, then take the minimum with observed remaining), a nondecreasing reserve max(1,000, ceil(limit/5)) across observed limits, and coverage of the entire unused request budget. Require valid, unique core quota headers; reject non-core, missing, malformed or duplicate quota headers. Effective reset and its monotonic projection never extend; stop at expiry, including during a request. No rollover or renewed local budget. Other clients share quota; the reserve is not a guarantee against concurrent consumption. Socket timeout up to 20 seconds; check a 15-minute deadline before/after requests. A separate process watchdog is required for a strict wall-clock cutoff. No automatic retries.
- Run from a verified checkout with private local execution. Journals are temporary in memory; discard them at exit. Report only aggregate per-pass measurements and per-kind comparisons, never payloads, source identifiers, headers containing credentials or original response bodies. Do not upload the report unless owner approves. No changes to the existing production database or consumer.


DB-QUOTA-001 offline accepted in the pre-version candidate; version assignment to 0.7.1 CANDIDATE has a separate gate. The pilot report adds `quota_policy` and `quota_diagnostics` (fixed reason vocabulary, drift counters, allowance, protected floor, effective reset). `initial_quota` and `last_quota` are validated header snapshots accepted by the quota guard, not proof of body acceptance or primary-quota cost. Drift counters describe validated observations, including observations that fail reserve checks. Historical B02 kit/report is frozen; this contract is not authorized for a live launcher. B03 HOLD / NOT_AUTHORIZED.

## Method

1. Preflight and acquire full baseline for selected scopes. Copy that exact logical journal into a second in-memory database.
2. At a common second cutoff, run incremental acquisition and full reconciliation sequentially on the two copies. Compare current resources, logical observation history, account associations and checkpoints; exclude physical row IDs, last_seen, request receipts and coverage strategy. Record attempts, recorded response counts/body bytes, elapsed milliseconds and observed quota per session. Failed or rejected responses may lack body measurements; body bytes are not total wire traffic. Quota changes may include other clients.
3. `OBSERVED_EQUIVALENCE` means agreement for this run and selected sources, not source completeness or equivalence to a separate production collector. `INCONCLUSIVE_MISMATCH` means drift or mismatch needing diagnosis, not proof of a specific cause. `BLOCKED` means the run did not complete; discard partial comparisons. Both modes can miss data. Do not extend the budget or repeat without separate approval.

Synthetic first-pilot fixture (page size 100): no-change 69 attempts total (1 preflight + 23 baseline + 22 delta + 23 full); change 70 (1 + 23 + 23 + 23). Delta/full recorded response body bytes 5708/6555 and 8730/9352 respectively. Both match on six scopes. These tiny fixtures are not a forecast for real repositories, costs, traffic or latency. Same-head account changes produce INCONCLUSIVE_MISMATCH, as intended.

## Offline verification

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle test_private_archive test_consumer test_pilot`

GitHub documentation checked 2026-11-25: [API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions), [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api?apiVersion=2022-11-28), [rate limit endpoint](https://docs.github.com/en/rest/rate-limit/rate-limit). Live compatibility, native macOS, strict watchdog and comparison against the actual production collector remain unverified.
