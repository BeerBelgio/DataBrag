# DataBrag — Roadmap

0.7.1 CANDIDATE. Public source-available development since 2026-11-30; no production release or migration approved.

- DB-QUOTA-001: conservative quota reconciliation, offline accepted (222/222 reference M5). SQLite restore compatibility: both M5 runtime gates passed 228/228 on the pre-version candidate. Version assignment has a separate 230-test gate. B03-LIVE-02 completed under a separate owner authorization; public visibility was separately approved. B04-A-LIVE-01 completed under separate authorization; no further live execution is authorized.

## Current baseline

- Six GitHub adapters, persistent journal, evidence and coverage, bounded read-only REST transport. Offline synthetic verification, bounded B03 in-memory `OBSERVED_EQUIVALENCE` (no observed changes), and B04-A `BASELINE_SEALED` with subsequent read-only verification of the private real baseline on Intel. B04-B external launcher native gate: 42/42 offline.
- DB-EVID-001: private receipt retention, conservative correlation and archive validation implemented. Pre-bump candidate: 196/196 Linux and macOS offline. Versioned 0.7.0 candidate: 199/199 Linux and macOS M5 offline; 34/34 manifest entries verified on M5. PR #6 merged on 2026-11-26; the merged tree is identical to the tested head. See [EVIDENCE.md](EVIDENCE.md).
- No scheduler, telemetry, application-specific attribution rules or rendering.
- Python standard library and local Git; SQLite is experimental, unencrypted storage, not a permanent storage decision.

## Next development gates

1. Development Chronicle: minimized export implemented and tested offline in 0.5.0; explicit scope, optional pseudonymization, coverage and manifest integrity. No implicit publication. See [CHRONICLE.md](CHRONICLE.md).
2. Private Chronicle: logical export and persistent restore implemented and verified offline in 0.6.0; existing destinations refused. 0.7.0 accepts trusted 0.6.0 logical archives without invented backfill. Streaming, power-loss and general portability remain unverified. See [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md).
3. Consumer interface: independent snapshot reader and versioned contract implemented and tested offline in 0.6.0. No consumer-specific metrics or visual interpretation in the engine. Real consumer integration remains unverified. See [CONSUMER.md](CONSUMER.md).
4. Evidence integrity: DB-EVID-001 DONE in the approved offline Journal scope, merged in PR #6. Real source authentication and definitive occurrence correlation remain open research.
5. Real acquisition: B03-LIVE-02 completed with 69/69 HTTP 200 responses and observed equivalence for all six kinds. B02 (quota drift) and B03-LIVE-01 (HTTP 401) remain frozen historical attempts. Further live acquisition is NOT_AUTHORIZED. B04-A: persistent real baseline sealed and reopened read-only, 24/24 HTTP 200 responses. B04-B: synthetic and native launcher preparation accepted (42/42 on Intel); real incremental/full comparison with changes remains NOT_AUTHORIZED. B05: separate real-data export/restore portability gate; the internal sealing restore is not a general portability certification. B06: proposed production-collector comparison after the preceding gates. No new engine version is assigned. Private-repository acquisition and comparison with a production collector remain unverified. See [REAL-ACQUISITION.md](REAL-ACQUISITION.md).
6. Distribution: PolyForm Noncommercial 1.0.0 selected; see LICENSE.md and NOTICE.md. Confirm remaining rights, provenance, privacy review, backup and portability gates before any public release. Public repository visibility was separately approved and set to public on 2026-11-30; no additional private DataBrag repository is planned. No automatic publication or new workflows.

## Development discipline

Keep fixtures fictional and runtime state outside the source checkout. Review changes through pull requests with reproducible offline checks and explicit owner merge. Keep software version distinct from candidate/release phase. A documentation-only change does not change the engine version. No new runtime dependency or automatic update without review.
