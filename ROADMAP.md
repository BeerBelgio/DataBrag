# DATA BRAG — Roadmap

0.4.0 CANDIDATE. Private development; no release or production migration approved.

## Current baseline

- Six GitHub adapters, persistent journal, evidence and coverage, bounded read-only REST transport. Offline synthetic verification only; live transport NOT_RUN.
- No scheduler, telemetry, application-specific attribution rules or rendering.
- Python standard library and local Git; SQLite is experimental, unencrypted storage, not a permanent storage decision.

## Next development gates

1. Development Chronicle: review and integrate the minimized export prototype with explicit scope and optional pseudonymization. Activity dates, types and counts are legitimate sharing candidates; sensitive details must be excluded from minimized outputs. No implicit publication.
2. Private Chronicle: review and integrate logical export and restore into a new archive. Verify equivalence, integrity, recovery, bounded resource use and persistent restore before claiming production portability. Preserve the prior working version; never overwrite an existing archive implicitly.
3. Consumer interface: versioned, documented export, coverage and provenance; source-independent data contract. No consumer-specific metrics or visual interpretation in the engine.
4. Real acquisition: separately approved read-only live test and measured benchmark, with explicit permissions, budget and fail-closed behavior. Offline equivalence does not demonstrate production equivalence.
5. Distribution: confirm rights, attribution, final license terms, privacy review and portability before any public release. No automatic publication or new workflows.

## Development discipline

Keep fixtures fictional and runtime state outside the source checkout. Review changes through pull requests with reproducible offline checks and explicit owner merge. Keep software version distinct from candidate/release phase. A documentation-only change does not change the engine version. No new runtime dependency or automatic update without review.
