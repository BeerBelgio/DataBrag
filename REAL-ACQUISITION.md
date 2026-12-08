# Real Acquisition — first bounded pilot

> Historical B03/B04/B05 evidence is preserved below; the subsequent FC08 acquisition does not extend the earlier pilot. See [FC08-PRODUCTION.md](FC08-PRODUCTION.md) for the accepted FC08 status. No fresh authority is implied.


**Historical evidence on 0.7.1 CANDIDATE · B03-LIVE-02, B04-A-LIVE-01, B04-B-LIVE-01, B05 and B05-CONSUMER-01 completed · further live execution and T1 promotion NOT_AUTHORIZED.**

`pilot.py` is an optional validation harness, not an automatic collector, a CLI or a migration. It is tested with fictional responses. The core transport and journal are unchanged. Use only `PilotRest` for this first live pilot; the low-level `Rest` remains available but is not the approved pilot path.

## Authorization and execution boundaries (each future attempt requires separate approval)

- One explicitly approved small repository, stable numeric repository ID and selected kinds. Start with repository, commit, PR, branch, release and run only if each is authorized; no supplementary detail retrieval. No changes to induce activity.
- Credential explicitly approved for read-only access to the selected repository and resources; any new temporary credential requires separate owner approval. No credential output, environment discovery or remote writes. If an appropriate credential is not available, BLOCKED. The caller provides it through a local approved provider; do not paste it into chat or source files. `approved=True` is a manual execution flag, not evidence of permission.
- Retain REST API version `2022-11-28` for comparability. Maximum 100 attempted GET requests total, including a single `/rate_limit` preflight. No retries, redirects, scheduling, Actions or parallel acquisition. The preflight counts against the harness budget even though it does not consume the REST primary quota; secondary limits can still apply.
- DB-QUOTA-001/v1: reconcile the validated core body and core headers at preflight; use header snapshot for provider telemetry and the stricter values for local authorization. Maintain a nonincreasing allowance (subtract one per attempted chargeable GET, then take the minimum with observed remaining), a nondecreasing reserve max(1,000, ceil(limit/5)) across observed limits, and coverage of the entire unused request budget. Require valid, unique core quota headers; reject non-core, missing, malformed or duplicate quota headers. Effective reset and its monotonic projection never extend; stop at expiry, including during a request. No rollover or renewed local budget. Other clients share quota; the reserve is not a guarantee against concurrent consumption. Socket timeout up to 20 seconds; check a 15-minute deadline before/after requests. A separate process watchdog is required for a strict wall-clock cutoff. No automatic retries.
- Run from a verified checkout with private local execution. B03 journals were temporary in memory; B04-A uses separately authorized private persistent storage outside the checkout. Never distribute raw runtime artifacts; do not overwrite a sealed baseline. Report only aggregate per-pass measurements and per-kind comparisons, never payloads, source identifiers, headers containing credentials or original response bodies. Do not upload the report unless owner approves. No changes to the existing production database or consumer.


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

This supports the quota policy and full/delta agreement for this session only. At the B03 checkpoint, real changes between acquisitions, persistent journal state and restore with real data, private repositories, nonempty release/run observations, Intel, general quota-drift behavior and equivalence to a production collector were still unverified. The subsequent B04 evidence below narrows some of these gaps. No production certification or engine version change follows from this report.

## B04-A persistent live evidence — 2026-11-30

