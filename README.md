<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/databrag-wordmark-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/databrag-wordmark-light.svg">
    <img alt="DataBrag — Because every [bit] of data counts." src="./assets/databrag-wordmark-light.svg" width="720">
  </picture>
</h1>

An independent engine for collecting, preserving and verifying activity data worth showing off.

**0.7.1 · CANDIDATE**

Experimental candidate. A source-neutral persistent observation journal with GitHub REST adapters. No application-specific policies, renderer, real configuration, stored credentials, or customer data are included. No automated updates, network jobs, or telemetry. DataBrag is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). See [NOTICE.md](NOTICE.md) for attribution, scope, commercial permissions and separate wordmark rights.

## Purpose
Development activity is worth showing off. DataBrag makes that activity traceable without requiring disclosure of confidential source contents, credentials or unnecessary personal information. Activity counts, event types and dates can be shared deliberately; pseudonymization is optional, not a universal requirement. No public export is authorized by default.

The software must not become the exclusive owner of the history it collects. Portable, documented exports are a design goal. The minimized Development Chronicle export and private logical archive with persistent restore are available offline. See [CHRONICLE.md](CHRONICLE.md) and [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md). DataBrag preserves observations and evidence; consumers decide how to interpret and present them. The standalone `consumer.py` reader validates minimized snapshots without access to the database; see [CONSUMER.md](CONSUMER.md).

See [ROADMAP.md](ROADMAP.md) for development gates and [NOTICE.md](NOTICE.md) for credits and distribution status.

## First bounded live acquisition

On 2026-11-30, the owner-operated B03-LIVE-02 pilot on the public DataBrag repository completed with `OBSERVED_EQUIVALENCE`: 69/69 HTTP 200 responses within a 100-GET budget, and agreement for all six selected kinds. No changes were observed between acquisitions. The external, separately reviewed R1 supervisor and in-memory pilot ran on macOS M5 / Python 3.12.14. A one-second quota reset change was tolerated under DB-QUOTA-001/v1. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md) for the exact tested baseline, evidence scope and limitations. This is bounded pilot evidence, not a production or general live-compatibility certification; no further live execution is authorized by this result.

## Persistent live baseline

On 2026-11-30, the separately authorized B04-A-LIVE-01 pilot on macOS Intel (Python 3.9.6 / SQLite 3.43.2) completed with `BASELINE_SEALED`: 24/24 HTTP 200 responses, a standalone private database and validated supervisor receipt. A later offline process reopened the baseline read-only, verified its unchanged digest and all six checkpoints, and issued no network requests. External B04-B preparation and supervisor gates passed 42/42 synthetic tests on that Intel runtime. The separately authorized B04-B-LIVE-01 comparison then returned `OBSERVED_EQUIVALENCE_WITH_CHANGE` with 47/47 HTTP 200 responses and agreement on all six kinds, including observed changes in commits, PRs and branches. The B05 offline gate independently exported and restored the candidate baseline on the same Intel runtime, with identical re-export, semantic equality, six checkpoints, preserved source baselines and zero network requests. T1 remains a candidate; no automatic promotion or new live execution is authorized. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md). The external kits and private runtime data are not distributed here.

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
- `transport.py`: explicit allowlist, GET-only to the fixed HTTPS host, no proxy discovery, automatic redirects, retries, caching, or environment token lookup. Explicit API version and request budget. `live=True` requires a caller-supplied token provider; live transport was exercised in the bounded B03, B04-A and B04-B pilots only. Do not enable without a separate review of permissions and budget. A 403/404/429 or redirect stops the session; missing resources are never inferred deleted from such errors. The caller must independently verify a renamed locator against repository ID before configuring a new session. Timeout is socket-level, not a strict whole-session wall deadline. The adapter rejects 304 (no cache implemented). A quota floor is checked on each response; the first request is necessarily made before inspecting those headers. Response receipts retain hashes, not full raw bodies.
- `memory.py`: low-level experimental core and test helpers; use `Journal` for the evidence/coverage interface. `git_source.py`: local Git-only reachability diagnostic, not interchangeable with REST GitHub identity observations. `fixture.py`, `mock_source.py`, `test_*.py`, `demo.py`: fictional fixtures and offline tests.

- `pilot.py`: optional first-pilot harness with explicit live approval, quota preflight, request budget and full/delta comparison. Offline verification and bounded B03/B04 live evidence using external reviewed harnesses; see [REAL-ACQUISITION.md](REAL-ACQUISITION.md). Low-level `Rest` is not the approved pilot path.

## Private runtime data
Do not use actual data in this source tree, fixture files, examples, or logs. Create a private state directory outside any source checkout, with owner-only permissions (POSIX 0700; database 0600); pass that directory's DB path and explicit source root to `Journal`. The file guard is designed for cooperative local use, not hostile concurrent filesystem modification. SQLite is unencrypted; protect the directory, backups, WAL/SHM, exports and process memory. The engine intentionally preserves source messages and selected account/evidence fields: these can be sensitive even without credentials. Store tokens in an external approved provider; do not log headers or exception bodies. The raw `Memory` API does not enforce the `Journal` file guard. No implicit migration of previous database versions. Restore trusted 0.6.0 or 0.7.0 logical archives to a fresh destination; new exports identify engine 0.7.1. Restore stages a standalone DELETE-mode SQLite file, and normal Journal use enables WAL. Do not open new state with the old writer. No claim of protection from a malicious caller or full data-loss prevention. No remote upload or third-party analytics.

## Known limitations
Polling cannot reconstruct unseen events between polls or guarantee snapshot isolation; duplicate/coverage checks cannot prove missing pages when the provider omits totals or links. Late PR records beyond overlap may require manual full reconciliation. Old account associations need explicit refresh; same-head acquisition alone does not refresh them. Coverage records explicitly label this uncertainty. Historical Git objects, current reachability and resource deletion are distinct. A source response hash is integrity metadata, not a signed receipt; the original wire payload is not persisted. Current tag resolution is not original publication proof. No distributed concurrency, production migration, general live-network or cross-platform portability certification. Synthetic removal evidence is not authenticated source evidence; branch incarnation cannot be inferred from a name, SHA or timestamp. License terms are documented in [LICENSE.md](LICENSE.md) and [NOTICE.md](NOTICE.md). The repository became public on 2026-11-30 by separate owner decision; public visibility does not authorize live execution or publication of private runtime data.
