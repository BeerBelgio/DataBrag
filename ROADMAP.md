# DataBrag — Roadmap

0.6.0 CANDIDATE. Private development; no release or production migration approved.

## Current baseline

- Six GitHub adapters, persistent journal, evidence and coverage, bounded read-only REST transport. Offline synthetic verification only; live transport NOT_RUN.
- No scheduler, telemetry, application-specific attribution rules or rendering.
- Python standard library and local Git; SQLite is experimental, unencrypted storage, not a permanent storage decision.

## Next development gates

1. Development Chronicle: minimized export implemented and tested offline in 0.5.0; explicit scope, optional pseudonymization, coverage and manifest integrity. No implicit publication. See [CHRONICLE.md](CHRONICLE.md).
2. Private Chronicle: logical export and persistent restore implemented and verified offline in 0.6.0; existing destinations refused. Streaming, power-loss and native portability remain unverified. See [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md).
3. Consumer interface: independent snapshot reader and versioned contract implemented and tested offline in 0.6.0. No consumer-specific metrics or visual interpretation in the engine. Real consumer integration remains unverified. See [CONSUMER.md](CONSUMER.md).
4. Real acquisition: separately approved read-only live test and measured benchmark, with explicit permissions, budget and fail-closed behavior. Offline equivalence does not demonstrate production equivalence.
5. Distribution: confirm rights, attribution, final license terms, privacy review and portability before any public release. No automatic publication or new workflows.

## Development discipline

Keep fixtures fictional and runtime state outside the source checkout. Review changes through pull requests with reproducible offline checks and explicit owner merge. Keep software version distinct from candidate/release phase. A documentation-only change does not change the engine version. No new runtime dependency or automatic update without review.
