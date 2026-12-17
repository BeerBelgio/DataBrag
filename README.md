<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/databrag-wordmark-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/databrag-wordmark-light.svg">
    <img alt="DataBrag — Because every [bit] of data counts." src="./assets/databrag-wordmark-light.svg" width="720">
  </picture>
</h1>

An independent engine for collecting, preserving and verifying activity data worth showing off.

**0.10.0 · SOURCE PRE-RELEASE CANDIDATE**

Experimental source-available software: a persistent observation journal with GitHub REST adapters and a separately bounded DES-specific FC08 snapshot path. No renderer, private runtime configuration, stored credentials or customer data are included. No telemetry or implicit source enrollment. The generic observation engine has no scheduler; the separately authorized DES operational recovery path supports recurring event-driven Intake and controlled milestone publication. DataBrag is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). See [NOTICE.md](NOTICE.md) for attribution, scope, commercial permissions and separate wordmark rights.

## Purpose
Development activity is worth showing off. DataBrag makes that activity traceable without requiring disclosure of confidential source contents, credentials or unnecessary personal information. Activity counts, event types and dates can be shared deliberately; pseudonymization is optional, not a universal requirement. No public export is authorized by default.

The software must not become the exclusive owner of the history it collects. Portable, documented exports are a design goal. The minimized Development Chronicle export and private logical archive with persistent restore are available offline. See [CHRONICLE.md](CHRONICLE.md) and [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md). DataBrag preserves observations and evidence; consumers decide how to interpret and present them. The standalone `consumer.py` reader validates minimized snapshots without access to the database; see [CONSUMER.md](CONSUMER.md).

See [ROADMAP.md](ROADMAP.md) for development gates and [NOTICE.md](NOTICE.md) for credits and distribution status.

## MC01 R2 — Operational recovery

The 0.10.0 source pre-release candidate consolidates the installed MC01 R2 path. DataBrag owns the qualified checkpoint and snapshot-output references; DES retains eligibility and authority, and DiGEST renders and publishes the Garden. MERGES, COMMITS and RELEASES are operational in BASELINE_DELTA; PROJECTS and ACTIVITIES are FULL; BUILDS, REVISIONS and TEST SESSIONS remain BASELINE_ONLY pending MC02. This describes the installed service at the reviewed checkpoint, not a grant to another installation.

The persistent milestone journal binds owner authorization, one armed source, a single publication attempt and the original native receipt. The first INDEX 0.27.0 milestone was recovered and adopted exactly once. Multi-repository draft authorization is scoped to one registered repository per temporary App token. The publisher and Intake remain separate: after the original receipt succeeds, the owner invokes the qualified Intake to reconcile the milestone; the publisher must not be rerun. Replay preserves existing credits. The source distribution changes the publisher action input to the supported `client-id` of the same GitHub App, with unchanged key and per-token scope. Administrative configuration and rebind must be independently qualified before publication.

See [MC01-PROD-R2-PERSISTENT.md](MC01-PROD-R2-PERSISTENT.md) and [MC01-PROD-R1.md](MC01-PROD-R1.md) for the persistent and runtime contracts. No archive engine or snapshot schema bump, new source grant, MC02 activation or new live authority is implied by the source release.

## FC08 — First Production Snapshot

DES FIRST LIVE CLOSED / DES ACCEPTED (2026-12-08). The first real informational snapshot was acquired on 2026-12-04 and published on 2026-12-08 under separate exact owner authority. The independent readback matched the approved 5,786 bytes. DES owns catalog and eligibility authority; DataBrag provides the validated snapshot; DiGEST consumes it for artistic interpretation.

The contract is databrag-snapshot/0.1 with real policy FC08-INFORMATIONAL/1. Four public sources, 12 coverage entries, six historical metrics BASELINE_ONLY/FROZEN and two catalog metrics (PROJECTS and ACTIVITIES) FULL/QUALIFIED_SCOPE. No new credit is inferred from observations, publication or automation. See [FC08-PRODUCTION.md](FC08-PRODUCTION.md) for immutable pins, limits and evidence. The 0.9.0 source pre-release consolidated this first-publication path; its historical limits precede MC01 R2. No new native runtime matrix is claimed.

## Historical 0.8.0 and earlier evidence

The sections below preserve the scope of the earlier engine and archive gates; their historical limitations are not claims about the subsequently accepted FC08 integration.

### First bounded live acquisition

On 2026-11-30, the owner-operated B03-LIVE-02 pilot on the public DataBrag repository completed with `OBSERVED_EQUIVALENCE`: 69/69 HTTP 200 responses within a 100-GET budget, and agreement for all six selected kinds. No changes were observed between acquisitions. The external, separately reviewed R1 supervisor and in-memory pilot ran on macOS M5 / Python 3.12.14. A one-second quota reset change was tolerated under DB-QUOTA-001/v1. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md) for the exact tested baseline, evidence scope and limitations. This is bounded pilot evidence, not a production or general live-compatibility certification; no further live execution is authorized by this result.

