<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/databrag-wordmark-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/databrag-wordmark-light.svg">
    <img alt="DataBrag — Because every [bit] of data counts." src="./assets/databrag-wordmark-light.svg" width="720">
  </picture>
</h1>

**Because every [bit] of data counts.**

**Source revision 0.11.0** · [release record](RELEASE-0.11.0.md) · [published releases](https://github.com/BeerBelgio/DataBrag/releases). Source pre-release scope, not general production certification.

DataBrag is an independent engine for collecting, preserving and verifying activity data worth showing off. It keeps a record of what was observed, where it came from and what can actually be established from it. Other tools can then use that data to tell a story, create a visualisation or generate art.

## Why it exists

Activity is more than a number. The same event can appear in different sources; some information may be incomplete or private. DataBrag separates observations from decisions about what should count, and makes data portable instead of locking it inside one service.

## What is available

The engine provides a persistent SQLite observation journal, GitHub REST adapters, evidence and coverage, minimized Chronicle exports and a private logical archive with restore. The standalone reader can validate supported snapshots without the original database. DataBrag does not generate artwork.

A separate qualified integration supplies data to the [Development Garden](https://github.com/BeerBelgio), under [DES](https://github.com/BeerBelgio/Digital-EcoSystem) governance, for interpretation by [DiGEST](https://github.com/BeerBelgio/DiGEST). That integration has its own authorization and scope. A public source pre-release does not grant permission to run BeerBelgio's acquisition or publication workflows. See the [production record](FC08-PRODUCTION.md), [recovery documentation](OPERATIONAL-RECOVERY.md), [DES project status](https://github.com/BeerBelgio/Digital-EcoSystem/blob/main/PROJECTS/databrag/STATUS.md) and [roadmap](ROADMAP.md) for the current supported scope. General-purpose acquisition beyond the implemented sources is a development direction, not a feature claim.

The separately accepted MC02 Patrimony integration supplies all eight public Garden indicators: releases, commits, merges, source files, lines of code, docs, projects and activities. The first three use MC01-qualified evidence, the next three use the deduplicated census of the accepted nine-repository scope, and the last two come from the DES catalog. The older builds, revisions and test session metrics remain historical, not these three patrimony gauges. Read the [counting rules](https://github.com/BeerBelgio/Digital-EcoSystem/blob/main/SYSTEM/METRICS.md) and [operational record](https://github.com/BeerBelgio/Digital-EcoSystem/blob/main/PROJECTS/databrag/STATUS.md). The hosted path is event-driven under explicit authority, not a generic scheduler. The 22 December post-cleanup binding audit confirmed the previous public snapshot is intact and a technical rebind is required before a new qualified Intake; see the release record. Incomplete census retains the previous accepted values; no auto-enrollment, new grant or disclosure is implied.

The installed MC01 publisher and Intake remain distinct. The persistent journal binds owner authorization, one armed source, a single publication attempt and the original native receipt. After a successful original receipt, use the separately authorized Intake reconciliation; do not rerun the publisher. Replay preserves existing credits. See [persistent milestone contract](MC01-PROD-R2-PERSISTENT.md) and [runtime contract](MC01-PROD-R1.md).

<details>
<summary>Technical information</summary>

### Engine and contracts

- adapters.py, transport.py: bounded GitHub REST acquisition, normalized records and explicit budgets. GET-only transport to the approved host, explicit token provider for live access, no implicit retries, redirects, proxy discovery or environment-token lookup.
- evidence.py, memory.py: Journal, coverage, SQLite state and explicit receipts. Use Journal for evidence/coverage rather than raw experimental Memory. Transactions bind observations, coverage and checkpoint; serialize shared adapter/session access. Journal.sync, refresh_commit, apply_observed, removal_receipts retain their documented semantics. [Evidence](EVIDENCE.md).
- details.py, git_source.py: optional details and local Git diagnostics; neither proves actor authorization or historical publication. Local reachability and REST identities are distinct.
- [Chronicle](CHRONICLE.md), [private archive](PRIVATE-ARCHIVE.md), [consumer](CONSUMER.md): portable exports, restore and independent validation. Follow the exact schema and supported archive versions.
- [FC08 snapshot](FC08-SNAPSHOT.md), [production](FC08-PRODUCTION.md), [operational readiness](FC08-OPERATIONAL-READINESS.md), [operational recovery](OPERATIONAL-RECOVERY.md): DES-specific contracts, writer/admission, proof and recovery boundaries. No new authority arises from observation, a test result or a publication.
- fixture.py, mock_source.py, demo.py, test_*.py, pilot.py: fictional tests and explicit bounded pilot paths; do not treat low-level transport as an approved pilot.

### Acquisition and archive safeguards

The GitHub adapters observe the pinned main ancestry and updated PR window; branches, releases and workflow runs use conservative full observation. Full and incremental modes share normalization, and repository ID guards the scope. Journal.sync(adapter, kind, until, full=False) binds observations and coverage with the checkpoint; full=True explicitly reconciles and is not a scheduler. The default overlap is 300 seconds, not a guarantee of completeness. Journal.refresh_commit(adapter, sha, at) refreshes account associations without changing Git objects. Journal.removal_receipts(repo, kind, rid) records explicit removals separately from state transitions; Journal.apply_observed binds coverage and receipts.

Optional detail observations are bounded; signature fields are API assertions, not cryptographic or original-publication proof. The approved transport uses an explicit API version and request budget. A 403/404/429 or redirect stops a session; 304 is rejected (no cache). Verify a renamed locator against repository ID before reuse. Timeout is socket-level rather than a total-session deadline; quota is checked on responses, so the first request precedes the quota check. Response receipts retain hashes, not raw wire payloads. Late PRs beyond overlap may require full reconciliation, and old account associations require explicit refresh. No automated scheduler is implied by these generic engine APIs; the separate DES-specific qualified integration follows its own authority.

### Private data and limits

Use an owner-only private state directory outside the source checkout (POSIX 0700, database 0600). SQLite is unencrypted; protect WAL/SHM, backups, exports, source messages and account associations. No private records in source, fixtures, logs or public exports; use approved external credential providers. The raw Memory API does not enforce the Journal file guard. No implicit archive migration, distributed concurrency or data-loss guarantee. Polling is not a complete event feed; overlap, coverage and response hashes cannot prove all unseen events or signed source authenticity. Missing resources are not inferred deleted on access errors. main observations are not all refs. Use explicit reconciliation when needed.

### Verification and releases

See [VERSION](VERSION), [releases](https://github.com/BeerBelgio/DataBrag/releases), [REAL-ACQUISITION](REAL-ACQUISITION.md) and [runtime evidence](SQLITE-RUNTIME-COMPAT.md). Python standard library is used; local Git tests require Git. Compatibility claims apply only to exact tested Python/SQLite/OS combinations. The [13 December 2026 README](https://github.com/BeerBelgio/DataBrag/blob/ee89597e7dda21b25ca00eb6d56e7cf0c05151d7/README.md) records historical 0.7.x/0.8.0 pilot results, archive compatibility and earlier FC08 scope; use the linked current contracts and dated evidence rather than treating those historical limitations as current. The [pre-cleanup documentation](https://github.com/BeerBelgio/DataBrag/blob/f1ba6e5cd90caed62df8632abe4386196af24328/README.md) preserves the exact earlier checkpoint and test details. Source version, archive engine and published snapshots are separate. No migration or further live execution is implied.

</details>

## License and credits

DataBrag is source-available under [PolyForm Noncommercial 1.0.0](LICENSE.md). See [NOTICE](NOTICE.md) for permitted scope, attribution, separate brand rights and data exclusions. Publication is not authorization to disclose private data or execute a production workflow.

BeerBelgio · Fun is a serious thing.
