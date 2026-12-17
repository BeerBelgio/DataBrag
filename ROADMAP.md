# DataBrag — Roadmap

0.10.0 SOURCE PRE-RELEASE CANDIDATE. FC08 and MC01 R2 operational recovery accepted in their respective scopes. Source release remains subject to DES review, owner merge, technical rebind and release GO.

## Current direction — MC01 R2 / MC02

Preserve the durable milestone journal, exact source receipt, runtime and consumer bindings. Consolidate the same Publisher App's supported Client ID input; keep permissions and single-source token scope unchanged. After the controlled DataBrag and DiGEST pre-releases, complete MC02 BUILDS, REVISIONS and TEST SESSIONS and qualify the eight-counter live readiness before the coordinated cleanup. No new epoch, enrollment, credit or source authority follows from this roadmap.

## Completed FC08 baseline

- Snapshot First: exact databrag-snapshot/0.1, separate real admission and fictional provider.
- First real informational acquisition accepted; six historical counters frozen, two catalog counters FULL.
- Remote writer, Safety & Auditability, first production publication and independent postcheck accepted. See [FC08-PRODUCTION.md](FC08-PRODUCTION.md).
- DiGEST production consumer integrated; DES has closed FIRST LIVE.
- At the FC08 baseline there was no recurring acquisition/publication, implicit credit, archive migration or new counter activation. The subsequent MC01 R2 path is separately authorized.

## Historical 0.8.0 and earlier gates

These entries preserve the historical gate status and tested scope; later FC08 evidence is recorded separately above.

- DB-QUOTA-001: conservative quota reconciliation, offline accepted (222/222 reference M5). SQLite restore compatibility: both M5 runtime gates passed 228/228 on the pre-version candidate. Version assignment has a separate 230-test gate. B03-LIVE-02 completed under a separate owner authorization; public visibility was separately approved. B04-A and B04-B live pilots completed under separate authorizations; B05 and B05-CONSUMER-01 completed offline on the pinned 0.7.1 source. No further live execution is authorized.

- DB-080-STAGING-01: 237/237 offline tests passed on Linux, Intel and both M5 runtime combinations (948 test executions). Tested staging tree `35b2f00851b5b8cbdf1f48b5c1a3f0699397c694`; final consolidation changes documentation and its manifest only relative to that tree. Real B04/B05 native M5 exercises and cross-host portability remain pending.

### Historical engine baseline

- Six GitHub adapters, persistent journal, evidence and coverage, bounded read-only REST transport. Offline synthetic verification, bounded B03 in-memory `OBSERVED_EQUIVALENCE` (no observed changes), and B04-A `BASELINE_SEALED` with subsequent read-only verification of the private real baseline on Intel. B04-B external launcher native gate: 42/42 offline; subsequent real comparison returned `OBSERVED_EQUIVALENCE_WITH_CHANGE` (47/47 HTTP 200). B05 real-data local archive roundtrip passed, including 10/10 native offline regressions. B05-CONSUMER-01 passed local independent validation of a real minimized projection (42 observations, six scopes). T1 candidate not promoted.
- DB-EVID-001: private receipt retention, conservative correlation and archive validation implemented. Pre-bump candidate: 196/196 Linux and macOS offline. Versioned 0.7.0 candidate: 199/199 Linux and macOS M5 offline; 34/34 manifest entries verified on M5. PR #6 merged on 2026-11-26; the merged tree is identical to the tested head. See [EVIDENCE.md](EVIDENCE.md).
- No scheduler, telemetry, application-specific attribution rules or rendering.
- Python standard library and local Git; SQLite is experimental, unencrypted storage, not a permanent storage decision.

### Historical development gates

1. Development Chronicle: minimized export implemented and tested offline in 0.5.0; explicit scope, optional pseudonymization, coverage and manifest integrity. No implicit publication. See [CHRONICLE.md](CHRONICLE.md).
2. Private Chronicle: logical export and persistent restore implemented and verified offline in 0.6.0; existing destinations refused. 0.7.0 accepts trusted 0.6.0 logical archives without invented backfill. Streaming, power-loss and general portability remain unverified. See [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md).
3. Consumer interface: independent snapshot reader and versioned contract implemented and tested offline in 0.6.0. No consumer-specific metrics or visual interpretation in the engine. B05-CONSUMER-01 accepted real minimized export and independent reader validation on the pinned 0.7.1 source. Integration with actual DES/DiGEST consumers and stable identity policy remain unverified; no publication authorized. See [CONSUMER.md](CONSUMER.md).
4. Evidence integrity: DB-EVID-001 DONE in the approved offline Journal scope, merged in PR #6. Real source authentication and definitive occurrence correlation remain open research.
5. Real acquisition: B03-LIVE-02 completed with 69/69 HTTP 200 responses and observed equivalence for all six kinds. B02 (quota drift) and B03-LIVE-01 (HTTP 401) remain frozen historical attempts. Further live acquisition is NOT_AUTHORIZED. B04-A: persistent real baseline sealed and reopened read-only, 24/24 HTTP 200 responses. B04-B: completed with observed changed-state equivalence for all six kinds, 47/47 HTTP 200 and a sealed T1 candidate. B05: local real-data logical archive export, independent restore and re-export equality passed on Intel; four negative controls rejected. Cross-machine portability and crash recovery remain unverified. T1 promotion and further live attempts are NOT_AUTHORIZED. B06: proposed production-collector comparison remains on hold. 0.8.0 CANDIDATE consolidates the completed bounded evidence and extends the archive reader version allowlist; the offline native regression matrix passed; owner merge is required for consolidation. No migration or promotion authorized. Private-repository acquisition and comparison with a production collector remain unverified. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md).
6. Distribution: PolyForm Noncommercial 1.0.0 selected; see LICENSE.md and NOTICE.md. Confirm remaining rights, provenance, privacy review, backup and portability gates before any public release. Public repository visibility was separately approved and set to public on 2026-11-30; no additional private DataBrag repository is planned. No automatic publication or new workflows.

## Development discipline

Keep fixtures fictional and runtime state outside the source checkout. Review changes through pull requests with reproducible offline checks and explicit owner merge. Keep software version distinct from candidate/release phase. Source distribution versioning is independent of the private archive engine version; a documentation-only change does not change executable behavior. No new runtime dependency or automatic update without review.