### Persistent live baseline

On 2026-11-30, the separately authorized B04-A-LIVE-01 pilot on macOS Intel (Python 3.9.6 / SQLite 3.43.2) completed with `BASELINE_SEALED`: 24/24 HTTP 200 responses, a standalone private database and validated supervisor receipt. A later offline process reopened the baseline read-only, verified its unchanged digest and all six checkpoints, and issued no network requests. External B04-B preparation and supervisor gates passed 42/42 synthetic tests on that Intel runtime. The separately authorized B04-B-LIVE-01 comparison then returned `OBSERVED_EQUIVALENCE_WITH_CHANGE` with 47/47 HTTP 200 responses and agreement on all six kinds, including observed changes in commits, PRs and branches. The B05 offline gate independently exported and restored the candidate baseline on the same Intel runtime, with identical re-export, semantic equality, six checkpoints, preserved source baselines and zero network requests. T1 remains a candidate; no automatic promotion or new live execution is authorized. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md). The external kits and private runtime data are not distributed here.

### Independent real-data consumer

B05-CONSUMER-01 passed on the same Intel runtime using the pinned 0.7.1 source: a pseudonymous `chronicle-projection/0.2` snapshot with 42 observation records across six selected scopes (41 current entities in the private source), identical projection from the original and restored databases, and independent reader validation. Five negative controls were rejected, the previous valid view was retained, and zero network requests were made. No stable cross-session identity, public export, DES or DiGEST integration is certified. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md).

The 0.8.0 candidate was a consolidation of the generic engine and archive evidence. New private exports identify 0.8.0; trusted 0.6.0, 0.7.0 and 0.7.1 archives remain readable. The archive and Chronicle schemas, quota policy and acquisition engine are otherwise unchanged. The earlier real-data results belong to the exact 0.7.1 source, not a live 0.8.0 test. The offline native matrix passed; owner review/merge remains separate; no migration, promotion or publication is authorized.

### 0.8.0 offline acceptance

The full 237-test synthetic suite passed on Linux x86_64 (Python 3.13.5 / SQLite 3.46.1), macOS Intel (3.9.6 / 3.43.2), and macOS M5 arm64 (3.9.6 / 3.51.0 and 3.12.14 / 3.53.1). All runs used the sealed staging tree `35b2f00851b5b8cbdf1f48b5c1a3f0699397c694`. The two M5 native reports verified 48/48 source manifest entries before and after each run, identical demo output, and exit 0. Only documentation and its manifest are updated after the tested tree; executable code, tests, fixtures and VERSION remain byte-identical. See [SQLITE-RUNTIME-COMPAT.md](SQLITE-RUNTIME-COMPAT.md). No live 0.8.0 acquisition, real-data migration, cross-host archive transfer or production certification is claimed.

## Quick verification (offline)
Historical 0.7.0 evidence: 199/199 on the tested Linux and M5 reference runtimes. The pre-version DB-QUOTA-001 + SQLite compatibility candidate passed 228/228 on Linux and both tested M5 runtimes. Versioned 0.7.1 has a separate offline acceptance gate (230 tests); results belong to the exact sealed tree. The separate B03, B04-A, B04-B and B05 results are documented above; no production certification.

Python standard-library runtime; tested pre-version candidate combinations: Linux Python 3.13.5 / SQLite 3.46.1, macOS M5 Python 3.9.6 / SQLite 3.51.0 and Python 3.12.14 / SQLite 3.53.1. The bounded B04 pilot adds evidence for the specific Intel runtime above; it is not a blanket Python 3.9+ or Intel compatibility claim. Python standard library only. The local Git regression requires `git` (tested 2.47.3 and Apple Git 2.50.1). Run from an extracted directory:

```sh
python3 -B -m unittest discover -v
python3 -B demo.py
```

No Node or remote service is required. No live connection is made by these commands. The demo uses fictional records, an in-memory database and an injected wire transport.

