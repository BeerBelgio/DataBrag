# DataBrag — Roadmap

0.7.1 CANDIDATE. Private development; no release or production migration approved.

- DB-QUOTA-001: conservative quota reconciliation, offline accepted (222/222 reference M5). SQLite restore compatibility: both M5 runtime gates passed 228/228 on the pre-version candidate. Version assignment has a separate 230-test gate. B03 and public visibility remain separately authorized.

## Current baseline

- Six GitHub adapters, persistent journal, evidence and coverage, bounded read-only REST transport. Offline synthetic verification only; live transport NOT_RUN.
- DB-EVID-001: private receipt retention, conservative correlation and archive validation implemented. Pre-bump candidate: 196/196 Linux and macOS offline. Versioned 0.7.0 candidate: 199/199 Linux and macOS M5 offline; 34/34 manifest entries verified on M5. PR #6 merged on 2026-11-26; the merged tree is identical to the tested head. See [EVIDENCE.md](EVIDENCE.md).
- No scheduler, telemetry, application-specific attribution rules or rendering.
- Python standard library and local Git; SQLite is experimental, unencrypted storage, not a permanent storage decision.

## Next development gates

1. Development Chronicle: minimized export implemented and tested offline in 0.5.0; explicit scope, optional pseudonymization, coverage and manifest integrity. No implicit publication. See [CHRONICLE.md](CHRONICLE.md).
2. Private Chronicle: logical export and persistent restore implemented and verified offline in 0.6.0; existing destinations refused. 0.7.0 accepts trusted 0.6.0 logical archives without invented backfill. Streaming, power-loss and general portability remain unverified. See [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md).
3. Consumer interface: independent snapshot reader and versioned contract implemented and tested offline in 0.6.0. No consumer-specific metrics or visual interpretation in the engine. Real consumer integration remains unverified. See [CONSUMER.md](CONSUMER.md).
4. Evidence integrity: DB-EVID-001 DONE in the approved offline Journal scope, merged in PR #6. Real source authentication and definitive occurrence correlation remain open research.
5. Real acquisition: bounded first-pilot harness implemented and tested offline. Live test remains NOT_RUN / NOT_AUTHORIZED, with separate explicit permissions and budget. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md). Offline equivalence does not demonstrate production equivalence.
6. Distribution: PolyForm Noncommercial 1.0.0 selected; see LICENSE.md and NOTICE.md. Confirm remaining rights, provenance, privacy review, backup and portability gates before any public release. Public repository visibility requires a separate owner decision. No automatic publication or new workflows.

## Development discipline

Keep fixtures fictional and runtime state outside the source checkout. Review changes through pull requests with reproducible offline checks and explicit owner merge. Keep software version distinct from candidate/release phase. A documentation-only change does not change the engine version. No new runtime dependency or automatic update without review.