Tested source: 0.7.1 CANDIDATE, commit [`5d506aac6a891d8c6008cacb0295799097720af8`](https://github.com/BeerBelgio/DataBrag/commit/5d506aac6a891d8c6008cacb0295799097720af8), tree `2f330410fe9b3b691a7b6a766fd28f695d7c2760`. Target: public DataBrag repository. Runtime: macOS Intel x86_64, Python 3.9.6, SQLite 3.43.2. External harness only; engine unchanged.

The initial persistent synthetic kit and R1 failed on the tested Intel SQLite runtime because sidecar files remained after close/finalization. R2 isolated the working database from a standalone restored copy using the existing logical archive interface. R2 passed 15/15 synthetic tests on Linux and Intel. The B04-A external kit passed 15 persistence and 10 live-boundary tests on Intel before separate owner approval. No manual sidecar deletion or relaxation of sealed-database validation was required.

B04-A-LIVE-01: 1 preflight + 23 FULL baseline GETs; all 24 attempts, dispatches, returns and receipts matched and returned HTTP 200. Status `BASELINE_SEALED`, phase `SEAL`; supervisor `EXITED`, `worker_exit: 0`, `coverage: COMPLETE`, `report_validation: PASS`. The quota guard tolerated one one-second earlier reset, with no limit change or remaining increase, and reason `NONE`. Within the 100-GET ceiling. Observed counts: repository 1, commits 25, PRs 10, branches 2, releases 0, runs 0. Cutoff 2026-11-30T17:58:10Z. Owner confirmed credential revocation; no credentials or private runtime artifacts are distributed.

A subsequent local read-only verification returned `BASELINE_READONLY_PASS` with the same database SHA-256, six checkpoints, the same observed counts and zero network requests. This establishes persistence and reopening within the tested local scope, including the sealing procedure using logical export/restore. It is not a general real-data portability, crash-consistency or disaster-recovery certification.

B04-B-PREP-01 passed 26/26 native offline regressions. A first interactive canary was blocked for an undetermined reason; a subsequent manual and paste diagnostic passed with fictional input. B04-B-KIT-LIVE-01 passed 42/42 native Intel offline tests (15 persistence, 11 boundary, 16 supervisor), with all three exit codes zero and checkout integrity preserved. The external supervisor tests use simulated network responses. Its future separately authorized live comparison uses the unchanged sealed T0, independent DELTA/FULL copies and a common later cutoff, with independent supervisor validation. Only equivalence with observed changes may yield a candidate T1; never promote automatically. A documentation update is genuine project activity, not a synthetic event manufactured for a test.

Evidence is from owner-operated aggregate reports and terminal transcripts. The private live database has not been independently inspected outside the owner's machine. At the B04-A checkpoint, B04-B real changed-state comparison and separate B05 real-data portability were still pending; see the subsequent bounded evidence below. Nonempty real release/run scopes, private-repository acquisition, B04 native M5 compatibility and production collector equivalence remain unverified. Further live execution is NOT_AUTHORIZED.

## B04-B persistent changed-state comparison — 2026-11-30

Same pinned technical source and Intel runtime as B04-A. The separate owner-approved B04-B-LIVE-01 attempt used the verified original T0 and independent DELTA/FULL copies. A legitimate documentation PR (#11) merged after T0, before the common T1 cutoff (2026-11-30T18:24:10Z). The local technical checkout remained pinned to the #10 tree.

| Phase | GET attempts | HTTP 200 |
|---|---:|---:|
| PREFLIGHT | 1 | 1 |
| DELTA | 23 | 23 |
| FULL | 23 | 23 |
| Total | 47 | 47 |

All 47 attempts, dispatches, wire returns and receipts matched. DB-QUOTA-001/v1: one earlier reset change, no limit change or remaining increase, protected floor 1,000, reason NONE. Supervisor: EXITED, worker_exit 0, coverage COMPLETE, report_validation PASS. Worker: OBSERVED_EQUIVALENCE_WITH_CHANGE, phase SEAL. All six kinds agreed; changes were observed for branch, commit and PR only. Present counts: repository 1, commits 27, PRs 11, branches 2, releases 0, runs 0. No specific branch identity is established by the aggregate report. DELTA did not reduce GET count in this small pilot; no throughput or response-byte advantage is demonstrated.

The candidate T1 digest matched the sealed DELTA database; its parent digest matched the original T0. FULL and DELTA physical/logical archive digests differ; the separately checked semantic comparison excludes strategy-specific metadata. T1 was not promoted. The owner confirmed credential revocation; the supplied transcript did not display a credential.

## B05 local real-data archive roundtrip — 2026-11-30

The external B05-PREP-01 native Intel gate passed 10/10 offline tests on Python 3.9.6 / SQLite 3.43.2. After explicit local approval, the real-data test returned PORTABILITY_PASS, B05_EXIT=0 and CHECKOUT_AFTER_PASS. T1 was exported using the private logical archive interface and restored to a fresh independent local destination. The re-export and semantic comparison agreed, with all six checkpoints and the same 41 present entities. The source and restored SQLite SHA-256 also matched in this run; binary equality is an observed additional result, not a portability contract across SQLite versions or hosts. The archive size reported was 92,855 bytes. Four negative controls (existing destination, tampered data, tampered manifest and incorrect trust digest) were rejected. The report confirmed source preservation, zero network requests and promotion_authorized=false.

Evidence: owner-operated local aggregate reports and terminal transcripts. The private databases, archives, digests and raw logs are not published here and were not remotely inspected. This is same-host logical portability evidence, not cross-machine migration, power-loss recovery, general backup certification or production readiness. At the B05 checkpoint, real minimized consumer export/validation was pending; see below. B04/B05 native M5, nonempty release/run scopes, private-repository acquisition and B06 production-collector equivalence remain pending. No new engine version, T1 promotion, further live attempt or public data export is authorized.

## B05-CONSUMER-01 — 2026-11-30

Same pinned 0.7.1 technical source and Intel runtime as B04-A/B. The external kit passed 31/31 native offline regressions (10 B05, 14 original consumer, 7 integrated), with all exit codes zero and checkout integrity preserved. Following separate local approval, the real-data gate returned CONSUMER_PASS and CONSUMER_EXIT=0. The independent consumer accepted `chronicle-projection/0.2` in pseudonymous mode; the original T1 and B05 restored source produced identical projections. The consumer process received the snapshot, not the database path, and reported no engine import. This is process separation, not OS-level filesystem isolation.

42 observations across six scopes: repository 1, commits 27, PRs 11, branches 3, releases 0, runs 0. Each scope had two revisions and two coverage windows; no corrections. The source had 41 present entities. Observations must not be interpreted as unique source events or eligible contributions. Projection size 19,068 bytes. The five negative controls (body, extra field, manifest, trust digest, unsupported schema) were rejected; the previous valid view and sources were preserved. Zero network requests, no persistent identity key, no promotion or publication. Pseudonymization is not anonymity; the temporary key is not a stable cross-session identity policy.

Evidence is from the owner's aggregate report and terminal transcript, not remote inspection of private data. No actual DES/DiGEST integration or B06 equivalence is demonstrated. 0.8.0 staging tests use fictional fixtures, not the private archives or frozen 0.7.1 live kits.

## B03 method

1. Preflight and acquire full baseline for selected scopes. Copy that exact logical journal into a second in-memory database.
2. At a common second cutoff, run incremental acquisition and full reconciliation sequentially on the two copies. Compare current resources, logical observation history, account associations and checkpoints; exclude physical row IDs, last_seen, request receipts and coverage strategy. Record attempts, recorded response counts/body bytes, elapsed milliseconds and observed quota per session. Failed or rejected responses may lack body measurements; body bytes are not total wire traffic. Quota changes may include other clients.
3. `OBSERVED_EQUIVALENCE` means agreement for this run and selected sources, not source completeness or equivalence to a separate production collector. `INCONCLUSIVE_MISMATCH` means drift or mismatch needing diagnosis, not proof of a specific cause. `BLOCKED` means the run did not complete; discard partial comparisons. Both modes can miss data. Do not extend the budget or repeat without separate approval.

Synthetic first-pilot fixture (page size 100): no-change 69 attempts total (1 preflight + 23 baseline + 22 delta + 23 full); change 70 (1 + 23 + 23 + 23). Delta/full recorded response body bytes 5708/6555 and 8730/9352 respectively. Both match on six scopes. These tiny fixtures are not a forecast for real repositories, costs, traffic or latency. Same-head account changes produce INCONCLUSIVE_MISMATCH, as intended.

## Offline verification

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle test_private_archive test_consumer test_pilot`

GitHub documentation checked 2026-11-25: [API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions), [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api?apiVersion=2022-11-28), [rate limit endpoint](https://docs.github.com/en/rest/rate-limit/rate-limit). See the bounded B03 and B04 evidence above for the specific native runtimes and live scopes. General live compatibility, live watchdog expiry and comparison against the actual production collector remain unverified.