## Interface and boundaries
- `adapters.py`: six GitHub-shaped adapters, pinned main ancestry and updated PR window; conservative full observation of branches, releases and workflow runs. Repository ID guards each scope. Full and incremental modes share normalization. `main` only; not all refs. Supported endpoint subset, not a general GitHub client.
- `evidence.py`: `Journal.sync(adapter, kind, until, full=False)` records observations and coverage with the checkpoint in one SQLite transaction. `Journal.refresh_commit(adapter, sha, at)` explicitly refreshes account associations without changing Git objects. Each journal uses its own SQLite connection; serialize use of an adapter and REST session. Observations are not a complete event feed. `full=True` is a reconciliation on request; no scheduler. An overlap is configurable (default 300 s), not a guarantee of completeness.
- `Journal.removal_receipts(repo, kind, rid)` preserves private explicit-removal receipts independently of state transitions. Use `Journal.apply_observed` for atomic coverage and receipt persistence. See [EVIDENCE.md](EVIDENCE.md) for correlation, replay and review semantics; legacy low-level `Memory` does not implement this policy.
- `details.py`: optional commit detail (bounded file list), PR detail (bounded commits/files), release-tag peel. These are observations, not authenticated actor/acceptance/publication proofs. No inference of eligibility. Signature fields are API assertions; cryptographic verification and historical event authenticity are separate work. Arbitrary comments, user lookups, immutable document manifests, and original publication proofs are not covered.
- `transport.py`: explicit allowlist, GET-only to the fixed HTTPS host, no proxy discovery, automatic redirects, retries, caching, or environment token lookup. Explicit API version and request budget. `live=True` requires a caller-supplied token provider; this generic transport was exercised in the bounded B03, B04-A and B04-B pilots; the separate FC08 read-only admission path was exercised once under its own authority. Do not enable without a separate review of permissions and budget. A 403/404/429 or redirect stops the session; missing resources are never inferred deleted from such errors. The caller must independently verify a renamed locator against repository ID before configuring a new session. Timeout is socket-level, not a strict whole-session wall deadline. The adapter rejects 304 (no cache implemented). A quota floor is checked on each response; the first request is necessarily made before inspecting those headers. Response receipts retain hashes, not full raw bodies.
- `memory.py`: low-level experimental core and test helpers; use `Journal` for the evidence/coverage interface. `git_source.py`: local Git-only reachability diagnostic, not interchangeable with REST GitHub identity observations. `fixture.py`, `mock_source.py`, `test_*.py`, `demo.py`: fictional fixtures and offline tests.

- `pilot.py`: optional first-pilot harness with explicit live approval, quota preflight, request budget and full/delta comparison. Offline verification and bounded B03/B04 live evidence using external reviewed harnesses; see [REAL-ACQUISITION.md](REAL-ACQUISITION.md). Low-level `Rest` is not the approved pilot path.

- `fc08_admission.py`, `operational_snapshot.py`: pinned FC08 admission, bounded collection and qualified aggregate decisions, separate from the fictional provider.
- `fc08_github_writer.py`, `snapshot_output.py`, `fc08_publish.py`: exact first publication, non-force update and independent postcheck. First-seed authority is consumed; no scheduler.

## Private runtime data
Do not use actual data in this source tree, fixture files, examples, or logs. Create a private state directory outside any source checkout, with owner-only permissions (POSIX 0700; database 0600); pass that directory's DB path and explicit source root to `Journal`. The file guard is designed for cooperative local use, not hostile concurrent filesystem modification. SQLite is unencrypted; protect the directory, backups, WAL/SHM, exports and process memory. The engine intentionally preserves source messages and selected account/evidence fields: these can be sensitive even without credentials. Store tokens in an external approved provider; do not log headers or exception bodies. The raw `Memory` API does not enforce the `Journal` file guard. No implicit migration of previous database versions. Restore trusted 0.6.0, 0.7.0, 0.7.1 or 0.8.0 logical archives to a fresh destination; new exports still identify archive engine 0.8.0 in source distribution 0.9.0. No new archive engine version or reader allowlist is introduced. Restore stages a standalone DELETE-mode SQLite file, and normal Journal use enables WAL. Do not open new state with the old writer. No claim of protection from a malicious caller or full data-loss prevention. No remote upload or third-party analytics.

## Known limitations
Polling cannot reconstruct unseen events between polls or guarantee snapshot isolation; duplicate/coverage checks cannot prove missing pages when the provider omits totals or links. Late PR records beyond overlap may require manual full reconciliation. Old account associations need explicit refresh; same-head acquisition alone does not refresh them. Coverage records explicitly label this uncertainty. Historical Git objects, current reachability and resource deletion are distinct. A source response hash is integrity metadata, not a signed receipt; the original wire payload is not persisted. Current tag resolution is not original publication proof. No distributed concurrency, production migration, general live-network or cross-platform portability certification. Synthetic removal evidence is not authenticated source evidence; branch incarnation cannot be inferred from a name, SHA or timestamp. License terms are documented in [LICENSE.md](LICENSE.md) and [NOTICE.md](NOTICE.md). The repository became public on 2026-11-30 by separate owner decision; public visibility does not authorize live execution or publication of private runtime data.
